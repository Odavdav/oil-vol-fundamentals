"""VRP conditioned on fundamentals: HAC regressions, buckets, event variance, OVX event study,
spot-vol asymmetry, and the in-sample selection of the trading rule."""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

# Display scaling: regressions are run on these units (vol points, % of F4, % of seasonal average).
UNITS = {"slope": 100, "ovx": 100, "vix": 100, "stocks_cushing_dev_pct": 1, "stocks_us_dev_pct": 1}
LABELS = {"slope": "curve slope (F1−F4)/F4, %", "ovx": "OVX level, vol pts", "vix": "VIX level, vol pts",
          "stocks_cushing_dev_pct": "Cushing stocks vs 5-yr avg, %",
          "stocks_us_dev_pct": "U.S. stocks vs 5-yr avg, %"}


def hac_ols(y: pd.Series, X: pd.DataFrame | pd.Series | None = None, lags: int = 21) -> pd.DataFrame:
    """OLS of y on X (+ constant). Returns coefficients with classic and HAC t-stats side by side.
    X=None regresses on a constant only (test of the mean)."""
    if X is None:
        X = pd.DataFrame(index=y.index)
    elif isinstance(X, pd.Series):
        X = X.to_frame()
    data = pd.concat([y.rename("y"), X], axis=1).dropna()
    exog = sm.add_constant(data.drop(columns="y").astype(float), has_constant="add")
    classic = sm.OLS(data["y"], exog).fit()
    hac = sm.OLS(data["y"], exog).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return pd.DataFrame({
        "coef": classic.params,
        "t_classic": classic.tvalues,
        "t_hac": hac.tvalues,
        "p_hac": hac.pvalues,
    }).assign(n_obs=int(classic.nobs), r2=classic.rsquared)


# ---------- helpers ----------

def calibration_mask(index: pd.DatetimeIndex, cfg: dict) -> np.ndarray:
    return np.asarray(index <= pd.Timestamp(cfg["split"]["calibration"]["end"]))


def episode_mask(index: pd.DatetimeIndex, cfg: dict) -> np.ndarray:
    """True outside the excluded robustness episode (Feb-Jun 2020 by default)."""
    a, b = (pd.Timestamp(d) for d in cfg["robustness"]["exclude_episode"])
    return np.asarray((index < a) | (index > b))


def periods(df: pd.DataFrame, cfg: dict, with_ex_episode: bool = False) -> dict[str, pd.DataFrame]:
    cal = calibration_mask(df.index, cfg)
    out = {"calibration": df.loc[cal], "test": df.loc[~cal]}
    if with_ex_episode:
        out["test ex Feb-Jun 2020"] = df.loc[~cal & episode_mask(df.index, cfg)]
    out["full"] = df
    return out


def scaled(df: pd.DataFrame, cols) -> pd.DataFrame:
    return pd.DataFrame({c: df[c] * UNITS.get(c, 1) for c in cols})


# ---------- VRP vs fundamentals ----------

def vrp_regressions(df: pd.DataFrame, cfg: dict, y: str = "vrp2_vol",
                    variables=("slope", "stocks_cushing_dev_pct", "stocks_us_dev_pct", "ovx")) -> pd.DataFrame:
    """VRP (vol pts) on each fundamental alone, then all together, per period. HAC lags from config."""
    lags = cfg["fundamentals"]["hac_lags"]
    specs = {v: [v] for v in variables} | {"joint": list(variables)}
    rows = []
    for pname, sub in periods(df, cfg, with_ex_episode=True).items():
        for spec, cols in specs.items():
            r = hac_ols(sub[y] * 100, scaled(sub, cols), lags).drop(index="const")
            rows.append(r.assign(spec=spec, period=pname))
    return pd.concat(rows).rename_axis("variable").reset_index().set_index(["period", "spec", "variable"])


def tercile_edges(series_calibration: pd.Series) -> np.ndarray:
    return series_calibration.quantile([1 / 3, 2 / 3]).to_numpy()


