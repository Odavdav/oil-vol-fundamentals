"""Realized volatility and volatility risk premium (VRP)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def realized_vol(returns: pd.Series, window: int = 21, ann: int = 252, forward: bool = True,
                 min_obs: int | None = None) -> pd.Series:
    """Zero-mean realized vol, annualized: sqrt(ann / n * sum r^2).

    forward=True : window t+1 ... t+window (the vol realized after date t).
    forward=False: window t-window+1 ... t (trailing).
    Missing returns are skipped; at least `min_obs` (default window - 2) are required.
    """
    if min_obs is None:
        min_obs = window - 2
    sq = returns ** 2
    total = sq.rolling(window, min_periods=min_obs).sum()
    count = sq.rolling(window, min_periods=min_obs).count()
    rv = np.sqrt(ann * total / count)
    return rv.shift(-window) if forward else rv


def vrp(implied_vol: pd.Series, realized_fwd: pd.Series) -> pd.DataFrame:
    """VRP in vol terms (implied - realized), in variance terms (implied^2 - realized^2), and relative
    (1 - realized / implied: the share of implied vol that is not realized). Decimals.

    The relative VRP removes the mechanical link with the vol level: a 5-pt premium is large at OVX 25
    and small at OVX 100."""
    return pd.DataFrame({
        "vrp_vol": implied_vol - realized_fwd,
        "vrp_var": implied_vol ** 2 - realized_fwd ** 2,
        "vrp_rel": 1 - realized_fwd / implied_vol,
    })


def period_masks(index: pd.DatetimeIndex, cfg: dict) -> dict[str, np.ndarray]:
    cal_end = pd.Timestamp(cfg["split"]["calibration"]["end"])
    return {"calibration": index <= cal_end, "test": index > cal_end, "full": np.ones(len(index), bool)}


def vrp_summary(df: pd.DataFrame, cfg: dict, contracts=(1, 2), lags: int | None = None) -> pd.DataFrame:
    """Mean/median VRP (vol points), share positive, HAC t-stat of the mean, variance-terms mean."""
    from src.fundamentals import hac_ols
    lags = lags or cfg["fundamentals"]["hac_lags"]
    rows = []
    for k in contracts:
        for name, m in period_masks(df.index, cfg).items():
            sub = df.loc[m]
            v = sub[f"vrp{k}_vol"].dropna()
            t = hac_ols(v * 100, None, lags).loc["const"]
            rel = sub[f"vrp{k}_rel"].dropna() * 100
            t_rel = hac_ols(rel, None, lags).loc["const"]
            rows.append({
                "contract": k, "period": name, "n_days": len(v),
                "ovx_mean_volpts": sub.loc[v.index, "ovx"].mean() * 100,
                "rv_fwd_mean_volpts": sub.loc[v.index, f"rv{k}_fwd"].mean() * 100,
                "vrp_mean_volpts": v.mean() * 100, "vrp_median_volpts": v.median() * 100,
                "share_positive": (v > 0).mean(), "t_classic": t["t_classic"], "t_hac": t["t_hac"],
                "vrp_var_mean": sub[f"vrp{k}_var"].mean(),
                "vrp_rel_mean_pct": rel.mean(), "vrp_rel_median_pct": rel.median(), "t_hac_rel": t_rel["t_hac"],
            })
    return pd.DataFrame(rows).set_index(["contract", "period"])
