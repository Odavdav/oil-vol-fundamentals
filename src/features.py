"""Daily analysis panel: roll-adjusted returns, realized vol, VRP, curve slope, stock deviations."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.curve import curve_slope, seasonal_deviation
from src.data_loader import align_weekly_to_days, build_weekly_stocks
from src.rolls import roll_adjusted_log_returns, roll_shift
from src.vol import realized_vol, vrp


def stock_deviations_weekly(cfg: dict) -> pd.DataFrame:
    """Weekly U.S./Cushing seasonal deviations with release dates (past same-week data only)."""
    weekly = build_weekly_stocks(cfg)
    fcfg = cfg["fundamentals"]
    us = seasonal_deviation(weekly["stocks_us_kbbl"], fcfg["stocks_seasonal_years"], fcfg["stocks_seasonal_years"])
    cu = seasonal_deviation(weekly["stocks_cushing_kbbl"], fcfg["stocks_seasonal_years"],
                            fcfg["stocks_seasonal_min_years"])
    return pd.DataFrame({
        "stocks_us_dev_kbbl": us["dev_kbbl"], "stocks_us_dev_pct": us["dev_pct"],
        "stocks_cushing_dev_kbbl": cu["dev_kbbl"], "stocks_cushing_dev_pct": cu["dev_pct"],
        "release_date": weekly["release_date"],
    })


def build_features(cfg: dict, panel: pd.DataFrame) -> pd.DataFrame:
    days = panel.index
    prices = panel[[f"f{k}_usd_bbl" for k in range(1, 5)]]
    df = panel.copy()
    df["roll_day"] = roll_shift(days) > 0
    rets = roll_adjusted_log_returns(prices)
    df = df.join(rets)

    w, ann = cfg["vol"]["forward_window_days"], cfg["vol"]["annualization_days"]
    df["ovx"] = df["ovx_volpts"] / 100
    df["vix"] = df["vix_volpts"] / 100
    for k in (1, 2):
        df[f"rv{k}_fwd"] = realized_vol(df[f"r{k}"], w, ann, forward=True)
        df[f"rv{k}_bwd"] = realized_vol(df[f"r{k}"], w, ann, forward=False)
        v = vrp(df["ovx"], df[f"rv{k}_fwd"])
        df[f"vrp{k}_vol"], df[f"vrp{k}_var"], df[f"vrp{k}_rel"] = v["vrp_vol"], v["vrp_var"], v["vrp_rel"]
    # Flag forward windows that include the negative-price episode for contract 1.
    neg = (prices["f1_usd_bbl"] <= 0).astype(int)
    df["c1_window_has_negative_price"] = neg[::-1].rolling(w + 1, min_periods=1).max()[::-1].astype(bool)

    df["slope"] = curve_slope(df["f1_usd_bbl"], df["f4_usd_bbl"])
    df["backwardation"] = df["slope"] > 0

    dev = stock_deviations_weekly(cfg)
    known = align_weekly_to_days(dev, days).drop(columns=["eia_release_day", "week_ending"])
    df = df.join(known)
    return df
