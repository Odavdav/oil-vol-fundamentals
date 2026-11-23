"""Backtest engine and attribution: internal consistency checks."""
import numpy as np
import pandas as pd
import pytest

from src import attribution as A
from src import backtest as B
from src.data_loader import load_config, load_processed


@pytest.fixture(scope="module")
def setup():
    cfg = load_config()
    df = load_processed("features")
    cycles = B.build_cycles(df, cfg)
    return cfg, df, cycles


def test_books_are_staggered_and_cycles_chain_within_each_book(setup):
    cfg, df, cyc = setup
    n = cfg["backtest"]["n_books"]
    assert cyc["book"].nunique() == n
    first = cyc.groupby("book")["i_start"].min().sort_index()
    assert (np.diff(first.to_numpy()) == 1).all()                         # one trading day apart
    for _, b in cyc.groupby("book"):
        b = b.sort_values("start")
        assert (b["start"].iloc[1:].to_numpy() == b["expiry"].iloc[:-1].to_numpy()).all()
    assert (cyc["expiry"] < cyc["underlying_expiry"]).all()
    assert ((cyc["expiry"] - cyc["start"]).dt.days <= 30).all()
    np.testing.assert_allclose(cyc["vega_share"], 1 / n)


def test_option_pnl_equals_full_repricing(setup):
    cfg, df, cyc = setup
    long = B.run_backtest(df, cfg, cyc.iloc[:20])
    for _, g in long.groupby("cycle"):
        v = B.straddle_price(g["F"], g["K"], g["T"], g["r"], g["sigma"])
        np.testing.assert_allclose(-g["notional_bbl"] * np.r_[0, np.diff(v)], g["option_pnl"], atol=1e-6)


def test_initial_vega_and_hedge(setup):
    cfg, df, cyc = setup
    long = B.run_backtest(df, cfg, cyc.iloc[:10])
    first = long.groupby("cycle").head(1)
    np.testing.assert_allclose(first["notional_bbl"] * first["vega"] / 100,
                               cfg["backtest"]["vega_usd_per_volpt"] / cfg["backtest"]["n_books"])
    np.testing.assert_allclose(first["hedge_bbl"], first["notional_bbl"] * first["delta"])
    assert (long.groupby("cycle")["hedge_bbl"].last() == 0).all()          # unwound at expiry


def test_sell_offset_creates_no_day_one_loss(setup):
    """The offset applies to entry and marks: day-1 P&L differs only through the vol level, not a jump."""
    cfg, df, cyc = setup
    base = B.run_backtest(df, cfg, cyc.iloc[:5], cost_mult=0)
    off = B.run_backtest(df, cfg, cyc.iloc[:5], cost_mult=0, sell_offset_volpts=2)
    day1 = lambda x: x.groupby("cycle")["pnl"].nth(1).abs().mean()
    assert day1(off) < 3 * day1(base)


def test_attribution_sums_to_total(setup):
    cfg, df, cyc = setup
    a = A.attribute(B.run_backtest(df, cfg, cyc.iloc[:20]))
    greek = a[[f"a_{c}" for c in A.COMPONENTS]].sum(axis=1)
    exact = a[[f"x_{c}" for c in A.EXACT]].sum(axis=1)
    np.testing.assert_allclose(greek, a["pnl"], atol=1e-6)
    np.testing.assert_allclose(exact, a["pnl"], atol=1e-6)


def test_greek_residual_small_on_normal_days(setup):
    cfg, df, cyc = setup
    a = A.attribute(B.run_backtest(df, cfg, cyc.iloc[:60]))
    diag = A.residual_diagnostics(a)
    assert diag.loc[(">15", "<2%"), "residual_pct_of_gross"] < 5


def test_inverse_vol_sizing_uses_calibration_only_and_respects_ceiling(setup):
    cfg, df, _ = setup
    cap = cfg["backtest"]["sizing"]["inverse_vol_cap"]
    m = B.inverse_vol_multiplier(df, cfg)
    assert m.max() <= cap + 1e-12
    shocked = df.copy()
    test = shocked.index > pd.Timestamp(cfg["split"]["calibration"]["end"])
    shocked.loc[test, "ovx_volpts"] *= 3                                   # test-period OVX does not move the reference
    m2 = B.inverse_vol_multiplier(shocked, cfg)
    pd.testing.assert_series_equal(m.loc[~test], m2.loc[~test])
