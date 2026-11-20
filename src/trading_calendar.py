"""US calendar helpers: federal holidays and EIA weekly-stocks release dates.

Named `trading_calendar` (not `calendar`) to avoid shadowing Python's standard-library module.

Approximations (documented):
- US federal holidays come from pandas' USFederalHolidayCalendar. NYMEX also closes on Good Friday,
  which is not a federal holiday; the trading-day index itself comes from the EIA settlement dates,
  so Good Friday is excluded there automatically.
- EIA weekly stocks for the week ending Friday are released the following Wednesday, or Thursday when
  a federal holiday falls on Monday-Wednesday of the release week. The release (10:30 ET) is before
  the NYMEX settlement (14:30 ET), so the value is usable at the release day's settlement.
"""

from __future__ import annotations

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar


def us_federal_holidays(start: str = "1980-01-01", end: str = "2030-12-31") -> pd.DatetimeIndex:
    return USFederalHolidayCalendar().holidays(start=start, end=end)


def eia_release_date(week_ending: pd.Timestamp, holidays: pd.DatetimeIndex | None = None) -> pd.Timestamp:
    """Release date of EIA weekly stocks for the week ending `week_ending` (a Friday)."""
    if holidays is None:
        holidays = us_federal_holidays()
    wednesday = week_ending + pd.Timedelta(days=5)
    monday = wednesday - pd.Timedelta(days=2)
    holiday_in_week = any(monday <= h <= wednesday for h in holidays)
    return wednesday + pd.Timedelta(days=1) if holiday_in_week else wednesday


def next_trading_day(dates: pd.Series, trading_days: pd.DatetimeIndex) -> pd.Series:
    """Map each date to itself if it is a trading day, else to the next trading day."""
    pos = trading_days.searchsorted(pd.DatetimeIndex(dates), side="left")
    out = pd.Series(pd.NaT, index=dates.index, dtype="datetime64[ns]")
    valid = pos < len(trading_days)
    out[valid] = trading_days[pos[valid]]
    return out
