"""Allocator weight invariants — and an honest account of what is testable today.

**There is no allocator on main.** SPEC §18 puts it in Phase 7 ("factor models +
shrinkage; pod optimizer; allocator with DD ladder"), the repo is in Phase 0,
and ``flows/allocator_flow.py`` is an explicitly-declared skeleton whose
``.run()`` raises ``NotImplementedError``. Track AM's charter asks for property
tests on allocator weights; this module delivers what can be delivered without
inventing the subject, and says plainly which is which:

1. **A live property against real code**: the allocator loop never returns an
   allocation for any input. An unbuilt allocator that silently returned ``{}``
   or a plausible-looking equal weighting would be far worse than one that
   refuses, because a caller would act on it.
2. **The invariants themselves, as executable oracles** (:func:`check_weights`,
   :func:`check_ladder_step`) — written now, from SPEC §11, while the ladder is
   still a specification rather than a defence of whatever gets built.
3. **Proof the oracles bite**, by running them against a compliant reference
   ladder (they pass on all generated inputs) and against deliberately broken
   ones (they fail).
4. **The property that will bind the real allocator**, skipped with a stated
   reason until the subject exists. ``pytest -rs`` prints that reason, which is
   the repo's existing convention for a test waiting on its phase (see the
   lookahead job in ``.github/workflows/ci.yml``) — a silent skip would read as
   a pass.

SPEC §11, verbatim: "risk-parity baseline across victor pods; scales with
**live** (never backtest) risk-adjusted performance; Millennium-style drawdown
ladder: −5% pod DD → allocation halved; −8% → benched."
"""
from __future__ import annotations

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from flows.allocator_flow import ALLOCATOR_LOOP, allocator_flow  # noqa: E402

pytestmark = pytest.mark.property

#: SPEC §11's two rungs, as magnitudes of drawdown.
HALVE_AT = 0.05
BENCH_AT = 0.08

#: Weights are floats; they sum to 1 in the sense floats can.
SUM_TOLERANCE = 1e-9


# --------------------------------------------------------------- the oracles


def check_weights(weights) -> None:
    """Assert the three invariants every allocation must satisfy.

    * **Non-negative.** A negative weight is a short of a pod — an instruction
      to take the opposite of a victor's positions, which is not a thing the
      allocator is permitted to decide. It would also mean a pod's own risk
      limits no longer bound the book built on top of it.
    * **Sums to one.** Under one, capital is silently idle and the reported
      exposure is not the real one; over one, the book is levered by an amount
      nobody approved. Both fail quietly, which is what makes this worth a test.
    * **Finite.** A NaN weight propagates into every downstream size and defeats
      every ``>`` comparison in the risk stack (see ``village/gate.py``).
    """
    import math

    assert weights, "an allocation over no pods is not an allocation"
    for pod, weight in weights.items():
        assert isinstance(weight, (int, float)) and not isinstance(weight, bool), (
            f"weight for {pod!r} is not a number: {weight!r}"
        )
        assert math.isfinite(float(weight)), f"weight for {pod!r} is not finite: {weight!r}"
        assert float(weight) >= 0.0, f"negative weight for {pod!r}: {weight!r}"
    total = math.fsum(float(w) for w in weights.values())
    assert abs(total - 1.0) <= SUM_TOLERANCE, f"weights sum to {total}, not 1"


def check_ladder_step(multiplier, shallower: float, deeper: float) -> None:
    """Assert the ladder is monotone and honours SPEC §11's two rungs.

    ``shallower`` and ``deeper`` are drawdown *magnitudes* (0.03 is a 3% loss
    from peak), with ``deeper >= shallower``.

    Monotonicity is the invariant that makes the ladder a risk control rather
    than a formula: losing more money must never buy a pod more capital. A
    non-monotone ladder can be perfectly reasonable at every tested example and
    still contain an interval where deepening a drawdown increases the
    allocation — exactly the kind of interval an example-based test walks past.
    """
    assert deeper >= shallower
    shallow_m = multiplier(shallower)
    deep_m = multiplier(deeper)

    assert 0.0 <= shallow_m <= 1.0, f"multiplier out of [0,1] at {shallower}: {shallow_m}"
    assert 0.0 <= deep_m <= 1.0, f"multiplier out of [0,1] at {deeper}: {deep_m}"
    assert deep_m <= shallow_m, (
        f"ladder is not monotone: dd {shallower} -> {shallow_m}, "
        f"deeper dd {deeper} -> {deep_m}"
    )
    for drawdown, value in ((shallower, shallow_m), (deeper, deep_m)):
        if drawdown >= BENCH_AT:
            assert value == 0.0, f"dd {drawdown} is past the bench rung but allocates {value}"
        elif drawdown >= HALVE_AT:
            assert value <= 0.5, f"dd {drawdown} is past the halve rung but allocates {value}"


# ------------------------------------------- 1. the live property, on main