def conditional_vrp(df: pd.DataFrame, cfg: dict, var: str, y: str = "vrp2_vol", k: int = 2,
                    unit: str = "volpts") -> pd.DataFrame:
    """Mean VRP by tercile of `var`. Tercile edges are computed on the CALIBRATION period only
    and applied unchanged to the test period. Includes OVX and realized vol to show which side moves."""
    edges = tercile_edges(df.loc[calibration_mask(df.index, cfg), var].dropna())
    lags = cfg["fundamentals"]["hac_lags"]
    rows = []
    for pname, sub in periods(df, cfg, with_ex_episode=True).items():
        b = pd.cut(sub[var], [-np.inf, *edges, np.inf], labels=["low", "mid", "high"])
        for lab in ["low", "mid", "high"]:
            s = sub.loc[b == lab]
            v = s[y].dropna() * 100
            t = hac_ols(v, None, lags).loc["const", "t_hac"] if len(v) > 30 else np.nan
            rows.append({"period": pname, "bucket": lab, "n_days": len(v), f"vrp_mean_{unit}": v.mean(),
                         f"vrp_median_{unit}": v.median(), "share_positive": (v > 0).mean(), "t_hac_mean": t,
                         "ovx_mean_volpts": s.loc[v.index, "ovx"].mean() * 100,
                         "rv_fwd_mean_volpts": s.loc[v.index, f"rv{k}_fwd"].mean() * 100})
    out = pd.DataFrame(rows).set_index(["period", "bucket"])
    out.attrs["edges"] = edges
    return out


# ---------- event variance ----------

def event_variance(df: pd.DataFrame, cfg: dict, ret: str = "r2",
                   events=("eia_release_day", "opec_meeting_day")) -> pd.DataFrame:
    """E[r^2 | event day] - E[r^2 | normal day], with r in % (so r^2 in %^2).

    Estimated as the slope of r^2 on an event dummy; HAC t-stats because daily r^2 is
    autocorrelated (volatility clustering). 'Normal' day = neither EIA nor OPEC event."""
    lags = cfg["fundamentals"]["hac_lags"]
    rows = []
    for pname, sub in periods(df, cfg, with_ex_episode=True).items():
        r2 = (sub[ret] * 100) ** 2
        any_event = sub[list(events)].any(axis=1)
        for ev in events:
            keep = sub[ev] | ~any_event                      # event days vs normal days only
            h = hac_ols(r2[keep], sub.loc[keep, ev].astype(float), lags)
            normal, extra = h.loc["const", "coef"], h.loc[ev, "coef"]
            rows.append({"period": pname, "event": ev, "n_events": int(sub[ev].sum()),
                         "mean_r2_normal": normal, "mean_r2_event": normal + extra, "extra_r2": extra,
                         "vol_ratio_event_vs_normal": np.sqrt((normal + extra) / normal),
                         "t_classic": h.loc[ev, "t_classic"], "t_hac": h.loc[ev, "t_hac"]})
    return pd.DataFrame(rows).set_index(["period", "event"])


def event_window(series: pd.Series, event_days: pd.DatetimeIndex, window: int = 10) -> pd.DataFrame:
    """Rows = events, columns = trading-day offsets -window..+window, values = series.
    Events whose window runs off the sample are dropped."""
    idx = series.index
    pos = idx.get_indexer(event_days)
    offsets = np.arange(-window, window + 1)
    rows = {}
    for d, p in zip(event_days, pos):
        if p - window < 0 or p + window >= len(idx):
            continue
        rows[d] = series.iloc[p + offsets].to_numpy()
    return pd.DataFrame.from_dict(rows, orient="index", columns=offsets)


def opec_event_study(df: pd.DataFrame, cfg: dict) -> dict[str, pd.DataFrame]:
    """OVX around OPEC+ meetings: level, and change vs day -1 (mean and standard error across events)."""
    w = cfg["fundamentals"]["event_window_days"]
    days = df.index[df["opec_meeting_day"]]
    lvl = event_window(df["ovx_volpts"], days, w)
    chg = lvl.sub(lvl[-1], axis=0)
    summ = pd.DataFrame({"ovx_mean": lvl.mean(), "change_vs_day_m1_mean": chg.mean(),
                         "change_se": chg.std() / np.sqrt(chg.count()), "n_events": chg.count()})
    summ.index.name = "offset"
    return {"levels": lvl, "changes": chg, "summary": summ}


