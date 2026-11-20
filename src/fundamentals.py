"""Regressions with classic and Newey-West (HAC) standard errors."""

from __future__ import annotations

import pandas as pd
import statsmodels.api as sm


def hac_ols(y: pd.Series, X: pd.DataFrame | pd.Series | None = None, lags: int = 21) -> pd.DataFrame:
    """OLS of y on X (+ constant). Returns coefficients with classic and HAC t-stats side by side.
    X=None regresses on a constant only (test of the mean)."""
    if X is None:
        X = pd.DataFrame(index=y.index)
    elif isinstance(X, pd.Series):
        X = X.to_frame()
    data = pd.concat([y.rename("y"), X], axis=1).dropna()
    exog = sm.add_constant(data.drop(columns="y"), has_constant="add")
    classic = sm.OLS(data["y"], exog).fit()
    hac = sm.OLS(data["y"], exog).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return pd.DataFrame({
        "coef": classic.params,
        "t_classic": classic.tvalues,
        "t_hac": hac.tvalues,
        "p_hac": hac.pvalues,
    }).assign(n_obs=int(classic.nobs), r2=classic.rsquared)
