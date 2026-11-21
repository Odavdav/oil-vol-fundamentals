"""Daily P&L attribution of the hedged short straddle, and the gamma-theta theory check.

Greek attribution, for day t of a cycle with greeks at t-1 (per bbl, times the notional, short = minus):
  delta    = (hedge_bbl - notional * delta) * dF               net delta of the book
  gamma    = -notional * 1/2 * gamma * dF^2
  vanna    = -notional * dDelta/dsigma * dF * dsigma            (second-order cross term)
  volga    = -notional * 1/2 * dVega/dsigma * dsigma^2          (second-order in vol)
  theta    = -notional * [V(F_{t-1}, K, T_t, r_{t-1}, s_{t-1}) - V_{t-1}]   reprice with less time
  vega     = -notional * vega * dsigma
  carry    = interest on the premium;  cost = transaction costs
  residual = total - all of the above: third and higher-order terms, gamma decay within the day.
             Small on normal days; large in the last days before expiry and on extreme moves,
             where a Taylor expansion cannot work (checked against exact repricing below).

Exact attribution (sequential full repricing: spot, then time, then vol, then rate) sums to the
total P&L by construction; it is shown next to the greek one for the worst months.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.backtest import straddle_greeks, straddle_price

COMPONENTS = ["delta", "gamma", "vanna", "volga", "theta", "vega", "carry", "cost", "residual"]
EXACT = ["spot", "time", "vol", "rate", "carry", "cost"]
_H = 1e-4  # vol bump for vanna / volga (finite differences)


def attribute(long: pd.DataFrame) -> pd.DataFrame:
    """Add greek (a_*) and exact (x_*) attribution columns (USD) to the long backtest table.
    The first day of each cycle carries the entry costs only."""
    d = long.sort_values(["cycle", "date"]).reset_index(drop=True)
    p = d.groupby("cycle")[["F", "T", "r", "sigma", "V", "delta", "gamma", "vega", "hedge_bbl"]].shift(1)
    first = p["F"].isna().to_numpy()
    p = p.fillna({"F": 1.0, "T": 0.1, "r": 0.0, "sigma": 0.3, "V": 0.0, "delta": 0.0, "gamma": 0.0,
                  "vega": 0.0, "hedge_bbl": 0.0})
    n, K = d["notional_bbl"], d["K"]
    dF, ds = d["F"] - p["F"], d["sigma"] - p["sigma"]

    up = straddle_greeks(p["F"], K, p["T"], p["r"], p["sigma"] + _H)
    dn = straddle_greeks(p["F"], K, p["T"], p["r"], p["sigma"] - _H)
    vanna = (up["delta"] - dn["delta"]) / (2 * _H)
    volga = (up["vega"] - dn["vega"]) / (2 * _H)

    d["a_delta"] = (p["hedge_bbl"] - n * p["delta"]) * dF
    d["a_gamma"] = -n * 0.5 * p["gamma"] * dF ** 2
    d["a_vanna"] = -n * vanna * dF * ds
    d["a_volga"] = -n * 0.5 * volga * ds ** 2
    d["a_theta"] = -n * (straddle_price(p["F"], K, d["T"], p["r"], p["sigma"]) - p["V"])
    d["a_vega"] = -n * p["vega"] * ds

    # exact sequential repricing
    v_F = straddle_price(d["F"], K, p["T"], p["r"], p["sigma"])
    v_FT = straddle_price(d["F"], K, d["T"], p["r"], p["sigma"])
    v_FTs = straddle_price(d["F"], K, d["T"], p["r"], d["sigma"])
    d["x_spot"] = -n * (v_F - p["V"]) + p["hedge_bbl"] * dF
    d["x_time"] = -n * (v_FT - v_F)
    d["x_vol"] = -n * (v_FTs - v_FT)
    d["x_rate"] = -n * (d["V"] - v_FTs)

    greek_cols = ["a_delta", "a_gamma", "a_vanna", "a_volga", "a_theta", "a_vega"]
    exact_cols = ["x_spot", "x_time", "x_vol", "x_rate"]
    d.loc[first, greek_cols + exact_cols] = 0.0
    d["a_carry"] = d["x_carry"] = d["carry"]
    d["a_cost"] = d["x_cost"] = -d["cost"]
    d["a_residual"] = d["pnl"] - d[greek_cols + ["a_carry", "a_cost"]].sum(axis=1)
    return d


def monthly_attribution(attr: pd.DataFrame, kind: str = "greek") -> pd.DataFrame:
    prefix, comps = ("a_", COMPONENTS) if kind == "greek" else ("x_", EXACT)
    m = attr.groupby(attr["date"].dt.to_period("M"))[[prefix + c for c in comps] + ["pnl"]].sum()
    m.columns = comps + ["total"]
    return m


def worst_months(attr: pd.DataFrame, n: int = 3, start=None, end=None, kind: str = "greek") -> pd.DataFrame:
    m = monthly_attribution(attr, kind)
    if start:
        m = m[m.index >= pd.Period(start, "M")]
    if end:
        m = m[m.index <= pd.Period(end, "M")]
    w = m.nsmallest(n, "total").copy()
    if kind == "greek":
        w["residual_pct_of_total"] = 100 * w["residual"].abs() / w["total"].abs()
    return w


def residual_diagnostics(attr: pd.DataFrame) -> pd.DataFrame:
    """Where the greek residual comes from: |residual| relative to the gross greek components,
    by days to expiry and size of the futures move."""
    p = attr.groupby("cycle")[["F", "T"]].shift(1)
    d = attr[p["F"].notna()].copy()
    d["days_to_expiry"] = pd.cut(p.loc[d.index, "T"] * 365, [0, 5, 15, 45], labels=["≤5", "6–15", ">15"])
    d["abs_move"] = pd.cut((d["F"] / p.loc[d.index, "F"] - 1).abs() * 100, [0, 2, 4, 100],
                           labels=["<2%", "2–4%", ">4%"], include_lowest=True)
    gross = d[["a_gamma", "a_vanna", "a_volga", "a_theta", "a_vega"]].abs().sum(axis=1)
    d["gross"], d["abs_res"] = gross, d["a_residual"].abs()
    g = d.groupby(["days_to_expiry", "abs_move"], observed=True)
    out = pd.DataFrame({"n_days": g.size(), "share_of_days": g.size() / len(d),
                        "residual_pct_of_gross": 100 * g["abs_res"].sum() / g["gross"].sum()})
    total = pd.DataFrame({"n_days": [len(d)], "share_of_days": [1.0],
                          "residual_pct_of_gross": [100 * d["abs_res"].sum() / d["gross"].sum()]},
                         index=pd.MultiIndex.from_tuples([("all", "all")], names=out.index.names))
    return pd.concat([out, total])


def theory_check(long: pd.DataFrame) -> pd.DataFrame:
    """Per day: realized P&L from F moves and time vs notional * 1/2 Gamma F^2 (sigma^2 dt - R^2), R = dF/F.

    For a daily delta-hedged short straddle, quiet days earn ~1/2 Gamma F^2 sigma^2 dt (theta) and
    big moves cost ~1/2 Gamma F^2 R^2. Vol changes are excluded from the realized side (vega P&L)."""
    a = attribute(long)
    p = a.groupby("cycle")[["F", "gamma", "sigma"]].shift(1)
    R = a["F"] / p["F"] - 1
    theo = a["notional_bbl"] * 0.5 * p["gamma"] * p["F"] ** 2 * (p["sigma"] ** 2 * a["dt"] - R ** 2)
    out = pd.DataFrame({"date": a["date"], "cycle": a["cycle"], "theory": theo,
                        "realized_spot_time": a["x_spot"] + a["x_time"], "realized_total": a["pnl"] + a["cost"],
                        "days_to_expiry": a["T"] * 365})
    return out[p["F"].notna()].reset_index(drop=True)