# ---------- spot-vol asymmetry (skew proxy) ----------

def spot_vol_asymmetry(df: pd.DataFrame, cfg: dict, ret: str = "r2") -> pd.DataFrame:
    """ΔOVX (vol pts) on positive and negative parts of the daily return (%), by curve regime.

    Regime = backwardation at the PREVIOUS close (known before the day's move). A positive
    coefficient on r+ means implied vol rises when prices rise (call-skew signature); a negative
    coefficient on r- means implied vol rises when prices fall (put-skew signature)."""
    d = pd.DataFrame({"dovx": df["ovx_volpts"].diff(), "r_pos": (df[ret] * 100).clip(lower=0),
                      "r_neg": (df[ret] * 100).clip(upper=0), "regime_backw": df["backwardation"].shift(1),
                      "ret_pct": df[ret] * 100}, index=df.index)
    d.loc[df["slope"].shift(1).isna(), "regime_backw"] = np.nan
    lags = cfg["fundamentals"]["hac_lags"]
    rows = []
    for pname, sub in periods(d, cfg, with_ex_episode=True).items():
        for regime, s in [("backwardation", sub[sub.regime_backw == True]),   # noqa: E712
                          ("contango", sub[sub.regime_backw == False])]:     # noqa: E712
            h = hac_ols(s["dovx"], s[["r_pos", "r_neg"]], lags)
            ok = s[["dovx", "ret_pct"]].dropna()
            rows.append({"period": pname, "regime": regime, "n_days": int(h["n_obs"].iloc[0]),
                         "beta_up": h.loc["r_pos", "coef"], "t_hac_up": h.loc["r_pos", "t_hac"],
                         "beta_down": h.loc["r_neg", "coef"], "t_hac_down": h.loc["r_neg", "t_hac"],
                         "corr_ret_dovx": ok["ret_pct"].corr(ok["dovx"]), "ret_skewness": ok["ret_pct"].skew()})
    return pd.DataFrame(rows).set_index(["period", "regime"])


def asymmetry_regime_test(df: pd.DataFrame, cfg: dict, ret: str = "r2") -> pd.DataFrame:
    """Pooled test of the regime difference: ΔOVX on r+, r-, their interactions with a backwardation
    dummy (previous close) and the dummy itself. `r_pos_x_backw` > 0 means rallies lower implied vol
    LESS (or raise it) in backwardation than in contango, i.e. relatively more upside (call) skew."""
    r = df[ret] * 100
    b = df["backwardation"].shift(1).astype(float).where(df["slope"].shift(1).notna())
    X = pd.DataFrame({"r_pos": r.clip(lower=0), "r_neg": r.clip(upper=0)})
    X["r_pos_x_backw"], X["r_neg_x_backw"], X["backw"] = X["r_pos"] * b, X["r_neg"] * b, b
    y = df["ovx_volpts"].diff()
    out = []
    for pname, sub in periods(df, cfg, with_ex_episode=True).items():
        h = hac_ols(y.loc[sub.index], X.loc[sub.index], cfg["fundamentals"]["hac_lags"])
        out.append(h.drop(index="const")[["coef", "t_classic", "t_hac", "n_obs"]].assign(period=pname))
    return pd.concat(out).rename_axis("variable").reset_index().set_index(["period", "variable"])


def binned_spot_vol(df: pd.DataFrame, ret: str = "r2", edges=(-6, -4, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5, 4, 6)):
    """Mean ΔOVX by daily-return bin (%), split by previous-close curve regime. For the figure."""
    d = pd.DataFrame({"dovx": df["ovx_volpts"].diff(), "ret_pct": df[ret] * 100,
                      "regime": np.where(df["backwardation"].shift(1) == True, "backwardation", "contango")},  # noqa
                     index=df.index).dropna()
    d["bin"] = pd.cut(d["ret_pct"], [-np.inf, *edges, np.inf])
    g = d.groupby(["regime", "bin"], observed=True).agg(ret_mid=("ret_pct", "mean"), dovx_mean=("dovx", "mean"),
                                                        dovx_se=("dovx", "sem"), n=("dovx", "size"))
    return g.reset_index()


