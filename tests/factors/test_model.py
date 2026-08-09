"""factors.model: the per-period cross-sectional regression.

Recovery is checked with an EXACT (noiseless) planted case first — with no
residual, least squares must recover the planted factor returns to numeric
precision, which pins the regression's correctness independent of any
statistical tolerance question. A noisy variant then checks the estimator
degrades gracefully rather than exactly.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from factors.errors import InsufficientDataError
from factors.model import estimate_factor_return_panel, estimate_period_factor_returns


def _synthetic_cross_section(rng, n_assets, factor_names):
    return pd.DataFrame(
        rng.normal(0.0, 1.0, size=(n_assets, len(factor_names))),
        index=[f"asset{i}" for i in range(n_assets)],
        columns=factor_names,
    )


def test_period_regression_recovers_planted_factor_returns_exactly_when_noiseless():
    rng = np.random.default_rng(21)
    factor_names = ["market", "size", "momentum", "carry"]
    exposures = _synthetic_cross_section(rng, n_assets=12, factor_names=factor_names)
    planted = pd.Series([0.02, -0.01, 0.015, 0.005], index=factor_names)

    returns = exposures @ planted  # zero residual by construction

    factor_returns, residuals = estimate_period_factor_returns(exposures, returns)

    pd.testing.assert_series_equal(factor_returns, planted, check_exact=False, rtol=1e-8, atol=1e-10)
    assert np.allclose(residuals.to_numpy(), 0.0, atol=1e-8)


def test_period_regression_recovers_planted_factor_returns_with_small_noise():
    rng = np.random.default_rng(22)
    factor_names = ["market", "size", "momentum", "carry"]
    exposures = _synthetic_cross_section(rng, n_assets=40, factor_names=factor_names)
    planted = pd.Series([0.02, -0.01, 0.015, 0.005], index=factor_names)

    returns = exposures @ planted + rng.normal(0.0, 1e-4, size=len(exposures))
    returns = pd.Series(returns, index=exposures.index)

    factor_returns, _ = estimate_period_factor_returns(exposures, returns)

    for name in factor_names:
        assert factor_returns[name] == pytest.approx(planted[name], abs=5e-4)


def test_period_regression_needs_more_assets_than_factors():
    rng = np.random.default_rng(23)
    factor_names = ["market", "size", "momentum", "carry"]
    exposures = _synthetic_cross_section(rng, n_assets=3, factor_names=factor_names)
    returns = pd.Series(rng.normal(0, 0.01, size=3), index=exposures.index)
    with pytest.raises(InsufficientDataError, match="at least 5 assets"):
        estimate_period_factor_returns(exposures, returns)


def test_period_regression_aligns_on_common_assets_and_drops_nan_rows():
    rng = np.random.default_rng(24)
    factor_names = ["market", "size", "momentum", "carry"]
    exposures = _synthetic_cross_section(rng, n_assets=6, factor_names=factor_names)
    returns = exposures @ pd.Series([0.01, 0.0, 0.0, 0.0], index=factor_names)
    returns = pd.Series(returns, index=exposures.index)
    # An asset only in returns (no exposure row) is excluded, not imputed.
    returns["ghost"] = 0.5
    # A NaN exposure row is also excluded.
    exposures = exposures.copy()
    exposures.loc["asset0", "size"] = np.nan

    factor_returns, residuals = estimate_period_factor_returns(exposures, returns)
    assert "ghost" not in residuals.index
    assert "asset0" not in residuals.index


def test_factor_return_panel_runs_every_shared_period():
    rng = np.random.default_rng(25)
    factor_names = ["market", "size", "momentum", "carry"]
    periods = pd.date_range("2026-01-01", periods=5, freq="D", tz="UTC")
    planted = pd.Series([0.02, -0.01, 0.015, 0.005], index=factor_names)

    exposures_by_period, returns_by_period = {}, {}
    for t in periods:
        exposures = _synthetic_cross_section(rng, n_assets=10, factor_names=factor_names)
        exposures_by_period[t] = exposures
        returns_by_period[t] = exposures @ planted

    factor_panel, residual_panel = estimate_factor_return_panel(exposures_by_period, returns_by_period)

    assert list(factor_panel.index) == list(periods)
    assert list(factor_panel.columns) == factor_names
    for t in periods:
        for name in factor_names:
            assert factor_panel.loc[t, name] == pytest.approx(planted[name], abs=1e-8)
    assert residual_panel.shape[0] == len(periods)


def test_factor_return_panel_only_uses_periods_common_to_both_inputs():
    rng = np.random.default_rng(26)
    factor_names = ["market", "size", "momentum", "carry"]
    t0 = pd.Timestamp("2026-01-01", tz="UTC")
    t1 = pd.Timestamp("2026-01-02", tz="UTC")
    exposures_by_period = {t0: _synthetic_cross_section(rng, 10, factor_names)}
    returns_by_period = {
        t0: pd.Series(rng.normal(0, 0.01, 10), index=exposures_by_period[t0].index),
        t1: pd.Series(rng.normal(0, 0.01, 10), index=[f"asset{i}" for i in range(10)]),
    }
    factor_panel, _ = estimate_factor_return_panel(exposures_by_period, returns_by_period)
    assert list(factor_panel.index) == [t0]


def test_factor_return_panel_raises_on_no_common_periods():
    with pytest.raises(InsufficientDataError):
        estimate_factor_return_panel({}, {})


def test_factor_return_panel_names_the_offending_period_on_failure():
    rng = np.random.default_rng(27)
    factor_names = ["market", "size", "momentum", "carry"]
    t0 = pd.Timestamp("2026-01-01", tz="UTC")
    bad_exposures = _synthetic_cross_section(rng, n_assets=2, factor_names=factor_names)
    bad_returns = pd.Series(rng.normal(0, 0.01, 2), index=bad_exposures.index)
    with pytest.raises(InsufficientDataError, match="2026-01-01"):
        estimate_factor_return_panel({t0: bad_exposures}, {t0: bad_returns})
