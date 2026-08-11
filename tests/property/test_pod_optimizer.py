"""Pod-optimizer invariants over arbitrary feasible programs (SPEC §11).

``maximize αᵀw − λ·wᵀΣw − c(|w−w_prev|)`` subject to per-name limits, a gross
cap, a net band and factor-exposure bands. ``tests/allocator/test_pod_optimizer.py``
pins the objective's accounting and a set of hand-built programs; what it cannot
do is quantify over the *constraint set*, which is where a solved program can be
wrong without looking wrong. A weight vector that breaches its gross cap by 3%
is not obviously anomalous on inspection — it is a number of the right shape and
the right sign — and the audit trail reports the breach as a fact rather than as
an error, because ``PodOptimization.gross`` is measured from the solution rather
than checked against the cap.

**cvxpy is a native dependency CI does not install (D-031/D-088).** This module
therefore skips twice over: once on hypothesis, once on cvxpy, both with stated
reasons that ``pytest -rs`` prints. Run it by hand and report counts.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)
pytest.importorskip(
    "cvxpy",
    reason="cvxpy is not installed — the pod optimizer's program cannot be solved "
    "(D-031/D-088: this suite is run by hand, not in CI)",
)

import numpy as np  # noqa: E402
from hypothesis import assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from allocator.errors import ConvergenceError, PolicyError, SolverError  # noqa: E402
from allocator.pod import FactorExposureBands, pod_optimizer_weights  # noqa: E402
from allocator.turnover import turnover_penalty_from_cost_model  # noqa: E402

pytestmark = pytest.mark.property

ASSETS = ("BTC-USD", "ETH-USD", "SOL-USD")

#: Slack for a constraint an interior-point solver satisfies numerically. Loose
#: enough not to flag solver noise, far tighter than any economically meaningful
#: breach — a pod 1e-6 of NAV over its gross cap is not the failure this looks for.
SOLVER_TOLERANCE = 1e-6

finite = dict(allow_nan=False, allow_infinity=False, allow_subnormal=False)

alphas = st.floats(min_value=-0.2, max_value=0.2, **finite)
#: Previous weights are kept well inside the tightest cap a program may declare,
#: so the sampled turnover span always covers the largest permitted trade and the
#: optimizer's span guard is not what the property ends up exercising.
prev_weights = st.floats(min_value=-0.4, max_value=0.4, **finite)


@st.composite
def covariances(draw, n=3):
    """A symmetric positive-definite name-level covariance."""
    factors = draw(
        st.lists(
            st.lists(st.floats(min_value=-1.0, max_value=1.0, **finite), min_size=n, max_size=n),
            min_size=n,
            max_size=n,
        )
    )
    a = np.array(factors, dtype=float)
    return a @ a.T / n + np.eye(n) * 1e-3


@st.composite
def programs(draw):
    """A complete, feasible pod program plus its declared caps."""
    assets = ASSETS
    penalty = turnover_penalty_from_cost_model(
        list(assets),
        nav_usd=draw(st.floats(min_value=1e5, max_value=1e9, **finite)),
        urgency=draw(st.floats(min_value=0.0, max_value=1.0, **finite)),
        tod=draw(st.integers(min_value=0, max_value=23)),
        max_trade_fraction=2.0,
    )
    name_cap = draw(st.floats(min_value=0.05, max_value=1.0, **finite))
    gross_cap = draw(st.floats(min_value=0.05, max_value=1.5, **finite))
    net_min = draw(st.floats(min_value=-1.0, max_value=0.0, **finite))
    net_max = draw(st.floats(min_value=0.0, max_value=1.0, **finite))
    return {
        "alphas": {a: draw(alphas) for a in assets},
        "sigma": draw(covariances()),
        "w_prev": {a: draw(prev_weights) for a in assets},
        "turnover": penalty,
        "risk_aversion": draw(st.floats(min_value=0.0, max_value=20.0, **finite)),
        "max_name_weight": name_cap,
        "gross_cap": gross_cap,
        "net_range": (net_min, net_max),
    }


def _solve(program):
    """Solve, or report that the SOLVER declined — a legitimate numerical answer.

    A numerically awkward program is a real condition and ``SolverError`` is the
    documented response to it. What is deliberately NOT caught here is
    ``PolicyError``: it is a sibling of ``SolverError`` under ``AllocatorError``,
    so a helper written as ``except AllocatorError`` would swallow an
    input-validation refusal too — and every solve-based property in this file
    would then pass vacuously the day a refactor made the optimizer reject its
    own generated inputs. The programs below are constructed valid, so a
    ``PolicyError`` here is a finding, not a skip, and it propagates.
    """
    try:
        return pod_optimizer_weights(**program)
    except (SolverError, ConvergenceError):
        return None


# --------------------------------------------------------- the constraints


def test_an_ordinary_pod_program_really_does_solve():
    """The companion that stops every property above from passing by refusal.

    ``_solve`` returns ``None`` when the solver declines, and each property then
    skips that example. An optimizer that declined *everything* would satisfy all
    of them. This pins one concrete, entirely ordinary program — three names, a
    positive-definite Σ, a flat book to trade into — and asserts it reaches a
    real answer that moves weight.
    """
    penalty = turnover_penalty_from_cost_model(list(ASSETS), nav_usd=1e7)
    result = pod_optimizer_weights(
        alphas={"BTC-USD": 0.04, "ETH-USD": 0.01, "SOL-USD": -0.02},
        sigma=np.diag([0.04, 0.06, 0.09]),
        w_prev={a: 0.0 for a in ASSETS},
        turnover=penalty,
        risk_aversion=1.0,
        max_name_weight=0.5,
        gross_cap=1.0,
        net_range=(-1.0, 1.0),
    )
    assert result.gross > 0.0, "the optimizer declined to take any position at all"
    assert result.total_turnover > 0.0
    assert result.penalty_charged >= result.modeled_cost - 1e-12


@given(program=programs())
@settings(max_examples=25)
def test_a_solved_pod_respects_every_cap_it_declared(program):
    """Per-name, gross and net limits all hold on the returned weights.

    SPEC §11 lists these as constraints of the program, and the solver is
    trusted to honour them — but the trust is never re-checked on the way out,
    and the result object reports ``gross``/``net`` as measurements rather than
    as verified facts. If a future change lifted a constraint out of the
    program (a refactor that builds ``constraints`` conditionally, say), nothing
    in the return path would notice; this would.
    """
    result = _solve(program)
    assume(result is not None)

    weights = result.weight_vector()
    net_min, net_max = program["net_range"]
    assert np.all(np.isfinite(weights))
    assert np.abs(weights).max() <= program["max_name_weight"] + SOLVER_TOLERANCE
    assert result.gross <= program["gross_cap"] + SOLVER_TOLERANCE
    assert net_min - SOLVER_TOLERANCE <= result.net <= net_max + SOLVER_TOLERANCE
    assert result.gross == pytest.approx(float(np.abs(weights).sum()))
    assert result.net == pytest.approx(float(weights.sum()))


@given(program=programs())
@settings(max_examples=25)
def test_the_program_never_charges_less_than_the_cost_model_at_its_own_solution(program):
    """``penalty_charged >= modeled_cost``, on every solved program.

    The chord interpolant over-estimates between knots and is exact at them, so
    the penalty the program paid must bound the Arena cost model's own value at
    the same weights. This is the same claim ``tests/property/test_turnover.py``
    makes about the penalty in isolation, re-asserted at the point where it
    actually decides capital — the two can only diverge if the optimizer
    evaluated the penalty at a different trade vector than it charged for, which
    is exactly the kind of drift a refactor introduces silently.
    """
    result = _solve(program)
    assume(result is not None)
    assert result.penalty_charged >= result.modeled_cost - 1e-12


@given(program=programs())
@settings(max_examples=25)
def test_the_reported_turnover_is_the_distance_actually_travelled(program):
    """``turnover_fractions[a] == |w[a] − w_prev[a]|`` for every name.

    The audit trail's turnover row is what a post-mortem reads to decide whether
    a rebalance was worth it. If it were computed from anything other than the
    two weight vectors it claims to compare, the whole cost-attribution story
    would be unfalsifiable.
    """
    result = _solve(program)
    assume(result is not None)
    for asset in result.assets:
        expected = abs(result.weights[asset] - result.previous_weights[asset])
        assert result.turnover_fractions[asset] == pytest.approx(expected, abs=1e-12)
    assert result.total_turnover == pytest.approx(
        sum(result.turnover_fractions.values()), abs=1e-12
    )


@given(program=programs())
@settings(max_examples=20)
def test_the_objective_reconciles_with_its_own_three_terms(program):
    """``objective == alpha_term − risk_term − penalty_charged``, always.

    A decomposition nobody re-adds is a decomposition that can drift. This one
    is what ``explain()`` prints for the audit record, so the sum has to be the
    number the program actually maximised, on every input rather than on the
    worked example.
    """
    result = _solve(program)
    assume(result is not None)
    assert result.objective == pytest.approx(
        result.alpha_term - result.risk_term - result.penalty_charged, abs=1e-12
    )
    assert result.risk_term >= -1e-12, "a positive-definite Σ cannot yield negative variance"
    assert math.isfinite(result.penalty_charged) and result.penalty_charged >= 0.0


# ------------------------------------------------------------- the refusals


@given(
    prev=st.floats(min_value=0.5, max_value=5.0, **finite),
    span=st.floats(min_value=0.01, max_value=0.5, **finite),
)
@settings(max_examples=20)
def test_a_penalty_too_short_to_price_the_permitted_trades_is_always_refused(prev, span):
    """The optimizer never runs where its penalty would extrapolate.

    Past the last chord the piecewise-linear penalty falls BELOW a convex cost
    model, so a program allowed to trade further than the penalty was sampled
    would be systematically under-charged for its largest trades — the ones that
    cost the most. The guard has to hold for every combination of caps and prior
    weights, not just the one in the example suite, because the largest
    permitted trade is ``min(name_cap, gross_cap) + |w_prev|`` and a caller
    controls all three independently.
    """
    penalty = turnover_penalty_from_cost_model(
        list(ASSETS), nav_usd=1e7, max_trade_fraction=span
    )
    # By construction the permitted trade (1.0 + prev >= 1.5) always exceeds the
    # sampled span (<= 0.5), so every generated case is one the guard must catch.
    with pytest.raises(PolicyError):
        pod_optimizer_weights(
            alphas={a: 0.01 for a in ASSETS},
            sigma=np.eye(3),
            w_prev={a: prev for a in ASSETS},
            turnover=penalty,
            max_name_weight=1.0,
            gross_cap=1.0,
        )


@given(
    fake=st.one_of(
        st.none(),
        st.floats(min_value=0.0, max_value=100.0, **finite),
        st.text(max_size=6),
        st.dictionaries(st.sampled_from(ASSETS), st.floats(min_value=0.0, max_value=1.0, **finite),
                        max_size=3),
    )
)
def test_a_turnover_penalty_that_is_not_the_arena_cost_model_is_always_refused(fake):
    """Nothing but a factory-built ``TurnoverPenalty`` is accepted, by identity.

    "c(·) = Arena cost model" (SPEC §11) is only a real constraint if there is
    no other way to supply a cost curve. A bps number, a dict of per-asset
    costs, or a look-alike object would each be a hand-typed turnover price, and
    the audit trail would record it as if the cost model had produced it.
    """
    with pytest.raises(PolicyError):
        pod_optimizer_weights(
            alphas={a: 0.01 for a in ASSETS},
            sigma=np.eye(3),
            w_prev={a: 0.0 for a in ASSETS},
            turnover=fake,
        )


@given(
    missing=st.sampled_from(ASSETS),
    extra=st.text(alphabet="XYZ", min_size=1, max_size=3),
)
@settings(max_examples=20)
def test_a_name_the_cost_model_cannot_price_is_never_optimized(missing, extra):
    """Every optimized asset must carry a sampled cost curve.

    A name with no curve would either crash mid-solve or, worse, be treated as
    free to trade — making it the optimizer's preferred name for absorbing
    turnover, purely because nobody priced it.
    """
    assume(extra not in ASSETS)
    penalty = turnover_penalty_from_cost_model([a for a in ASSETS if a != missing], nav_usd=1e7)
    with pytest.raises(PolicyError):
        pod_optimizer_weights(
            alphas={a: 0.01 for a in ASSETS},
            sigma=np.eye(3),
            w_prev={a: 0.0 for a in ASSETS},
            turnover=penalty,
        )


@given(
    lower=st.floats(min_value=-2.0, max_value=2.0, **finite),
    upper=st.floats(min_value=-2.0, max_value=2.0, **finite),
)
@settings(max_examples=25)
def test_declared_factor_bands_hold_at_the_solution_or_the_program_refuses(lower, upper):
    """``lower_f <= Σ_i B_if·w_i <= upper_f`` on the returned weights.

    A factor band is a risk limit expressed in exposure space; it is the one
    constraint whose breach is invisible in the weight vector itself, because
    checking it requires the loadings. If the band were ever attached to the
    program in the wrong orientation (``loadings @ w`` instead of
    ``loadings.T @ w``), a three-asset one-factor program would still solve and
    still look plausible.
    """
    assume(lower <= upper)
    loadings = {"BTC-USD": {"market": 1.0}, "ETH-USD": {"market": 0.8}, "SOL-USD": {"market": 1.4}}
    bands = FactorExposureBands(loadings, lower={"market": lower}, upper={"market": upper})
    penalty = turnover_penalty_from_cost_model(list(ASSETS), nav_usd=1e7)
    result = _solve(
        {
            "alphas": {"BTC-USD": 0.05, "ETH-USD": -0.03, "SOL-USD": 0.09},
            "sigma": np.eye(3) * 0.04,
            "w_prev": {a: 0.0 for a in ASSETS},
            "turnover": penalty,
            "exposure_bands": bands,
        }
    )
    assume(result is not None)
    exposure = sum(
        loadings[a]["market"] * result.weights[a] for a in result.assets
    )
    assert lower - SOLVER_TOLERANCE <= exposure <= upper + SOLVER_TOLERANCE
