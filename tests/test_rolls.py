import numpy as np
import pandas as pd
import pytest

from src.rolls import roll_adjusted_log_returns, roll_offset_check, roll_shift
from src.trading_calendar import wti_expiry


def test_synthetic_roll():
    # Contract A (expiring) and B (next), C, D, E. Day 2 is the first day after A expires.
    idx = pd.date_range("2024-01-01", periods=3, freq="B")
    A, B, C, D, E = [100, 101], [102, 103, 104], [105, 106, 107], [108, 109, 110], [111, 112, 113]
    prices = pd.DataFrame({
        "f1_usd_bbl": [A[0], A[1], B[2]], "f2_usd_bbl": [B[0], B[1], C[2]],
        "f3_usd_bbl": [C[0], C[1], D[2]], "f4_usd_bbl": [D[0], D[1], E[2]],
    }, index=idx, dtype=float)
    shift = pd.Series([0, 0, 1], index=idx)
    r = roll_adjusted_log_returns(prices, shift)
    assert r.loc[idx[1], "r1"] == pytest.approx(np.log(101 / 100))
    assert r.loc[idx[2], "r1"] == pytest.approx(np.log(104 / 103))   # B today / B yesterday
    assert r.loc[idx[2], "r3"] == pytest.approx(np.log(110 / 109))   # D today / D yesterday
    assert np.isnan(r.loc[idx[2], "r4"])                              # would need contract 5


def test_known_expiries():
    # Checked against CME: May-2020 (negative price episode), Apr-2022, Apr-2008 (Good Friday week).
    assert wti_expiry(pd.Period("2020-05", "M")) == pd.Timestamp("2020-04-21")
    assert wti_expiry(pd.Period("2022-04", "M")) == pd.Timestamp("2022-03-22")
    assert wti_expiry(pd.Period("2008-04", "M")) == pd.Timestamp("2008-03-19")


def test_one_roll_per_month():
    days = pd.bdate_range("2007-05-10", "2024-04-05")
    s = roll_shift(days)
    assert s.max() == 1
    assert s.groupby(days.to_period("M")).sum().max() == 1


def test_rule_based_rolls_match_real_prices():
    from src.data_loader import build_daily_panel, load_config
    panel = build_daily_panel(load_config())
    chk = roll_offset_check(panel[[f"f{k}_usd_bbl" for k in range(1, 5)]])
    # At the rule-based dates, adjusted returns look normal and raw ones are inflated...
    assert chk.loc[0, "share_adj_below_raw"] > 0.5
    assert chk.loc[0, "median_abs_adj"] < chk.loc[0, "median_abs_raw"]
    # ...and moving the rolls by one day makes it worse.
    for off in (-1, 1):
        assert chk.loc[off, "share_adj_below_raw"] < 0.5
