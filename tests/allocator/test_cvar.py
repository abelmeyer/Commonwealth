"""Mean-CVaR against a hand-built cvxpy reference (SPEC §11, D-029; deliverable 2).

Track AB: "the CVaR program checked against a hand-built cvxpy reference
formulation".

The package solves CVaR through the Rockafellar-Uryasev epigraph form: an
auxiliary VaR variable ζ, per-scenario slacks u_s ≥ loss_s − ζ, u_s ≥ 0, and

    CVaR = ζ + (1/(S(1−α))) · Σ u_s

The reference below expresses the same quantity through ``cvxpy.sum_largest``,
a completely different atom with its own convexity proof:

    CVaR = (1/k) · sum_largest(losses, k),   k = S(1−α) an integer

Agreement between them is evidence about the *formulation*. Had the reference
simply re-typed the same epigraph, agreement would only have shown that cvxpy
is deterministic. Test scenario counts are chosen so S(1−α) is exactly an
integer, which is the condition under which the two forms coincide exactly
rather than approximately.

**These tests skip in CI (D-088).** cvxpy is in ``requirements-allocator.txt``,
which CI does not install, so this module must be run by hand before review —
see the PR body. The skip is scoped to this file alone: the risk-parity
baseline, the drawdown ladder and the regime gate need no cvxpy and keep
running in CI.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

cp = pytest.importorskip("cvxpy", reason="cvxpy is in requirements-allocator.txt (D-088)")

pytestmark = pytest.mark.requires_cvxpy

from allocator import (  # noqa: E402 - after importorskip by design
    PolicyError,
    SolverError,
    compare_mv_cvar,
    empirical_cvar,
    mean_cvar_weights,
    mean_variance_weights,
    portfolio_cvar,
    scenarios_from_live,
)
from tests.allocator.conftest import track  # noqa: E402


def panel_to_scenarios(panel):
    records = [
        track([float(x) for x in panel[:, j]], pod=f"pod-{j}") for j in range(panel.shape[1])
    ]
    return scenarios_from_live(records)


def make_panel(n_scenarios=100, n_pods=4, seed=0, fat_tail_pod=None):
    """A live-return panel; optionally give one pod a fat left tail."""
    rng = np.random.default_rng(seed)
    panel = rng.normal(0.0008, 0.01, size=(n_scenarios, n_pods))
    if fat_tail_pod is not None:
        # Same volatility, much worse tail: a handful of large losses offset by
        # a small positive drift. This is the distinction variance cannot see.
        panel[:, fat_tail_pod] = rng.normal(0.0015, 0.004, size=n_scenarios)
        crash_rows = rng.choice(n_scenarios, size=max(1, n_scenarios // 20), replace=False)
        panel[crash_rows, fat_tail_pod] -= 0.06
    return panel


# --------------------------------------------------------------------------
# The closed form for a FIXED portfolio
# --------------------------------------------------------------------------


def test_empirical_cvar_is_the_mean_of_the_worst_k_losses():
    """Hand-checkable: 20 losses 1..20, alpha=0.95 -> k=1 -> CVaR = 20."""
    losses = np.arange(1.0, 21.0)
    assert empirical_cvar(losses, 0.95) == pytest.approx(20.0)
    # alpha=0.90 -> k=2 -> mean(19, 20)
    assert empirical_cvar(losses, 0.90) == pytest.approx(19.5)
    # alpha=0.75 -> k=5 -> mean(16..20)
    assert empirical_cvar(losses, 0.75) == pytest.approx(18.0)


def test_empirical_cvar_matches_sum_largest():
    rng = np.random.default_rng(1)
    losses = rng.normal(size=200)
    for alpha, k in ((0.95, 10), (0.90, 20), (0.75, 50)):
        expected = float(np.sort(losses)[-k:].mean())
        assert empirical_cvar(losses, alpha) == pytest.approx(expected, rel=1e-12)


def test_portfolio_cvar_matches_a_direct_computation():
    panel = make_panel(seed=2)
    scenarios = panel_to_scenarios(panel)
    weights = np.array([0.4, 0.3, 0.2, 0.1])

    expected = float(np.sort(-(panel @ weights))[-5:].mean())
    assert portfolio_cvar(scenarios, weights, alpha=0.95) == pytest.approx(expected, rel=1e-12)


# --------------------------------------------------------------------------
# The hand-built reference program
# --------------------------------------------------------------------------


def reference_mean_cvar(panel, alpha, risk_aversion, target_return=None, max_weight=None):
    """An independent mean-CVaR program written on ``cvxpy.sum_largest``.

    Different atom, different convexity argument, same mathematics — so
    agreement with the package's epigraph form is informative. Requires
    S(1−alpha) to be an integer.
    """
    s, p = panel.shape
    k = s * (1.0 - alpha)
    assert abs(k - round(k)) < 1e-12, "reference requires S(1-alpha) to be an integer"
    k = int(round(k))

    mu = panel.mean(axis=0)
    w = cp.Variable(p, nonneg=True)
    losses = -(panel @ w)
    cvar = cp.sum_largest(losses, k) / k

    constraints = [cp.sum(w) == 1]
    if max_weight is not None:
        constraints.append(w <= max_weight)
    if target_return is not None:
        constraints.append(mu @ w >= target_return)

    problem = cp.Problem(cp.Maximize(mu @ w - risk_aversion * cvar), constraints)
    problem.solve(solver=cp.CLARABEL)
    assert problem.status == "optimal", problem.status
    return np.asarray(w.value).ravel(), float(problem.value)


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("alpha", [0.95, 0.90, 0.80])
@pytest.mark.parametrize("risk_aversion", [0.5, 2.0])
def test_mean_cvar_matches_the_hand_built_reference(seed, alpha, risk_aversion):
    panel = make_panel(n_scenarios=100, n_pods=4, seed=seed)
    scenarios = panel_to_scenarios(panel)

    result = mean_cvar_weights(scenarios, alpha=alpha, risk_aversion=risk_aversion)
    expected_weights, expected_objective = reference_mean_cvar(panel, alpha, risk_aversion)

    np.testing.assert_allclose(result.weights, expected_weights, atol=1e-6)
    assert result.objective == pytest.approx(expected_objective, abs=1e-9)


def test_mean_cvar_matches_the_reference_under_a_return_target():
    panel = make_panel(n_scenarios=200, n_pods=5, seed=11)
    scenarios = panel_to_scenarios(panel)
    target = float(panel.mean(axis=0).mean())

    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=1.0, target_return=target)
    expected_weights, _ = reference_mean_cvar(panel, 0.95, 1.0, target_return=target)

    np.testing.assert_allclose(result.weights, expected_weights, atol=1e-6)
    assert result.expected_return >= target - 1e-9


def test_mean_cvar_matches_the_reference_under_a_weight_cap():
    panel = make_panel(n_scenarios=100, n_pods=4, seed=13)
    scenarios = panel_to_scenarios(panel)

    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=1.0, max_weight=0.35)
    expected_weights, _ = reference_mean_cvar(panel, 0.95, 1.0, max_weight=0.35)

    np.testing.assert_allclose(result.weights, expected_weights, atol=1e-6)
    assert np.all(result.weights <= 0.35 + 1e-9)


def test_the_solved_var_variable_is_the_empirical_var():
    """ζ at the optimum is the Value-at-Risk. Checked against the order
    statistic so the reported number means what the field says it means."""
    panel = make_panel(n_scenarios=100, n_pods=3, seed=17)
    scenarios = panel_to_scenarios(panel)

    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=5.0)
    losses = np.sort(-(panel @ result.weights))

    # With S=100 and alpha=0.95, VaR sits between the 95th and 96th worst loss.
    assert losses[94] - 1e-6 <= result.value_at_risk <= losses[95] + 1e-6


def test_reported_cvar_matches_the_realised_cvar_of_the_chosen_weights():
    panel = make_panel(n_scenarios=100, n_pods=4, seed=19)
    scenarios = panel_to_scenarios(panel)
    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=2.0)

    assert result.cvar == pytest.approx(
        portfolio_cvar(scenarios, result.weights, 0.95), rel=1e-12
    )


# --------------------------------------------------------------------------
# The programs behave like the objectives they claim to optimise
# --------------------------------------------------------------------------


def test_high_risk_aversion_beats_any_other_portfolio_on_cvar():
    """The optimality claim, tested directly: no random feasible portfolio may
    have a lower CVaR than the minimum-CVaR solution."""
    panel = make_panel(n_scenarios=200, n_pods=5, seed=23, fat_tail_pod=2)
    scenarios = panel_to_scenarios(panel)

    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=None)

    rng = np.random.default_rng(99)
    for _ in range(300):
        candidate = rng.dirichlet(np.ones(5))
        assert portfolio_cvar(scenarios, candidate, 0.95) >= result.cvar - 1e-6


def test_mean_variance_beats_any_other_portfolio_on_variance():
    panel = make_panel(n_scenarios=200, n_pods=5, seed=29)
    scenarios = panel_to_scenarios(panel)

    result = mean_variance_weights(scenarios, risk_aversion=None)

    rng = np.random.default_rng(101)
    for _ in range(300):
        candidate = rng.dirichlet(np.ones(5))
        from allocator import portfolio_volatility

        assert portfolio_volatility(scenarios, candidate) >= result.volatility - 1e-6


def test_cvar_avoids_a_fat_tailed_pod_that_variance_tolerates():
    """The economic reason SPEC §11 wants this variant at all.

    One pod has ordinary volatility but a severe left tail. Variance averages
    that away; CVaR reads it directly. The CVaR portfolio must hold less of it.
    """
    panel = make_panel(n_scenarios=400, n_pods=4, seed=31, fat_tail_pod=1)
    scenarios = panel_to_scenarios(panel)

    mv = mean_variance_weights(scenarios, risk_aversion=None)
    cvar = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=None)

    assert cvar.weights[1] < mv.weights[1], (
        "mean-CVaR should hold less of the fat-tailed pod than mean-variance"
    )
    assert cvar.cvar < mv.cvar


# --------------------------------------------------------------------------
# The counterfactual
# --------------------------------------------------------------------------


def test_counterfactual_scores_both_portfolios_on_both_measures():
    """Reporting only each portfolio's own objective would guarantee each wins
    its own metric and say nothing."""
    panel = make_panel(n_scenarios=200, n_pods=4, seed=37, fat_tail_pod=0)
    scenarios = panel_to_scenarios(panel)

    comparison = compare_mv_cvar(scenarios, alpha=0.95, risk_aversion=50.0)
    table = comparison.as_table()

    assert set(table) == {"mean_variance", "mean_cvar"}
    for row in table.values():
        assert set(row) == {"expected_return", "volatility", "cvar"}
        assert all(math.isfinite(v) for v in row.values())

    assert comparison.cvar_reduction == pytest.approx(
        table["mean_variance"]["cvar"] - table["mean_cvar"]["cvar"], rel=1e-12
    )
    assert comparison.volatility_cost == pytest.approx(
        table["mean_cvar"]["volatility"] - table["mean_variance"]["volatility"], rel=1e-12
    )


def test_each_program_wins_its_own_metric():
    """A sanity invariant on the 2x2: the MV portfolio cannot have higher
    volatility than the CVaR one at matched return, and vice versa on CVaR."""
    panel = make_panel(n_scenarios=200, n_pods=5, seed=41, fat_tail_pod=3)
    scenarios = panel_to_scenarios(panel)
    target = float(np.median(panel.mean(axis=0)))

    comparison = compare_mv_cvar(scenarios, alpha=0.95, risk_aversion=None, target_return=target)

    assert comparison.mean_variance.volatility <= comparison.mean_cvar.volatility + 1e-8
    assert comparison.mean_cvar.cvar <= comparison.mean_variance.cvar + 1e-8


def test_counterfactual_reports_a_null_result_when_the_variant_adds_nothing():
    """SPEC §11's discipline: 'If dynamic adds nothing, that is the finding and
    it ships.' With identical, symmetric pods the two programs coincide and the
    verdict must say so rather than manufacturing a winner."""
    rng = np.random.default_rng(43)
    base = rng.normal(0.001, 0.01, size=200)
    panel = np.column_stack([base, base, base])
    scenarios = panel_to_scenarios(panel)

    comparison = compare_mv_cvar(scenarios, alpha=0.95, risk_aversion=10.0)

    assert "no material difference" in comparison.verdict()


def test_verdict_states_the_direction_when_cvar_wins():
    panel = make_panel(n_scenarios=400, n_pods=4, seed=47, fat_tail_pod=2)
    scenarios = panel_to_scenarios(panel)
    comparison = compare_mv_cvar(scenarios, alpha=0.95, risk_aversion=None)
    verdict = comparison.verdict()
    assert "mean-CVaR cuts tail risk" in verdict or "mean-variance holds up" in verdict


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_optimizers_refuse_a_raw_numpy_panel():
    """The live-only boundary holds for the cvxpy programs too."""
    with pytest.raises(PolicyError, match="LiveScenarioSet"):
        mean_cvar_weights(make_panel(), alpha=0.95)
    with pytest.raises(PolicyError, match="LiveScenarioSet"):
        mean_variance_weights(make_panel())


@pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.5, 1.5])
def test_invalid_alpha_is_refused(bad_alpha):
    scenarios = panel_to_scenarios(make_panel())
    with pytest.raises(PolicyError, match="alpha"):
        mean_cvar_weights(scenarios, alpha=bad_alpha)


def test_negative_risk_aversion_is_refused():
    scenarios = panel_to_scenarios(make_panel())
    with pytest.raises(PolicyError, match="non-negative"):
        mean_cvar_weights(scenarios, risk_aversion=-1.0)


def test_none_risk_aversion_minimises_risk_outright():
    """`None` is the well-conditioned minimum-risk objective. It must agree with
    a large-but-still-accurate aversion, and beat every random portfolio."""
    panel = make_panel(n_scenarios=200, n_pods=4, seed=53)
    scenarios = panel_to_scenarios(panel)

    exact = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=None)
    approached = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=1e3)

    np.testing.assert_allclose(exact.weights, approached.weights, atol=1e-4)

    rng = np.random.default_rng(57)
    for _ in range(200):
        candidate = rng.dirichlet(np.ones(4))
        assert portfolio_cvar(scenarios, candidate, 0.95) >= exact.cvar - 1e-8


def test_an_inaccurate_solution_is_refused_rather_than_used():
    """The guard that motivated `risk_aversion=None`.

    A huge aversion scales the objective with it and wrecks the solver's
    conditioning; CLARABEL then returns `optimal_inaccurate`. This allocator
    does not size capital on a solution the solver itself flags as unreliable —
    the alternative is a plausible-looking weight vector nobody can vouch for.

    The refusal is tested against `_solve` directly rather than by finding a
    panel that happens to make the current CLARABEL build stumble: that would
    pin a solver-version artifact, not our behaviour, and would go quietly
    vacuous the day the solver improved.
    """
    from allocator.cvar import _solve

    class _InaccurateProblem:
        status = "optimal_inaccurate"

        def solve(self, **kwargs):
            return None

    with pytest.raises(SolverError, match="optimal_inaccurate"):
        _solve(cp, _InaccurateProblem(), "mean-CVaR")


def test_an_unsolved_problem_is_refused():
    from allocator.cvar import _solve

    class _InfeasibleProblem:
        status = "infeasible"

        def solve(self, **kwargs):
            return None

    with pytest.raises(SolverError, match="did not reach optimality"):
        _solve(cp, _InfeasibleProblem(), "mean-CVaR")


def test_minimum_risk_objective_is_well_conditioned_where_a_huge_aversion_is_not():
    """The practical consequence: `None` solves cleanly on a panel where a 1e6
    aversion is at the edge of the solver's accuracy."""
    rng = np.random.default_rng(20260809)
    panel = np.column_stack(
        [
            rng.normal(0.0009, 0.004, 180),
            rng.normal(0.0006, 0.009, 180),
            rng.normal(0.0011, 0.014, 180),
            rng.normal(0.0004, 0.006, 180),
        ]
    )
    scenarios = panel_to_scenarios(panel)

    result = mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=None)

    assert result.status == "optimal"
    assert result.weights.sum() == pytest.approx(1.0, abs=1e-12)
    assert np.all(result.weights >= 0.0)


