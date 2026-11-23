"""US calendar helpers: NYMEX holidays (approximation), WTI expiry calendar, EIA release dates.

Named `trading_calendar` (not `calendar`) to avoid shadowing Python's standard-library module.

Approximations (documented, checked against EIA settlement dates 2007-2024):
- NYMEX holidays = US federal holidays, minus Columbus Day and Veterans Day (NYMEX trades), minus the
  31 December "observed" New Year (NYMEX trades), Juneteenth only from 2022, plus Good Friday and the
  2007-01-02 national day of mourning.
- EIA weekly stocks for the week ending Friday are released the following Wednesday, or Thursday when
  a federal holiday falls on Monday-Wednesday of the release week. The release (10:30 ET) is before
  the NYMEX settlement (14:30 ET), so the value is usable at the release day's settlement.
"""

from __future__ import annotations

from functools import lru_cache

import pandas as pd
from pandas.tseries.holiday import AbstractHolidayCalendar, GoodFriday, USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay


def us_federal_holidays(start: str = "1980-01-01", end: str = "2030-12-31") -> pd.DatetimeIndex:
    return USFederalHolidayCalendar().holidays(start=start, end=end)


@lru_cache(maxsize=1)
def nymex_holidays(start: str = "1980-01-01", end: str = "2030-12-31") -> pd.DatetimeIndex:
    rules = [r for r in USFederalHolidayCalendar.rules if r.name not in ("Columbus Day", "Veterans Day")]

    class _Cal(AbstractHolidayCalendar):
        pass

    _Cal.rules = rules + [GoodFriday]
    h = _Cal().holidays(start=start, end=end)
    h = h[~((h.month == 12) & (h.day == 31))]                       # observed New Year: NYMEX open
    h = h[~((h.month == 6) & (h.day.isin([18, 19, 20, 21])) & (h.year < 2022))]  # Juneteenth from 2022
    return h.union(pd.DatetimeIndex(["2007-01-02"]))


def nymex_bday() -> CustomBusinessDay:
    return CustomBusinessDay(holidays=nymex_holidays())


@lru_cache(maxsize=None)
def wti_expiry(delivery_month: pd.Period) -> pd.Timestamp:
    """Last trading day of the WTI contract for `delivery_month`.

    Trading ends 3 business days before the 25th calendar day of the month preceding delivery;
    if the 25th is not a business day, 3 business days before the last business day preceding the 25th.
    """
    bday = nymex_bday()
    prev = delivery_month - 1
    d25 = pd.Timestamp(prev.year, prev.month, 25)
    anchor = d25 if bday.is_on_offset(d25) else d25 - bday   # last business day before the 25th
    return anchor - 3 * bday


def expiry_table(first: str = "2006-01", last: str = "2030-12") -> pd.Series:
    """Expiry date indexed by delivery month (cached: computing NYMEX business days is slow)."""
    return _expiry_table(first, last).copy()


@lru_cache(maxsize=8)
def _expiry_table(first: str, last: str) -> pd.Series:
    months = pd.period_range(first, last, freq="M")
    return pd.Series([wti_expiry(m) for m in months], index=months, name="expiry")


def front_delivery_month(dates: pd.DatetimeIndex, expiries: pd.Series | None = None) -> pd.Series:
    """Delivery month of EIA 'Contract 1' on each date: earliest month whose expiry is on/after the date."""
    if expiries is None:
        expiries = expiry_table()
    pos = expiries.values.searchsorted(dates.values, side="left")
    return pd.Series(expiries.index[pos], index=dates, name="c1_delivery_month")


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
