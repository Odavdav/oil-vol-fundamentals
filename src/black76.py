"""Black-76 prices and greeks for European options on futures.

Conventions: F, K in USD/bbl; T in years; r continuously compounded (decimal); sigma in decimal
(0.35 = 35 vol points); cp = +1 for a call, -1 for a put. All functions are vectorized (numpy).
Greeks are per 1 bbl of underlying: multiply by the contract size (1,000 bbl) for a contract.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm


def _d1_d2(F, K, T, sigma):
    F, K, T, sigma = map(np.asarray, (F, K, T, sigma))
    vol_sqrt_t = sigma * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * vol_sqrt_t ** 2) / vol_sqrt_t
    return d1, d1 - vol_sqrt_t


def price(F, K, T, r, sigma, cp=1):
    d1, d2 = _d1_d2(F, K, T, sigma)
    return np.exp(-r * T) * cp * (F * norm.cdf(cp * d1) - K * norm.cdf(cp * d2))


def delta(F, K, T, r, sigma, cp=1):
    """dV/dF."""
    d1, _ = _d1_d2(F, K, T, sigma)
    return np.exp(-r * T) * cp * norm.cdf(cp * d1)


def gamma(F, K, T, r, sigma):
    """d2V/dF2 (same for call and put)."""
    d1, _ = _d1_d2(F, K, T, sigma)
    return np.exp(-r * T) * norm.pdf(d1) / (F * sigma * np.sqrt(T))


def vega(F, K, T, r, sigma):
    """dV/dsigma per 1.00 of vol (divide by 100 for per vol point). Same for call and put."""
    d1, _ = _d1_d2(F, K, T, sigma)
    return np.exp(-r * T) * F * norm.pdf(d1) * np.sqrt(T)


def theta(F, K, T, r, sigma, cp=1):
    """dV/dt per year (calendar time passing, i.e. -dV/dT). Divide by 365 for per calendar day."""
    d1, d2 = _d1_d2(F, K, T, sigma)
    df = np.exp(-r * T)
    decay = -df * F * norm.pdf(d1) * sigma / (2 * np.sqrt(T))
    carry = r * price(F, K, T, r, sigma, cp)
    return decay + carry
