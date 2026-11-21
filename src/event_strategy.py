"""Exploratory OPEC+ event trade (added after the event study of notebook 03 was seen).

Sell a 30-day ATM straddle (same engine, sizing and costs as the monthly strategy) at the close before
a SCHEDULED OPEC / OPEC+ meeting, delta-hedge daily, buy it back `hold_days_after` trading days after
the last meeting day of the event. Rules fixed in config `opec_event` before running.

Control: the same trade (same holding length) entered on ordinary days far from any meeting, to
separate the event effect from the ordinary volatility risk premium.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src import backtest as B
from src.data_loader import ROOT, load_opec
from src.trading_calendar import next_trading_day


def scheduled_meetings(cfg: dict) -> pd.DataFrame:
    ec = cfg["opec_event"]
    o = load_opec(ROOT / cfg["paths"]["raw"], cfg["data"]["opec_file"])
    keep = o["type"].isin(ec["scheduled_types"]) & ~o["meeting"].str.contains(ec["exclude_name_contains"], case=False)
    return o.loc[keep].reset_index(drop=True)


def event_clusters(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Map meetings to trading days and merge those less than `cluster_gap_days` trading days apart."""
    days = df.index
    m = scheduled_meetings(cfg)
    m["event_day"] = next_trading_day(m["date"], days)
    m = m.dropna(subset=["event_day"]).sort_values("event_day")
    pos = days.get_indexer(pd.DatetimeIndex(m["event_day"]))
    clusters, cur = [], None
    for p, (_, r) in zip(pos, m.iterrows()):
        if cur is not None and p - cur["i_last"] < cfg["opec_event"]["cluster_gap_days"]:
            cur["i_last"] = p
            cur["meetings"] += " | " + r["meeting"]
            cur["decision"] += "/" + r["decision"]
        else:
            if cur is not None:
                clusters.append(cur)
            cur = {"i_first": p, "i_last": p, "meetings": r["meeting"], "decision": r["decision"]}
    clusters.append(cur)
    out = pd.DataFrame(clusters)
    out["first_day"], out["last_day"] = days[out["i_first"]], days[out["i_last"]]
    return out


def _cycles_from_entries(df: pd.DataFrame, cfg: dict, entries, exits) -> pd.DataFrame:
    bc, days = cfg["backtest"], df.index
    fm_ord = B.front_month_ordinals(days)
    rows, last_exit = [], -1
    for i, x in zip(entries, exits):
        if i <= last_exit or i < 0 or x >= len(days):
            continue                                       # one position at a time
        target = days[i] + pd.Timedelta(days=bc["option_days_to_expiry_cal"])
        j = days.searchsorted(target, side="right") - 1
        if j >= len(days) or x > j:
            continue
        rows.append(B.make_cycle(days, fm_ord, i, j, bc, i_exit=x))
        last_exit = x
    cyc = pd.DataFrame(rows)
    cyc.index.name = "cycle"
    return cyc


def event_cycles(df: pd.DataFrame, cfg: dict, hold_days_after: int | None = None) -> pd.DataFrame:
    h = cfg["opec_event"]["hold_days_after"] if hold_days_after is None else hold_days_after
    cl = event_clusters(df, cfg)
    cyc = _cycles_from_entries(df, cfg, cl["i_first"] - 1, cl["i_last"] + h)
    info = cl.set_index(cl["i_first"] - 1)[["meetings", "decision", "first_day"]]
    return cyc.join(info, on="i_start")


def control_cycles(df: pd.DataFrame, cfg: dict, hold_days: int, buffer: int = 10) -> pd.DataFrame:
    """Non-overlapping trades of the same length on days at least `buffer` trading days from any meeting
    (scheduled or not), entered back to back."""
    days = df.index
    near = np.zeros(len(days), bool)
    for p in np.flatnonzero(df["opec_meeting_day"].to_numpy()):
        near[max(0, p - buffer): p + buffer + 1] = True
    entries, i = [], 0
    while i + hold_days < len(days):
        if not near[i: i + hold_days + 1].any() and df["ovx_volpts"].iloc[i] == df["ovx_volpts"].iloc[i]:
            entries.append(i)
            i += hold_days
        else:
            i += 1
    entries = np.array(entries)
    return _cycles_from_entries(df, cfg, entries, entries + hold_days)


def trade_summary(long: pd.DataFrame, cycles: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Per-trade P&L statistics by period (a trade belongs to the period in which it starts).
    Trades do not overlap, so the t-stat of the mean is the classic one."""
    pnl = long.groupby("cycle")["pnl"].sum()
    start = cycles.loc[pnl.index, "start"]
    rows = []
    for name, (a, b) in B.period_bounds(cfg).items() | {"full": (cfg["period"]["start"], cfg["period"]["end"])}.items():
        p = pnl[(start >= a) & (start <= b)]
        rows.append({"period": name, "n_trades": len(p), "mean_usd": p.mean(), "median_usd": p.median(),
                     "t_mean": p.mean() / p.std() * np.sqrt(len(p)) if len(p) > 2 else np.nan,
                     "hit_rate": (p > 0).mean(), "worst_usd": p.min(), "best_usd": p.max(), "total_usd": p.sum()})
    return pd.DataFrame(rows).set_index("period")
