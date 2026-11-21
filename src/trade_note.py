"""Current-market inputs for the trade note (Yahoo contracts + FRED + EIA), and historical analogues.
Nothing here feeds the backtests."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src import backtest as B
from src.curve import seasonal_deviation
from src.data_loader import ROOT, build_weekly_stocks, load_fred

CONTRACTS = {1: "CLF27", 2: "CLG27", 3: "CLH27", 4: "CLJ27"}     # labels from 2026-11-23
UNDERLYING_EXPIRY = pd.Timestamp("2027-01-20")                    # CLG27, from the WTI expiry rule


def load_contracts(raw=ROOT / "data/raw") -> pd.DataFrame:
    return pd.DataFrame({k: pd.read_csv(raw / f"yahoo_{t}.csv", parse_dates=["date"], index_col="date")["Close"]
                         for k, t in CONTRACTS.items()}).rename(columns=lambda k: f"f{k}")


def current_state(cfg: dict, asof: str = "2026-11-20", window: int = 21) -> dict:
    raw = ROOT / cfg["paths"]["raw"]
    fut = load_contracts(raw).loc[:asof]
    ovx = load_fred(raw, cfg["data"]["ovx_file"]).dropna()
    vix = load_fred(raw, cfg["data"]["vix_file"]).dropna()
    tb = load_fred(raw, cfg["data"]["tbill_file"]).dropna()
    r2 = np.log(fut["f2"]).diff().dropna()
    rv = np.sqrt(252 * (r2.iloc[-window:] ** 2).mean())
    rv63 = np.sqrt(252 * (r2.iloc[-63:] ** 2).mean())
    weekly = build_weekly_stocks(cfg)
    known = weekly[weekly["release_date"] <= pd.Timestamp(asof)]
    cu = seasonal_deviation(weekly["stocks_cushing_kbbl"], 5, 3).loc[known.index[-1]]
    us = seasonal_deviation(weekly["stocks_us_kbbl"], 5, 5).loc[known.index[-1]]
    last = fut.iloc[-1]
    return {
        "asof": pd.Timestamp(asof), "ovx_date": ovx.index[-1], "ovx_volpts": float(ovx.iloc[-1]),
        "vix_volpts": float(vix.iloc[-1]), "tbill_pct": float(tb.iloc[-1]),
        "f_usd_bbl": last.to_dict(), "slope_pct": float((last["f1"] - last["f4"]) / last["f4"] * 100),
        "rv21_c2_volpts": float(rv * 100), "rv63_c2_volpts": float(rv63 * 100),
        "stocks_week": known.index[-1], "stocks_release": known["release_date"].iloc[-1],
        "cushing_kbbl": float(known["stocks_cushing_kbbl"].iloc[-1]), "cushing_dev_pct": float(cu["dev_pct"]),
        "us_kbbl": float(known["stocks_us_kbbl"].iloc[-1]), "us_dev_pct": float(us["dev_pct"]),
        "ovx_1y_pctile": float((ovx.loc[:asof].iloc[-252:] <= ovx.iloc[-1]).mean() * 100),
    }


def analogues(df: pd.DataFrame, ovx_volpts: float, backwardation: bool, band: float = 7.5) -> pd.Series:
    """Forward VRP (contract 2, vol pts) on past days with OVX within ±band and the same curve regime."""
    m = (df["ovx_volpts"].sub(ovx_volpts).abs() <= band) & (df["backwardation"] == backwardation)
    v = df.loc[m, "vrp2_vol"].dropna() * 100
    return pd.Series({"n_days": len(v), "n_years": df.index[m].year.nunique(), "vrp_mean": v.mean(),
                      "vrp_median": v.median(), "p10": v.quantile(0.1), "share_positive": (v > 0).mean(),
                      "ovx_mean": df.loc[v.index, "ovx_volpts"].mean(),
                      "rv_fwd_mean": df.loc[v.index, "rv2_fwd"].mean() * 100})


def cycles_with_opec(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Backtest cycle P&L (unconditional, base case) split by whether an OPEC+ meeting falls inside."""
    cyc = B.build_cycles(df, cfg)
    long = B.run_backtest(df, cfg, cyc)
    pnl = long.groupby("cycle")["pnl"].sum()
    opec_days = df.index[df["opec_meeting_day"]]
    has = cyc.apply(lambda c: ((opec_days > c.start) & (opec_days <= c.expiry)).any(), axis=1)
    out = pd.DataFrame({"pnl": pnl, "opec_in_cycle": has.reindex(pnl.index)})
    return out.groupby("opec_in_cycle")["pnl"].agg(["count", "mean", "median", "min",
                                                    lambda s: (s > 0).mean()]).rename(columns={"<lambda_0>": "hit_rate"})


def trade_ticket(F: float, sigma: float, r: float, start: str, days: int = 30, vega_usd_per_volpt: float = 10_000,
                 contract_bbl: int = 1000) -> dict:
    """ATM straddle sized to a given vega: premium, greeks per book, and simple stress P&L."""
    start = pd.Timestamp(start)
    expiry = start + pd.Timedelta(days=days)
    T = days / 365
    g = B.straddle_greeks(F, F, T, r, sigma)
    prem = float(B.straddle_price(F, F, T, r, sigma))
    n_bbl = vega_usd_per_volpt / (float(g["vega"]) / 100)
    gamma_usd_1pct = 0.5 * n_bbl * float(g["gamma"]) * (0.01 * F) ** 2          # loss per (1% move)^2
    theta_day = n_bbl * (prem - float(B.straddle_price(F, F, T - 1 / 365, r, sigma)))
    stress = {f"{m}% move": -0.5 * n_bbl * float(g["gamma"]) * (m / 100 * F) ** 2 + theta_day for m in (3, 5, 8, 12)}
    return {"expiry": expiry, "T_days": days, "strike": F, "premium_usd_bbl": prem,
            "premium_volpts_equiv": prem / F * 100, "notional_bbl": n_bbl, "n_straddles": n_bbl / contract_bbl,
            "premium_received_usd": prem * n_bbl, "delta_hedge_contracts": float(g["delta"]) * n_bbl / contract_bbl,
            "theta_usd_per_day": theta_day, "gamma_usd_per_1pct_sq": gamma_usd_1pct,
            "breakeven_daily_move_pct": float(np.sqrt(theta_day / gamma_usd_1pct)), "stress_1day_usd": stress,
            "vol_up_10pts_usd": -10 * vega_usd_per_volpt}