# ---------- trading rule (selected on calibration only) ----------

def select_rule(df: pd.DataFrame, cfg: dict, candidates=None) -> tuple[dict | None, pd.DataFrame]:
    """Pick the conditioning rule using CALIBRATION rows only (enforced here, not by convention).

    Procedure (fixed in advance, parameters in config `fundamentals.rule`):
    1. Univariate HAC regression of the VRP on each candidate fundamental.
    2. Keep the candidate with the largest |t_HAC|; if below `min_abs_t_hac`, no rule (unconditional).
    3. Direction = sign of its coefficient; skip the least favourable `skip_quantile` of calibration
       days: sell when the variable is above (positive coef) or below (negative coef) that quantile.
    `candidates` overrides the config list (used for the post-hoc VIX analysis only).
    """
    rc = cfg["fundamentals"]["rule"]
    cal = df.loc[calibration_mask(df.index, cfg)]
    lags = cfg["fundamentals"]["hac_lags"]
    rows = []
    for v in (candidates or rc["candidates"]):
        h = hac_ols(cal[rc["target"]] * 100, scaled(cal, [v]), lags).loc[v]
        rows.append({"variable": v, "coef": h["coef"], "t_classic": h["t_classic"], "t_hac": h["t_hac"],
                     "n_obs": h["n_obs"], "r2": h["r2"]})
    table = pd.DataFrame(rows).set_index("variable")
    best = table["t_hac"].abs().idxmax()
    if abs(table.loc[best, "t_hac"]) < rc["min_abs_t_hac"]:
        return None, table
    positive = table.loc[best, "coef"] > 0
    q = rc["skip_quantile"]
    threshold = float(cal[best].quantile(q if positive else 1 - q))
    rule = {"variable": best, "sell_if": "above" if positive else "below", "threshold": threshold,
            "t_hac_calibration": float(table.loc[best, "t_hac"]), "coef_calibration": float(table.loc[best, "coef"]),
            "skip_quantile": q, "calibration_end": cfg["split"]["calibration"]["end"]}
    return rule, table


def apply_rule(df: pd.DataFrame, rule: dict | None) -> pd.Series:
    """Boolean 'sell vol today' signal. Uses only the rule variable at date t (already release-aligned).
    Missing variable -> no signal (do not sell)."""
    if rule is None:
        return pd.Series(True, index=df.index, name="signal")
    x = df[rule["variable"]]
    sig = x > rule["threshold"] if rule["sell_if"] == "above" else x < rule["threshold"]
    return sig.where(x.notna(), False).astype(bool).rename("signal")


def rule_check(df: pd.DataFrame, cfg: dict, rule: dict | None, y: str = "vrp2_vol") -> pd.DataFrame:
    """Mean VRP on signal vs no-signal days, per period, with HAC t of the difference.
    On the test period this is an out-of-sample check of the premium itself (not of the strategy P&L)."""
    if rule is None:
        raise ValueError("No rule selected (no candidate passed the calibration t-stat threshold): nothing to check.")
    sig = apply_rule(df, rule)
    lags = cfg["fundamentals"]["hac_lags"]
    rows = []
    for pname, sub in periods(df, cfg, with_ex_episode=True).items():
        s = sig.loc[sub.index]
        v = sub[y] * 100
        h = hac_ols(v, s.astype(float).rename("signal"), lags)
        rows.append({"period": pname, "share_days_signal": s.mean(),
                     "vrp_mean_signal_on": v[s].mean(), "vrp_mean_signal_off": v[~s].mean(),
                     "difference": h.loc["signal", "coef"], "t_hac_difference": h.loc["signal", "t_hac"],
                     "share_positive_on": (v[s].dropna() > 0).mean(), "share_positive_off": (v[~s].dropna() > 0).mean()})
    return pd.DataFrame(rows).set_index("period")
