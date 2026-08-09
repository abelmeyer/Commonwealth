"""CVaR: the property the allocator actually consumes.

The headline is :func:`test_crash_cvar_exceeds_calm_cvar`. Everything else here
exists to stop that assertion being satisfied by accident — a generator that
gets the moments right and this ordering wrong is worse than useless, and one
that gets the ordering right because of a sign error somewhere is worse still.

So the ordering is checked four ways: against calm, across every horizon,
monotonically in the parameter that is supposed to cause it (systemic jump
intensity), and with the arithmetic itself pinned to a hand-worked discrete
example where VaR and CVaR can be read off by counting.
"""
from __future__ import annotations

import numpy as np
import pytest

from stress.cvar import (
    conditional_value_at_risk,
    cvar_from_paths,
    portfolio_cvar,
    portfolio_returns,
    scenario_matrix,
    value_at_risk,
)
from stress.params import (
    AssetParams,
    JumpParams,
    StressSpec,
    correlation_from_offdiagonals,
    equal_weights,
)
from stress.paths import generate_paths
from stress.scenarios import CALM, CRASH, FUNDING_STRESS, VOL_REGIME

SEED = 31337
N_PATHS = 8000
N_STEPS = 90
HORIZON = 30  # see SCENARIOS.md: long horizons saturate a long-only CVaR


@pytest.fixture(scope="module")
def books():
    """Equal-weight long and short books on the standard three-asset universe."""
    long_book = equal_weights(3)
    return long_book, -long_book


@pytest.fixture(scope="module")
def paths():
    return {
        spec.name: generate_paths(spec, N_PATHS, N_STEPS, SEED)
        for spec in (CALM, VOL_REGIME, CRASH, FUNDING_STRESS)
    }


# --- the arithmetic, against a case that can be counted ---------------------
def test_var_and_cvar_on_a_hand_worked_discrete_example():
    """Ten equally likely losses 1..10, α = 0.9.

    VaR is the smallest loss whose CDF reaches 0.9, i.e. 9. The worst 10% is
    the single scenario {10}, so CVaR = 10. Rockafellar–Uryasev reproduces
    that: 9 + (1/0.1)·mean((L−9)⁺) = 9 + 10·(1/10) = 10.
    """
    returns = -np.arange(1.0, 11.0)
    assert value_at_risk(returns, alpha=0.9) == pytest.approx(9.0)
    assert conditional_value_at_risk(returns, alpha=0.9) == pytest.approx(10.0)


def test_cvar_handles_ties_coherently():
    """Five scenarios, three of them tied at the worst loss, α = 0.6.

    VaR = 5 (the 60th percentile by inverted CDF). The naive "average the worst
    40%" would take 2 of 5 scenarios and also say 5; Rockafellar–Uryasev says
    5 + (1/0.4)·mean((L−5)⁺) = 5 + 0 = 5 too, and stays coherent as the tie is
    broken. The check that matters is that the tie does not throw.
    """
    returns = -np.array([1.0, 2.0, 5.0, 5.0, 5.0])
    assert value_at_risk(returns, alpha=0.6) == pytest.approx(5.0)
    assert conditional_value_at_risk(returns, alpha=0.6) == pytest.approx(5.0)


def test_cvar_is_never_below_var():
    rng = np.random.default_rng(0)
    for _ in range(20):
        returns = rng.normal(0.0, 0.2, 500)
        assert conditional_value_at_risk(returns) >= value_at_risk(returns) - 1e-12


def test_cvar_of_a_constant_book_is_minus_that_constant():
    assert conditional_value_at_risk(np.full(100, -0.25), alpha=0.9) == pytest.approx(0.25)
    assert conditional_value_at_risk(np.full(100, 0.25), alpha=0.9) == pytest.approx(-0.25)


def test_cvar_increases_with_the_confidence_level():
    returns = np.random.default_rng(1).normal(0.0, 0.2, 20_000)
    tails = [conditional_value_at_risk(returns, a) for a in (0.80, 0.90, 0.95, 0.99)]
    assert tails == sorted(tails)


