"""factors.attribution: the two acceptance tests the charter names by name.

1. Attribution on synthetic returns with PLANTED loadings recovers them.
2. A pure-noise portfolio attributes ~nothing to every factor -- the
   false-positive direction, checked against an independently-derived OLS
   standard error rather than an eyeballed tolerance, so the bound is a
   real statistical statement and not a number tuned to make one seed pass.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from factors.attribution import attribute_returns
from factors.errors import InsufficientDataError

FACTOR_NAMES = ["market", "size", "momentum", "carry"]


def _synthetic_factor_returns(rng, n_periods, scales):
    idx = pd.date_range("2020-01-01", periods=n_periods, freq="D", tz="UTC")
    data = {name: rng.normal(0.0, scale, n_periods) for name, scale in zip(FACTOR_NAMES, scales)}
    return pd.DataFrame(data, index=idx)


def _ols_standard_errors(x_with_intercept, residuals):
    """Independent reference: Var(beta_hat) = sigma^2 (X'X)^-1, textbook OLS.

    Written directly from the formula rather than reusing anything in
    ``factors.attribution`` -- the point is a second, differently-derived
    check on the same fitted residuals.
    """
    n, p = x_with_intercept.shape
    dof = n - p
    sigma2 = float(np.sum(residuals ** 2)) / dof
    xtx_inv = np.linalg.inv(x_with_intercept.T @ x_with_intercept)
    return np.sqrt(sigma2 * np.diag(xtx_inv))


def test_attribution_recovers_planted_loadings():
    rng = np.random.default_rng(101)
    n_periods = 750
    factor_returns = _synthetic_factor_returns(rng, n_periods, scales=[0.02, 0.01, 0.015, 0.005])

    planted_alpha = 0.0003
    planted_loadings = pd.Series({"market": 0.8, "size": -0.3, "momentum": 0.5, "carry": 1.2})
    noise_std = 0.002
    noise = rng.normal(0.0, noise_std, n_periods)
    target = planted_alpha + (factor_returns[FACTOR_NAMES] * planted_loadings).sum(axis=1) + noise
    target = pd.Series(target, index=factor_returns.index)

    result = attribute_returns(target, factor_returns)

    assert result.alpha == pytest.approx(planted_alpha, abs=5e-4)
    for name in FACTOR_NAMES:
        assert result.loadings[name] == pytest.approx(planted_loadings[name], abs=0.05)
    assert result.r_squared > 0.9
    assert result.is_repackaged_beta is True


def test_attribution_bookkeeping_identity_holds_exactly():
    """Every dollar of return is accounted for as alpha, a named factor, or
    residual -- no double counting, nothing dropped."""
    rng = np.random.default_rng(102)
    factor_returns = _synthetic_factor_returns(rng, 200, scales=[0.02, 0.01, 0.015, 0.005])
    target = pd.Series(rng.normal(0.0003, 0.01, 200), index=factor_returns.index)

    result = attribute_returns(target, factor_returns)

    reconstructed = (
        result.alpha * result.n_periods
        + result.factor_contribution.sum()
        + result.residual_contribution
    )
    assert reconstructed == pytest.approx(result.total_return, abs=1e-9)
    assert result.total_return == pytest.approx(float(target.sum()), abs=1e-9)


def test_pure_noise_portfolio_attributes_nothing_to_any_factor():
    """The false-positive direction: a target genuinely independent of every
    factor must not show a loading distinguishable from zero, and the
    factors collectively must not explain its variance."""
    rng = np.random.default_rng(103)
    n_periods = 2000
    factor_returns = _synthetic_factor_returns(rng, n_periods, scales=[0.02, 0.01, 0.015, 0.005])
    noise_target = pd.Series(rng.normal(0.0002, 0.02, n_periods), index=factor_returns.index)

    result = attribute_returns(noise_target, factor_returns)

    x = np.column_stack([np.ones(n_periods), factor_returns[FACTOR_NAMES].to_numpy()])
    fitted = x @ np.concatenate([[result.alpha], result.loadings[FACTOR_NAMES].to_numpy()])
    residuals = noise_target.to_numpy() - fitted
    standard_errors = _ols_standard_errors(x, residuals)
    loading_se = dict(zip(["alpha"] + FACTOR_NAMES, standard_errors))

    for name in FACTOR_NAMES:
        assert abs(result.loadings[name]) < 4.0 * loading_se[name]

    assert result.r_squared < 0.05
    assert result.is_repackaged_beta is False


def test_attribute_returns_aligns_on_intersection_never_imputing():
    rng = np.random.default_rng(104)
    factor_returns = _synthetic_factor_returns(rng, 20, scales=[0.02, 0.01, 0.015, 0.005])
    # Target only covers the first 15 periods -- the rest must be excluded,
    # not treated as a zero return.
    short_target = pd.Series(
        rng.normal(0, 0.01, 15), index=factor_returns.index[:15],
    )
    result = attribute_returns(short_target, factor_returns)
    assert result.n_periods == 15


def test_attribute_returns_needs_enough_periods_for_degrees_of_freedom():
    rng = np.random.default_rng(105)
    factor_returns = _synthetic_factor_returns(rng, 4, scales=[0.02, 0.01, 0.015, 0.005])
    target = pd.Series(rng.normal(0, 0.01, 4), index=factor_returns.index)
    with pytest.raises(InsufficientDataError, match="at least 6"):
        attribute_returns(target, factor_returns)


def test_a_flat_target_is_degenerate_not_perfectly_explained():
    """A return that never moved has no variance for the factors to explain.

    ``ss_tot`` for a constant series is float dust (~1e-30), not 0.0, so the
    old exact ``ss_tot == 0.0`` guard missed and ``r_squared`` became a ratio
    of two noise terms — 1.0 exactly on this input, with fitted loadings of
    ~1e-15. ``is_repackaged_beta`` is a SPEC §11 verdict input, so that is a
    tribute convicted of disguised beta on no evidence.
    """
    rng = np.random.default_rng(107)
    factor_returns = _synthetic_factor_returns(rng, 7, scales=[0.02, 0.01, 0.015, 0.005])
    flat = pd.Series(np.full(7, 1.1), index=factor_returns.index)

    result = attribute_returns(flat, factor_returns)

    assert np.isnan(result.r_squared)
    assert result.is_repackaged_beta is False
    assert result.alpha == pytest.approx(1.1)
    assert np.allclose(result.loadings.to_numpy(), 0.0, atol=1e-9)


def test_the_degeneracy_floor_scales_with_the_targets_own_level():
    """Dust comes from representing the level, so the floor tracks ``max|y|``.

    A flat series at zero carries no representation error at all and is
    degenerate by exact arithmetic; a flat series at 1e6 carries ~1e-10 of it.
    Both must read as degenerate, which a fixed absolute tolerance chosen for
    either end would get wrong at the other.
    """
    rng = np.random.default_rng(108)
    factor_returns = _synthetic_factor_returns(rng, 12, scales=[0.02, 0.01, 0.015, 0.005])
    for level in (0.0, 1e-6, 0.002, 1.1, 1e6):
        flat = pd.Series(np.full(12, level), index=factor_returns.index)
        result = attribute_returns(flat, factor_returns)
        assert np.isnan(result.r_squared), level
        assert result.is_repackaged_beta is False, level


def test_a_resolvable_move_is_still_measured_however_small():
    """The floor refuses to compute R², it does not swallow real variance.

    Deviations of ~1e-6 on a level of 1.1 are twenty orders of magnitude above
    the degeneracy floor, so the regression still answers — a floor that
    silently declared small-but-real moves unmeasurable would hide exactly the
    hedged-book attribution this flag exists to make.
    """
    rng = np.random.default_rng(109)
    factor_returns = _synthetic_factor_returns(rng, 40, scales=[0.02, 0.01, 0.015, 0.005])
    target = pd.Series(
        1.1 + 1e-6 * factor_returns["market"].to_numpy(), index=factor_returns.index
    )
    result = attribute_returns(target, factor_returns)
    assert not np.isnan(result.r_squared)
    assert result.r_squared > 0.99
    assert result.loadings["market"] == pytest.approx(1e-6, rel=1e-6)


def test_is_repackaged_beta_threshold_is_configurable():
    rng = np.random.default_rng(106)
    factor_returns = _synthetic_factor_returns(rng, 300, scales=[0.02, 0.01, 0.015, 0.005])
    loadings = pd.Series({"market": 0.3, "size": 0.0, "momentum": 0.0, "carry": 0.0})
    target = (factor_returns[FACTOR_NAMES] * loadings).sum(axis=1) + rng.normal(0, 0.015, 300)
    target = pd.Series(target, index=factor_returns.index)

    lenient = attribute_returns(target, factor_returns, repackaged_beta_r_squared_threshold=0.99)
    strict = attribute_returns(target, factor_returns, repackaged_beta_r_squared_threshold=0.01)

    assert lenient.is_repackaged_beta is False
    assert strict.is_repackaged_beta is True
