"""Roll-adjusted returns for EIA continuous contracts 1-4.

EIA 'Contract k' switches to the next delivery month the day after the front contract expires.
A raw return across that switch mixes two different contracts. Instead, on the first day of a new
front month, contract k's return is computed against yesterday's contract k+1 (same delivery month):
    r_k,t = ln(F_k,t / F_{k+1},t-1)
Contract 4 has no contract 5 in the data, so its return is NaN on roll days.

Roll days come from the expiry rule (trading_calendar), not from price jumps. If the data skips a
day, the comparison is always between consecutive rows, and the shift in front month between them
decides which column to use.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.trading_calendar import front_delivery_month

N_CONTRACTS = 4


def roll_shift(dates: pd.DatetimeIndex) -> pd.Series:
    """Number of delivery months contract 1 moved forward since the previous row (0 or 1)."""
    m = front_delivery_month(dates)
    ordinal = m.map(lambda p: p.ordinal).astype(int)
    return ordinal.diff().fillna(0).astype(int).rename("roll_shift")


def roll_adjusted_log_returns(prices: pd.DataFrame, shift: pd.Series | None = None) -> pd.DataFrame:
    """Log returns per contract with roll adjustment.

    prices: columns f1_usd_bbl..f4_usd_bbl, one row per trading day.
    Returns columns r1..r4. Non-positive prices (F1 on 2020-04-20) give NaN.
    """
    if shift is None:
        shift = roll_shift(prices.index)
    p = prices.where(prices > 0)
    logp = np.log(p.to_numpy())
    n = len(p)
    out = np.full((n, N_CONTRACTS), np.nan)
    s = shift.to_numpy()
    for t in range(1, n):
        for k in range(N_CONTRACTS):
            j = k + s[t]  # yesterday's column holding today's contract k
            if j < N_CONTRACTS:
                out[t, k] = logp[t, k] - logp[t - 1, j]
    return pd.DataFrame(out, index=prices.index, columns=[f"r{k + 1}" for k in range(N_CONTRACTS)])


def roll_offset_check(prices: pd.DataFrame, offsets=(-1, 0, 1), n: int = 3) -> pd.DataFrame:
    """Price-based check of the rule-based roll days (not used to compute returns).

    Move every roll day by `offset` and compare, on those days, the median absolute return of
    contracts 1..n computed (a) roll-adjusted and (b) raw. With the right calendar, at offset 0 the
    adjusted return looks like a normal day and the raw one is inflated by the roll jump; at other
    offsets the pattern reverses. Day-by-day identification is too noisy (daily moves are usually
    larger than the F1-F2 spread), so the check is aggregated over all rolls.
    """
    shift = roll_shift(prices.index)
    pos = np.flatnonzero(shift.to_numpy() > 0)
    logp = np.log(prices.where(prices > 0)).to_numpy()
    rows = []
    for off in offsets:
        q = np.clip(pos + off, 1, len(prices) - 1)
        adj = np.abs(logp[q, :n] - logp[q - 1, 1:n + 1])
        raw = np.abs(logp[q, :n] - logp[q - 1, :n])
        rows.append({"offset": off, "median_abs_adj": np.nanmedian(adj),
                     "median_abs_raw": np.nanmedian(raw), "share_adj_below_raw": np.nanmean(adj < raw)})
    all_days = np.nanmedian(np.abs(np.diff(logp[:, :n], axis=0)))
    return pd.DataFrame(rows).set_index("offset").assign(median_abs_all_days=all_days)