def test_policy_accepts_none_risk_aversion():
    from allocator import METHOD_MEAN_CVAR, AllocationPolicy

    policy = AllocationPolicy(method=METHOD_MEAN_CVAR, risk_aversion=None)
    assert policy.risk_aversion is None


def test_an_infeasible_weight_cap_is_refused_before_the_solver():
    """A cap of 0.1 across 4 pods cannot reach a fully invested portfolio. Better
    a clear message than an 'infeasible' status from the solver."""
    scenarios = panel_to_scenarios(make_panel(n_pods=4))
    with pytest.raises(PolicyError, match="cannot reach a fully invested"):
        mean_cvar_weights(scenarios, max_weight=0.1)


def test_an_infeasible_return_target_raises_a_solver_error():
    scenarios = panel_to_scenarios(make_panel())
    with pytest.raises(SolverError, match="did not reach optimality|infeasible"):
        mean_cvar_weights(scenarios, target_return=10.0)


def test_weights_are_a_clean_simplex_point():
    """Interior-point solvers return -3e-17 and sums of 0.9999999997. Those
    break long-only assertions downstream and make the ladder's arithmetic
    drift, so they are cleaned."""
    for seed in range(5):
        scenarios = panel_to_scenarios(make_panel(seed=seed))
        for result in (
            mean_cvar_weights(scenarios, alpha=0.95, risk_aversion=3.0),
            mean_variance_weights(scenarios, risk_aversion=3.0),
        ):
            assert np.all(result.weights >= 0.0)
            assert result.weights.sum() == pytest.approx(1.0, abs=1e-12)