def test_cvar_refuses_an_alpha_finer_than_the_scenario_count():
    """0.99 on 50 scenarios reports the single worst draw and calls it an
    expectation. That is a silent lie, so it raises."""
    returns = np.random.default_rng(2).normal(0.0, 0.2, 50)
    with pytest.raises(ValueError, match="fewer than one scenario in the tail"):
        conditional_value_at_risk(returns, alpha=0.99)
    assert conditional_value_at_risk(returns, alpha=0.90) > 0.0


@pytest.mark.parametrize("alpha", [0.0, 1.0, -0.1, 1.5])
def test_alpha_must_be_a_confidence_level(alpha):
    with pytest.raises(ValueError, match="confidence level"):
        value_at_risk(np.zeros(10), alpha=alpha)


def test_non_finite_scenarios_are_refused():
    with pytest.raises(ValueError, match="must all be finite"):
        conditional_value_at_risk(np.array([0.1, np.nan, -0.2] * 100))


# --- THE property the allocator consumes ------------------------------------
def test_crash_cvar_exceeds_calm_cvar(paths, books):
    """The charter's headline: a crash scenario must be tail-worse than a calm one.

    Equal-weight long book, 8000 scenarios, 30-step horizon, α = 0.95, net of
    funding — the exact configuration a mean-CVaR allocator would run.
    """
    long_book, _ = books
    calm = cvar_from_paths(
        paths["calm"], long_book, alpha=0.95, horizon_steps=HORIZON, net_of_funding=True
    )
    crash = cvar_from_paths(
        paths["crash"], long_book, alpha=0.95, horizon_steps=HORIZON, net_of_funding=True
    )
    assert crash > calm
    # Not marginally: the gap is the point. ~0.57 vs ~0.34 at this horizon.
    assert crash > 1.5 * calm


@pytest.mark.parametrize("alpha", [0.80, 0.90, 0.95, 0.99])
def test_crash_beats_calm_at_every_confidence_level(paths, books, alpha):
    long_book, _ = books
    assert cvar_from_paths(
        paths["crash"], long_book, alpha=alpha, horizon_steps=HORIZON
    ) > cvar_from_paths(paths["calm"], long_book, alpha=alpha, horizon_steps=HORIZON)


@pytest.mark.parametrize("horizon", [1, 5, 20, 30, 60, 90])
def test_the_scenario_ordering_holds_at_every_horizon(paths, books, horizon):
    """calm < vol_regime < crash, whatever horizon the allocator picks."""
    long_book, _ = books
    tails = [
        cvar_from_paths(paths[name], long_book, horizon_steps=horizon, net_of_funding=True)
        for name in ("calm", "vol_regime", "crash")
    ]
    assert tails == sorted(tails), tails


def test_cvar_is_monotone_in_the_systemic_jump_intensity():
    """The mechanism test: dial the one parameter that is *supposed* to drive
    the crash tail and nothing else, and the CVaR must follow it up.

    An ordering that came from a sign error or a mislabelled scenario would not
    survive this — there is only one scenario here, varied along one axis.
    """

    def tail(intensity):
        spec = StressSpec(
            name="probe",
            description="systemic jump intensity probe",
            assets=tuple(
                AssetParams(n, 0.0, 0.5, systemic_beta=1.0) for n in ("A", "B", "C")
            ),
            correlation=correlation_from_offdiagonals(3, uniform=0.5),
            systemic_jumps=JumpParams(intensity, -0.10, 0.04),
        )
        return cvar_from_paths(generate_paths(spec, 4000, 30, SEED), equal_weights(3))

    tails = [tail(lam) for lam in (0.0, 4.0, 16.0, 64.0)]
    assert tails == sorted(tails), tails
    assert tails[-1] > 2.0 * tails[0]


