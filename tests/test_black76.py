import numpy as np
import pytest

from src import black76 as b

CASES = [(80.0, 80.0, 30 / 365, 0.05, 0.35), (80.0, 70.0, 0.25, 0.02, 0.6), (20.0, 25.0, 0.1, 0.0, 1.2)]


@pytest.mark.parametrize("F,K,T,r,s", CASES)
def test_put_call_parity(F, K, T, r, s):
    lhs = b.price(F, K, T, r, s, 1) - b.price(F, K, T, r, s, -1)
    assert lhs == pytest.approx(np.exp(-r * T) * (F - K), abs=1e-10)


@pytest.mark.parametrize("F,K,T,r,s", CASES)
def test_delta_difference(F, K, T, r, s):
    assert b.delta(F, K, T, r, s, 1) - b.delta(F, K, T, r, s, -1) == pytest.approx(np.exp(-r * T))


@pytest.mark.parametrize("F,K,T,r,s", CASES)
@pytest.mark.parametrize("cp", [1, -1])
def test_greeks_match_finite_differences(F, K, T, r, s, cp):
    h = 1e-4 * F
    p = lambda F_=F, T_=T, s_=s: b.price(F_, K, T_, r, s_, cp)
    assert b.delta(F, K, T, r, s, cp) == pytest.approx((p(F + h) - p(F - h)) / (2 * h), rel=1e-5)
    assert b.gamma(F, K, T, r, s) == pytest.approx((p(F + h) - 2 * p() + p(F - h)) / h ** 2, rel=1e-3)
    assert b.vega(F, K, T, r, s) == pytest.approx((p(s_=s + 1e-5) - p(s_=s - 1e-5)) / 2e-5, rel=1e-5)
    dT = 1e-6
    assert b.theta(F, K, T, r, s, cp) == pytest.approx(-(p(T_=T + dT) - p(T_=T - dT)) / (2 * dT), rel=1e-4)
