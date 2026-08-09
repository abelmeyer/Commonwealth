"""Risk parity against closed-form cases (SPEC §11, deliverable 1).

Track AB: "equal-vol uncorrelated assets must produce equal risk-parity weights".
That is the headline case and it is pinned exactly below, alongside the other
situations where the ERC solution is known in closed form and can therefore be
asserted rather than eyeballed:

* Σ = σ²I (equal vol, uncorrelated)          -> exactly equal weights
* Σ diagonal, unequal vols                   -> exactly w_i ∝ 1/σ_i
* any 2×2 Σ, ANY correlation                 -> exactly w_i ∝ 1/σ_i
* equal vols, equal pairwise correlation ρ   -> exactly equal weights (symmetry)
* risk budgets b                             -> RC_i / RC_total == b_i

The two-asset case is the valuable one: it is the only closed form here that
holds for a *correlated* matrix, so it tests that the solver actually handles
off-diagonal terms rather than accidentally ignoring them — a bug every one of
the diagonal cases would sail straight past.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from allocator import (
    ConvergenceError,
    PolicyError,
    inverse_volatility_weights,
    relative_risk_contributions,
    risk_contributions,
    risk_parity_weights,
)

EXACT = 1e-12


# --------------------------------------------------------------------------
# The closed forms
# --------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2, 3, 5, 8, 20])
@pytest.mark.parametrize("sigma", [0.01, 0.2, 1.0, 7.5])
def test_equal_vol_uncorrelated_gives_exactly_equal_weights(n, sigma):
    """The headline closed form: Σ = σ²I -> w_i = 1/n, for every n and every σ."""
    cov = (sigma ** 2) * np.eye(n)
    weights = risk_parity_weights(cov)
    np.testing.assert_allclose(weights, np.full(n, 1.0 / n), rtol=0.0, atol=EXACT)


def test_equal_vol_uncorrelated_weights_are_scale_invariant():
    """Risk parity depends on Σ only up to a positive scalar. Multiplying the
    covariance by 10,000 (a units change from daily to annual) must not move a
    single weight — the property that lets the allocator ignore annualisation."""
    cov = np.diag([0.0004, 0.0009, 0.0016])
    base = risk_parity_weights(cov)
    scaled = risk_parity_weights(cov * 10_000.0)
    np.testing.assert_allclose(base, scaled, rtol=0.0, atol=EXACT)


@pytest.mark.parametrize(
    "vols",
    [
        (0.01, 0.02),
        (0.01, 0.02, 0.04),
        (0.005, 0.05, 0.015, 0.03),
        (0.1, 0.1, 0.1, 0.2),
    ],
)
def test_diagonal_covariance_gives_exactly_inverse_volatility_weights(vols):
    """Uncorrelated but unequal vols -> w_i ∝ 1/σ_i, exactly."""
    cov = np.diag(np.array(vols) ** 2)
    weights = risk_parity_weights(cov)

    inverse_vol = 1.0 / np.array(vols)
    expected = inverse_vol / inverse_vol.sum()

    np.testing.assert_allclose(weights, expected, rtol=0.0, atol=EXACT)
    np.testing.assert_allclose(weights, inverse_volatility_weights(cov), rtol=0.0, atol=EXACT)


@pytest.mark.parametrize("rho", [-0.95, -0.5, -0.1, 0.0, 0.1, 0.5, 0.9, 0.99])
@pytest.mark.parametrize("vols", [(0.01, 0.01), (0.01, 0.03), (0.02, 0.005)])
def test_two_assets_give_inverse_volatility_weights_for_any_correlation(rho, vols):
    """The closed form that exercises the off-diagonal terms.

    For n=2 the ERC solution is w ∝ 1/σ regardless of ρ. A solver that dropped
    the covariance terms entirely would pass every diagonal test above and fail
    nothing — except this one, which it also passes. So the *real* content is
    the pairing: this case plus `test_three_assets_correlated_is_not_inverse_vol`
    below, which shows the solver does use ρ when ρ actually matters.
    """
    s1, s2 = vols
    cov = np.array([[s1 ** 2, rho * s1 * s2], [rho * s1 * s2, s2 ** 2]])
    weights = risk_parity_weights(cov)

    inverse_vol = np.array([1.0 / s1, 1.0 / s2])
    expected = inverse_vol / inverse_vol.sum()

    np.testing.assert_allclose(weights, expected, rtol=0.0, atol=1e-10)


def test_three_assets_correlated_is_not_inverse_vol():
    """With n>2 correlations genuinely change the answer, and the solver must
    reflect that — otherwise the two-asset test above proves nothing."""
    s = 0.02
    cov = np.array(
        [
            [s ** 2, 0.9 * s * s, 0.0],
            [0.9 * s * s, s ** 2, 0.0],
            [0.0, 0.0, s ** 2],
        ]
    )
    weights = risk_parity_weights(cov)

    # Equal vols, so inverse-vol would say 1/3 each. The two highly-correlated
    # pods share a risk factor, so ERC must underweight both of them relative to
    # the independent one.
    assert weights[2] > 1.0 / 3.0 > weights[0]
    assert weights[0] == pytest.approx(weights[1], abs=EXACT)
    np.testing.assert_allclose(relative_risk_contributions(cov, weights), np.full(3, 1 / 3), atol=1e-10)


@pytest.mark.parametrize("rho", [0.0, 0.25, 0.75])
@pytest.mark.parametrize("n", [3, 4, 6])
def test_equal_vol_equicorrelated_gives_equal_weights(n, rho):
    """Symmetry: identical vols and identical pairwise correlations -> 1/n each."""
    s = 0.015
    cov = np.full((n, n), rho * s * s)
    np.fill_diagonal(cov, s * s)
    weights = risk_parity_weights(cov)
    np.testing.assert_allclose(weights, np.full(n, 1.0 / n), rtol=0.0, atol=1e-11)


@pytest.mark.parametrize("n", [3, 4, 6])
def test_equal_vol_equicorrelated_holds_to_the_edge_of_validity(n):
    """An equicorrelation matrix is only PSD for ρ > −1/(n−1) — its eigenvalues
    are 1+(n−1)ρ once and 1−ρ otherwise. Just inside that bound the answer is
    still exactly 1/n; just outside, the matrix is not a covariance at all and
    must be refused rather than solved."""
    s = 0.015
    lower_bound = -1.0 / (n - 1)

    just_inside = lower_bound + 1e-3
    cov = np.full((n, n), just_inside * s * s)
    np.fill_diagonal(cov, s * s)
    np.testing.assert_allclose(risk_parity_weights(cov), np.full(n, 1.0 / n), atol=1e-10)

    just_outside = lower_bound - 1e-3
    bad = np.full((n, n), just_outside * s * s)
    np.fill_diagonal(bad, s * s)
    with pytest.raises(PolicyError, match="positive semi-definite"):
        risk_parity_weights(bad)


def test_non_psd_covariance_is_refused_with_a_clear_message():
    """A negative eigenvalue claims some portfolio has negative variance. An
    optimizer handed one levers straight into that direction."""
    cov = np.array([[0.0004, 0.01], [0.01, 0.0009]])
    with pytest.raises(PolicyError, match="not positive semi-definite"):
        risk_parity_weights(cov)


def test_psd_check_tolerates_roundoff_negative_eigenvalues():
    """Ledoit-Wolf output can be PSD in exact arithmetic yet show an eigenvalue
    at -1e-19. Refusing those would make the estimator unusable."""
    base = np.diag([0.0004, 0.0009, 0.0016])
    nudged = base.copy()
    nudged[0, 0] -= 1e-20
    weights = risk_parity_weights(nudged)
    assert weights.sum() == pytest.approx(1.0, abs=EXACT)


# --------------------------------------------------------------------------
# The defining property, checked directly
# --------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(8))
def test_solution_equalises_risk_contributions(seed):
    """The definition itself: at the solution, every pod contributes equally.

    Random PSD matrices, so the property is checked on covariances nobody chose
    to be convenient.
    """
    rng = np.random.default_rng(seed)
    n = int(rng.integers(2, 9))
    factor = rng.normal(size=(n, n + 4))
    cov = factor @ factor.T / (n + 4) + np.eye(n) * 1e-4

    weights = risk_parity_weights(cov)

    assert weights.sum() == pytest.approx(1.0, abs=EXACT)
    assert np.all(weights > 0.0)
    contributions = relative_risk_contributions(cov, weights)
    np.testing.assert_allclose(contributions, np.full(n, 1.0 / n), rtol=0.0, atol=1e-9)


@pytest.mark.parametrize("seed", range(6))
def test_risk_budgets_are_honoured(seed):
    """With budgets b, relative risk contributions must equal b."""
    rng = np.random.default_rng(100 + seed)
    n = int(rng.integers(2, 7))
    factor = rng.normal(size=(n, n + 5))
    cov = factor @ factor.T / (n + 5) + np.eye(n) * 1e-4
    budgets = rng.uniform(0.5, 3.0, size=n)
    expected = budgets / budgets.sum()

    weights = risk_parity_weights(cov, budgets=budgets)

    np.testing.assert_allclose(
        relative_risk_contributions(cov, weights), expected, rtol=0.0, atol=1e-9
    )


def test_risk_contributions_sum_to_portfolio_volatility():
    """RC_i are an exact decomposition of portfolio vol — a property that fails
    loudly if the normalisation in the formula ever drifts."""
    cov = np.array([[0.0004, 0.0001, 0.0], [0.0001, 0.0009, 0.00005], [0.0, 0.00005, 0.0016]])
    weights = risk_parity_weights(cov)
    total = float(risk_contributions(cov, weights).sum())
    assert total == pytest.approx(math.sqrt(float(weights @ cov @ weights)), rel=1e-12)


def test_single_pod_takes_the_whole_book():
    np.testing.assert_allclose(risk_parity_weights(np.array([[0.04]])), np.array([1.0]), atol=EXACT)


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_zero_variance_pod_is_refused():
    """A pod with no measured variance would take an unbounded weight — the
    classic way a risk-parity book quietly becomes a single-name bet."""
    cov = np.diag([0.0004, 0.0])
    with pytest.raises(PolicyError, match="positive variance"):
        risk_parity_weights(cov)


def test_asymmetric_covariance_is_refused():
    with pytest.raises(PolicyError, match="symmetric"):
        risk_parity_weights(np.array([[0.04, 0.01], [0.02, 0.09]]))


def test_non_square_covariance_is_refused():
    with pytest.raises(PolicyError, match="square"):
        risk_parity_weights(np.zeros((2, 3)))


def test_non_finite_covariance_is_refused():
    with pytest.raises(PolicyError, match="non-finite"):
        risk_parity_weights(np.array([[0.04, np.nan], [np.nan, 0.09]]))


@pytest.mark.parametrize("bad", [[-1.0, 2.0], [0.0, 1.0]])
def test_non_positive_budgets_are_refused(bad):
    with pytest.raises(PolicyError, match="strictly positive"):
        risk_parity_weights(np.diag([0.04, 0.09]), budgets=bad)


def test_wrong_length_budgets_are_refused():
    with pytest.raises(PolicyError, match="shape"):
        risk_parity_weights(np.diag([0.04, 0.09]), budgets=[1.0, 1.0, 1.0])


def test_iteration_cap_raises_rather_than_returning_a_half_solution():
    """A partially-converged weight vector must never be returned silently:
    it looks entirely plausible and is wrong."""
    rng = np.random.default_rng(3)
    factor = rng.normal(size=(6, 10))
    cov = factor @ factor.T / 10 + np.eye(6) * 1e-6
    with pytest.raises(ConvergenceError, match="did not converge"):
        risk_parity_weights(cov, max_iterations=1, tolerance=1e-18)