def test_correlated_shocks_make_a_diversified_book_riskier():
    """Diversification that only exists in calm markets is the belief the
    allocator must not be allowed to hold. Same marginals, correlation only."""

    def tail(rho):
        spec = StressSpec(
            name="rho",
            description="correlation probe",
            assets=tuple(AssetParams(n, 0.0, 0.6) for n in ("A", "B", "C")),
            correlation=correlation_from_offdiagonals(3, uniform=rho),
        )
        return cvar_from_paths(generate_paths(spec, 4000, 30, SEED), equal_weights(3))

    assert tail(0.0) < tail(0.5) < tail(0.95)


# --- the funding dimension --------------------------------------------------
def test_funding_flips_the_sign_of_a_short_books_tail(paths, books):
    """The funding-stress scenario's reason to exist.

    A short perp book *receives* funding in calm (positive rate = longs pay),
    so netting funding IMPROVES its tail. Under funding stress the rate
    inverts and the same netting makes it WORSE. A CVaR computed on price
    returns alone would miss the entire scenario — which is the finding this
    test encodes.
    """
    _, short_book = books
    for name, expect_worse in (("calm", False), ("funding_stress", True)):
        gross = cvar_from_paths(
            paths[name], short_book, horizon_steps=HORIZON, net_of_funding=False
        )
        net = cvar_from_paths(
            paths[name], short_book, horizon_steps=HORIZON, net_of_funding=True
        )
        assert (net > gross) is expect_worse, "{}: gross={:.4f} net={:.4f}".format(
            name, gross, net
        )


def test_funding_stress_is_tail_worse_than_calm_for_a_short_book(paths, books):
    _, short_book = books
    assert cvar_from_paths(
        paths["funding_stress"], short_book, horizon_steps=HORIZON, net_of_funding=True
    ) > cvar_from_paths(
        paths["calm"], short_book, horizon_steps=HORIZON, net_of_funding=True
    )


# --- the scenario matrix, i.e. the allocator's actual input -----------------
def test_scenario_matrix_is_one_row_per_scenario_and_one_column_per_asset(paths):
    matrix = scenario_matrix(paths["crash"], horizon_steps=HORIZON)
    assert matrix.shape == (N_PATHS, 3)
    assert np.all(np.isfinite(matrix))
    assert np.all(matrix > -1.0)


def test_scenario_matrix_preserves_cross_asset_structure(paths):
    """If the matrix were built per asset independently, the co-movement that
    justifies scenario-based CVaR would be gone by the time the allocator saw
    it. Crash correlations must show up in the matrix itself."""
    matrix = scenario_matrix(paths["crash"], horizon_steps=HORIZON)
    correlations = np.corrcoef(matrix, rowvar=False)
    assert correlations[0, 1] > 0.7
    assert correlations[0, 2] > 0.6


def test_portfolio_returns_do_not_silently_renormalize_weights():
    matrix = np.array([[0.10, -0.20], [0.30, 0.10]])
    np.testing.assert_allclose(
        portfolio_returns(matrix, np.array([1.0, -1.0])), [0.30, 0.20]
    )
    # A market-neutral book sums to zero; rescaling it to one would misstate
    # every loss the allocator is trying to bound.
    np.testing.assert_allclose(
        portfolio_returns(matrix, np.array([0.5, -0.5])), [0.15, 0.10]
    )


@pytest.mark.parametrize(
    "weights, message",
    [
        (np.array([1.0]), "one entry per asset"),
        (np.array([1.0, np.nan]), "must be finite"),
    ],
)
def test_portfolio_returns_validate_the_book(weights, message):
    with pytest.raises(ValueError, match=message):
        portfolio_returns(np.zeros((5, 2)), weights)


def test_portfolio_cvar_matches_the_two_step_route(paths, books):
    long_book, _ = books
    matrix = scenario_matrix(paths["crash"], horizon_steps=HORIZON, net_of_funding=True)
    assert portfolio_cvar(matrix, long_book) == pytest.approx(
        cvar_from_paths(
            paths["crash"], long_book, horizon_steps=HORIZON, net_of_funding=True
        )
    )


def test_a_one_dimensional_matrix_is_rejected():
    with pytest.raises(ValueError, match="must be 2-D"):
        portfolio_returns(np.zeros(5), np.zeros(5))
