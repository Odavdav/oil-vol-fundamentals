"""Features at date t must not change when data released after t is removed or altered."""
import numpy as np
import pandas as pd

from src.curve import seasonal_deviation
from src.data_loader import align_weekly_to_days, build_weekly_stocks, load_config

CUTOFF = pd.Timestamp("2015-06-17")  # a Wednesday (release day)


def _weekly():
    return build_weekly_stocks(load_config())


def test_stocks_known_on_day_t_ignore_future_releases():
    weekly = _weekly()
    days = pd.bdate_range("2014-01-01", "2016-12-31")
    full = align_weekly_to_days(weekly, days)
    truncated = align_weekly_to_days(weekly[weekly["release_date"] <= CUTOFF], days)
    pd.testing.assert_frame_equal(full.loc[:CUTOFF], truncated.loc[:CUTOFF])


def test_altering_future_values_changes_nothing_before_release():
    weekly = _weekly()
    days = pd.bdate_range("2014-01-01", "2016-12-31")
    shocked = weekly.copy()
    future = shocked["release_date"] > CUTOFF
    shocked.loc[future, ["stocks_us_kbbl", "stocks_cushing_kbbl"]] *= 10
    a = align_weekly_to_days(weekly, days).loc[:CUTOFF]
    b = align_weekly_to_days(shocked, days).loc[:CUTOFF]
    pd.testing.assert_frame_equal(a, b)


def test_value_not_used_before_its_release():
    weekly = _weekly()
    days = pd.bdate_range("2014-01-01", "2016-12-31")
    known = align_weekly_to_days(weekly, days)
    rel = weekly.loc[known["week_ending"].dropna().astype("datetime64[ns]"), "release_date"].to_numpy()
    assert (rel <= known.index[known["week_ending"].notna()].to_numpy()).all()


def test_seasonal_deviation_uses_past_only():
    s = _weekly()["stocks_cushing_kbbl"].dropna()
    full = seasonal_deviation(s)
    trunc = seasonal_deviation(s.loc[:"2015-06-12"])
    common = trunc.index
    np.testing.assert_allclose(full.loc[common, "dev_kbbl"], trunc["dev_kbbl"], equal_nan=True)


def test_rule_selection_ignores_test_period():
    """The conditioning rule must be identical whatever happens after the calibration end."""
    from src.data_loader import load_processed
    from src.fundamentals import calibration_mask, select_rule
    cfg = load_config()
    df = load_processed("features")
    rule, table = select_rule(df, cfg)
    shocked = df.copy()
    test = ~calibration_mask(df.index, cfg)
    cols = ["vrp2_vol", "slope", "stocks_cushing_dev_pct", "stocks_us_dev_pct", "ovx"]
    shocked.loc[test, cols] = shocked.loc[test, cols] * -5 + 3
    rule2, table2 = select_rule(shocked, cfg)
    assert rule == rule2
    pd.testing.assert_frame_equal(table, table2)