@given(
    args=st.lists(st.one_of(st.integers(), st.text(max_size=5), st.none()), max_size=3),
    kwargs=st.dictionaries(st.text(alphabet="abc", min_size=1, max_size=3), st.integers(), max_size=3),
)
def test_the_unbuilt_allocator_never_returns_an_allocation(args, kwargs):
    """For ANY arguments, the allocator loop refuses rather than improvises.

    This is the property that protects the gap between now and Phase 7. A
    skeleton that returned an empty dict, or a plausible equal weighting, would
    be indistinguishable from a working allocator at the call site — and the one
    thing worse than no allocator is one that fabricates an answer.
    """
    with pytest.raises(NotImplementedError) as raised:
        allocator_flow(*args, **kwargs)
    message = str(raised.value)
    assert ALLOCATOR_LOOP.name in message
    assert ALLOCATOR_LOOP.not_implemented_reason in message


def test_the_skeleton_still_declares_its_schedule_and_dependencies():
    """Refusing to run is not the same as having nothing to say: the schedule
    and dependency graph are real today even though the body is not."""
    assert ALLOCATOR_LOOP.schedule
    assert ALLOCATOR_LOOP.depends_on
    assert "§11" in ALLOCATOR_LOOP.spec_ref


# ------------------------------- 2/3. the oracles, and proof that they bite


def reference_ladder(drawdown: float) -> float:
    """SPEC §11's ladder as a step function. NOT production code.

    Present so the oracles above are provably satisfiable and provably not
    vacuous. Whoever builds the real ladder is free to interpolate between the
    rungs — ``check_ladder_step`` permits any monotone shape that honours them.
    """
    if drawdown >= BENCH_AT:
        return 0.0
    if drawdown >= HALVE_AT:
        return 0.5
    return 1.0


drawdowns = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)


@given(a=drawdowns, b=drawdowns)
def test_the_reference_ladder_satisfies_the_ladder_invariants(a, b):
    shallower, deeper = min(a, b), max(a, b)
    check_ladder_step(reference_ladder, shallower, deeper)


@given(
    pods=st.lists(st.text(alphabet="pod-123", min_size=1, max_size=4), min_size=1, max_size=5,
                  unique=True),
    dd=st.lists(drawdowns, min_size=1, max_size=5),
)
def test_a_ladder_scaled_allocation_can_satisfy_the_weight_invariants(pods, dd):
    """An equal-weight baseline scaled by the ladder and renormalised satisfies
    every weight invariant — including when the ladder benches every pod, where
    the only correct answer is to hold cash rather than to renormalise zeros
    into a full book."""
    drawdown_by_pod = {pod: dd[index % len(dd)] for index, pod in enumerate(pods)}
    raw = {pod: reference_ladder(drawdown) for pod, drawdown in drawdown_by_pod.items()}
    total = sum(raw.values())
    if total == 0.0:
        weights = {"cash": 1.0}
    else:
        weights = {pod: value / total for pod, value in raw.items()}
        weights["cash"] = 0.0
    check_weights(weights)


# The three tests below assert that the oracles FAIL on broken inputs. That is
# an existential claim ("there is an input this rejects"), which `@given` cannot
# express — hypothesis falsifies universals. So they are example-based on
# purpose: without them, an oracle whose assertions had been weakened to
# `assert True` would leave every property above passing.


def test_the_weight_oracle_rejects_a_negative_weight():
    with pytest.raises(AssertionError, match="negative weight"):
        check_weights({"a": 1.5, "b": -0.5})


def test_the_weight_oracle_rejects_weights_that_do_not_sum_to_one():
    with pytest.raises(AssertionError, match="sum to"):
        check_weights({"a": 0.3, "b": 0.3})
    with pytest.raises(AssertionError, match="sum to"):
        check_weights({"a": 0.8, "b": 0.8})


def test_the_ladder_oracle_rejects_a_non_monotone_ladder():
    def rewards_losses(drawdown: float) -> float:
        return 1.0 if drawdown >= HALVE_AT else 0.4

    with pytest.raises(AssertionError, match="not monotone"):
        check_ladder_step(rewards_losses, 0.01, 0.06)

    def ignores_the_bench_rung(drawdown: float) -> float:
        return 0.25

    with pytest.raises(AssertionError, match="bench rung"):
        check_ladder_step(ignores_the_bench_rung, 0.09, 0.10)


# ------------------------- 4. the property that binds the real allocator


ALLOCATOR_MISSING = (
    "no allocator exists on main: SPEC §18 places it in Phase 7 and "
    "flows/allocator_flow.py is a declared skeleton. When it lands, delete this "
    "skip and point `allocate` at it — check_weights/check_ladder_step above are "
    "the assertions to run against it."
)


@pytest.mark.skip(reason=ALLOCATOR_MISSING)
@given(
    pods=st.lists(st.text(min_size=1, max_size=4), min_size=1, max_size=5, unique=True),
    drawdown_values=st.lists(drawdowns, min_size=1, max_size=5),
)
def test_real_allocator_weights_are_valid_and_the_ladder_is_monotone(pods, drawdown_values):  # pragma: no cover
    from allocator import allocate  # type: ignore  # noqa: F401

    drawdown_by_pod = {pod: drawdown_values[i % len(drawdown_values)] for i, pod in enumerate(pods)}
    weights = allocate(drawdown_by_pod)
    check_weights(weights)

    pod = pods[0]
    deeper = dict(drawdown_by_pod)
    deeper[pod] = min(1.0, drawdown_by_pod[pod] + 0.02)
    assert allocate(deeper)[pod] <= weights[pod], "deepening a drawdown raised the allocation"
