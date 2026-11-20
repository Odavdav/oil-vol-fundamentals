"""Futures-curve slope and seasonal stock deviations."""

from __future__ import annotations

import numpy as np
import pandas as pd


def curve_slope(f1: pd.Series, f4: pd.Series) -> pd.Series:
    """(F1 - F4) / F4. Positive = backwardation, negative = contango. NaN when F1 <= 0 (2020-04-20)."""
    return ((f1 - f4) / f4).where(f1 > 0)


def seasonal_average(weekly: pd.Series, years: int = 5, min_years: int = 3) -> pd.Series:
    """Average of the same ISO week over the previous `years` years (past data only).

    Uses whatever past years exist, from `min_years` up to `years` (Cushing starts in 2004).
    ISO week 53 is matched with week 52 of past years.
    """
    iso = weekly.index.isocalendar()
    key = pd.DataFrame({"year": iso.year.to_numpy(), "week": np.minimum(iso.week.to_numpy(), 52),
                        "value": weekly.to_numpy()}, index=weekly.index)
    table = key.groupby(["year", "week"])["value"].mean()
    out = []
    for year, week in zip(key["year"], key["week"]):
        past = [table.get((year - k, week), np.nan) for k in range(1, years + 1)]
        past = [v for v in past if not np.isnan(v)]
        out.append(np.mean(past) if len(past) >= min_years else np.nan)
    return pd.Series(out, index=weekly.index, name=f"{weekly.name}_seasonal_avg")


def seasonal_deviation(weekly: pd.Series, years: int = 5, min_years: int = 3) -> pd.DataFrame:
    """Stock level minus its seasonal average, in kbbl and in % of the average."""
    avg = seasonal_average(weekly, years, min_years)
    return pd.DataFrame({"dev_kbbl": weekly - avg, "dev_pct": (weekly / avg - 1) * 100,
                         "n_years_ok": avg.notna()})
