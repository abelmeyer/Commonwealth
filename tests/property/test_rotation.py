"""Regime-rotation hysteresis over ALL signal sequences (SPEC §11, RULES §5).

RULES §5: "Regime label from the Observatory must persist >= 5 trading days
before any tilt; structural rotations <= 1 per 2 weeks."

Both clauses are universally quantified over signal *histories*, and the
adversary is precisely the history nobody wrote down: ``tests/allocator/
test_rotation.py`` pins an every-tick oscillation, a run just under the floor, a
sustained change and a post-rotation flicker — four sequences a person imagined.
The cap is a claim about all of them at once, including the ones with irregular
observation gaps, low-confidence readings interleaved, three labels rather than
two, and a caller-supplied ``last_rotation_on`` that predates the history.

The second thing generated here is the pipeline consequence. A rotation is only
real when it moves the book, and RULES §5's gross column is *absolute*: "stress
-> 60% gross" must take 40% off the table rather than redistribute it. That
makes ``sum(weights) + cash == 1`` a joint claim about the rotation stage and
the drawdown ladder, and the existing allocator properties exercise the ladder
path only — no property has ever run ``allocate`` with a rotation table attached.
"""
from __future__ import annotations

import datetime as _dt
import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from allocator import (  # noqa: E402
    AllocationPolicy,
    LiveReturnObservation,
    PolicyError,
    RegimeObservation,
    allocate,
    live_track_record,
)
from allocator.errors import (  # noqa: E402
    InsufficientLiveTrackError,
    SolverError,
    UndefinedStatisticError,
)
from allocator.regime import HysteresisPolicy  # noqa: E402
from allocator.rotation import (  # noqa: E402
    FAMILY_CARRY,
    FAMILY_MOMENTUM,
    FAMILY_REVERSAL,
    REGIME_CHOP_LOW_TREND,
    REGIME_RISK_ON_LOW_VOL,
    REGIME_STRESS_DELEVERAGING,
    RotationRow,
    RotationTable,
    rules_rotation_table,
    simulate_rotation,
)

pytestmark = pytest.mark.property

EPOCH = _dt.date(2026, 1, 1)
SUM_TOLERANCE = 1e-9

LABELS = (REGIME_RISK_ON_LOW_VOL, REGIME_STRESS_DELEVERAGING, REGIME_CHOP_LOW_TREND)
FAMILIES = (FAMILY_CARRY, FAMILY_REVERSAL, FAMILY_MOMENTUM)


@st.composite
def histories(draw, max_days=140, max_len=45):
    """A strictly date-increasing Observatory history with arbitrary gaps.

    Gaps matter: ``_run_length_days`` counts a CALENDAR span, deliberately, so
    that a missed reading does not shorten a regime that in fact persisted. That
    choice is only safe if the rotation cap still binds across the same gaps,
    which a regularly-sampled history can never test.
    """
    length = draw(st.integers(min_value=1, max_value=max_len))
    offsets = draw(
        st.lists(
            st.integers(min_value=0, max_value=max_days),
            min_size=length,
            max_size=length,
            unique=True,
        )
    )
    offsets = sorted(offsets)
    return [
        RegimeObservation(
            EPOCH + _dt.timedelta(days=offset),
            draw(st.sampled_from(LABELS)),
            draw(st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)),
        )
        for offset in offsets
    ]


@st.composite
def policies(draw):
    return HysteresisPolicy(
        persistence_days=draw(st.integers(min_value=1, max_value=10)),
        min_days_between_rotations=draw(st.integers(min_value=0, max_value=30)),
        min_confidence=draw(
            st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)
        ),
    )


# ------------------------------------------------------------- the cap


@given(
    history=histories(),
    policy=policies(),
    initial=st.one_of(st.none(), st.sampled_from(LABELS)),
    prior_rotation=st.one_of(st.none(), st.integers(min_value=-60, max_value=30)),
)
@settings(max_examples=60)
def test_no_two_rotations_are_ever_closer_than_the_pre_registered_window(
    history, policy, initial, prior_rotation
):
    """Under ANY signal sequence, consecutive rotations are >= the cap apart.

    RULES §5's "<= 1 structural rotation / 2 weeks" is a bound on the whole
    path, and a path is where it can fail: each individual decision can be
    locally correct while the carried ``last_rotation_on`` fails to advance, or
    advances to the wrong date, and the book churns. The cost of that failure is
    paid in turnover on a signal the hysteresis exists to disbelieve.
    """
    last_rotation_on = (
        None if prior_rotation is None else EPOCH + _dt.timedelta(days=prior_rotation)
    )
    path = simulate_rotation(
        history,
        policy=policy,
        initial_regime=initial,
        initial_last_rotation_on=last_rotation_on,
    )
    dates = [step.as_of for step in path.rotations()]
    for earlier, later in zip(dates, dates[1:]):
        assert (later - earlier).days >= policy.min_days_between_rotations, (
            f"rotated on {earlier} and again on {later}, inside a "
            f"{policy.min_days_between_rotations}-day cap"
        )
    if last_rotation_on is not None and dates:
        assert (dates[0] - last_rotation_on).days >= policy.min_days_between_rotations


@given(
    history=histories(),
    policy=policies(),
    initial=st.one_of(st.none(), st.sampled_from(LABELS)),
)
@settings(max_examples=60)
def test_a_signal_that_never_earns_a_rotation_leaves_the_book_exactly_where_it_was(
    history, policy, initial
):
    """No qualifying run means the walk is the identity on the carried state.

    This is the idempotence half of hysteresis: if nothing rotated, nothing may
    have changed — not the effective regime, and not the rotation clock. A
    machine that quietly advanced ``last_rotation_on`` on a *refused* rotation
    would pass every "does it rotate?" test and still corrupt the cap for the
    next genuine signal, which would then be blocked for a fortnight it never
    earned.
    """
    path = simulate_rotation(history, policy=policy, initial_regime=initial)
    assume(not path.rotations())
    assert path.final_regime == initial
    assert path.final_last_rotation_on is None
    for step in path.steps:
        assert step.regime_before == step.regime_after == initial
        assert step.decision.effective_regime == initial


@given(history=histories(), policy=policies(), initial=st.one_of(st.none(), st.sampled_from(LABELS)))
@settings(max_examples=40)
def test_the_book_is_only_ever_positioned_for_a_label_the_signal_actually_carried(
    history, policy, initial
):
    """The effective regime is always the initial one or a label from the history.

    The gate is allowed to hold, and allowed to move to something the Observatory
    said. It is not allowed to invent a third thing — which is what a
    stale-candidate bug looks like from the outside: a book positioned for a
    regime nobody ever reported.
    """
    path = simulate_rotation(history, policy=policy, initial_regime=initial)
    seen = {obs.label for obs in history} | {initial}
    for step in path.steps:
        assert step.regime_after in seen
        assert step.decision.effective_regime in seen
        assert step.decision.persisted_days >= 0


@given(history=histories(), policy=policies())
@settings(max_examples=40)
def test_every_rotation_states_a_cause_and_a_qualifying_run(history, policy):
    """A rotation always carries a reason and a run at least as long as the floor.

    "Persist >= N days before any tilt" is a *precondition*, so it must hold at
    every rotation the walk produced, not merely be checked somewhere in the
    code. And a rotation with an empty ``reason`` would be a capital move with
    no recorded justification — the thing the audit trail exists to make
    impossible.
    """
    path = simulate_rotation(history, policy=policy)
    for step in path.rotations():
        assert step.decision.reason.strip()
        assert step.decision.persisted_days >= policy.persistence_days
        assert step.regime_after == step.decision.candidate_regime
        assert step.regime_after != step.regime_before
        assert step.last_rotation_on == step.as_of


@given(
    history=histories(),
    policy=policies(),
    initial=st.one_of(st.none(), st.sampled_from(LABELS)),
)
@settings(max_examples=30)
def test_the_walk_is_a_pure_function_of_its_history_and_carried_state(
    history, policy, initial
):
    """Same inputs, same path — every time.

    ``simulate_rotation`` is the loop a live deployment runs daily. If it were
    not pure, the flip test would not be evidence about production, and two
    replays of the same day could disagree about whether capital moved.
    """
    first = simulate_rotation(history, policy=policy, initial_regime=initial)
    second = simulate_rotation(history, policy=policy, initial_regime=initial)
    assert [(s.as_of, s.regime_after, s.rotated) for s in first.steps] == [
        (s.as_of, s.regime_after, s.rotated) for s in second.steps
    ]


@given(history=histories())
@settings(max_examples=30)
def test_a_history_that_is_not_strictly_increasing_is_always_refused(history):
    """Two readings for one date, or a reading out of order, is never silently used.

    The run-length calculation reads the history as a timeline. Fed a duplicated
    or reversed date it would still return a number, and the number would be
    wrong in the direction that grants a rotation early.
    """
    assume(len(history) >= 2)
    scrambled = list(history)
    scrambled.insert(0, scrambled[-1])
    with pytest.raises(PolicyError):
        simulate_rotation(scrambled)


# ------------------------------------------------------------- the table


@given(regime=st.one_of(st.none(), st.text(max_size=12), st.sampled_from(LABELS)))
def test_an_unnamed_regime_is_always_neutral_and_never_a_refusal(regime):
    """No pre-registered view on a label means do nothing — not error, not guess.

    The Observatory owns its own vocabulary and may emit a label this table has
    never seen. Refusing to allocate would take the whole book offline over a
    string; guessing a tilt would be an un-pre-registered capital decision.
    """
    table = rules_rotation_table()
    row = table.row_for(regime)
    assert 0.0 < row.gross <= 1.0
    assert table.gross_for(regime) == row.gross
    if regime not in table.regimes:
        assert row.is_neutral and row.gross == 1.0


@given(
    pods=st.lists(st.text(alphabet="abcdef", min_size=1, max_size=3), min_size=1, max_size=5,
                  unique=True),
    families=st.lists(st.sampled_from(FAMILIES), min_size=1, max_size=5),
    regime=st.sampled_from(LABELS),
)
def test_every_pod_multiplier_comes_from_the_pre_registered_row(pods, families, regime):
    """A pod's multiplier is either its family's tilt or exactly 1.0 — never anything else.

    "carry −50%" is a cut aimed at a family, and the only two honest answers for
    any pod are "you are in that family, here is the cut" and "you are not, no
    change". A third value would mean the table had been interpolated, which is
    a parameter nobody pre-registered.
    """
    mapping = {pod: families[i % len(families)] for i, pod in enumerate(pods)}
    table = rules_rotation_table()
    row = table.row_for(regime)
    multipliers = table.pod_multipliers(regime, mapping, pods)
    assert set(multipliers) == set(pods)
    for pod, multiplier in multipliers.items():
        assert multiplier == row.family_tilts.get(mapping[pod], 1.0)
        assert multiplier > 0.0


@given(
    pods=st.lists(st.text(alphabet="abcdef", min_size=1, max_size=3), min_size=2, max_size=5,
                  unique=True),
    regime=st.sampled_from(LABELS),
    dropped=st.integers(min_value=0, max_value=4),
)
def test_a_pod_with_no_declared_family_is_never_silently_exempt(pods, regime, dropped):
    """A missing family always raises rather than defaulting to no tilt.

    The failure this forbids is asymmetric: a pod quietly exempted from
    "carry −50%" keeps full size through the exact regime the row was written
    to shrink it in, and nothing in the resulting weight vector says so.
    """
    victim = pods[dropped % len(pods)]
    mapping = {pod: FAMILY_CARRY for pod in pods if pod != victim}
    with pytest.raises(PolicyError):
        rules_rotation_table().pod_multipliers(regime, mapping, pods)


@given(
    gross=st.floats(min_value=0.05, max_value=0.99, allow_nan=False, allow_infinity=False),
    tilt=st.floats(min_value=0.1, max_value=3.0, allow_nan=False, allow_infinity=False),
    ref=st.sampled_from(["", "   ", "\t"]),
)
def test_a_table_that_moves_capital_always_names_its_pre_registration(gross, tilt, ref):
    """Any non-neutral row without a RULES reference is refused, for every row shape.

    SPEC §11: "tilt table written in RULES.md before going live." A gross cut or
    a family tilt invented after a drawdown is not a regime model, and the check
    belongs in the code that applies it rather than in a reviewer's memory.
    """
    from allocator.errors import PreRegistrationError

    with pytest.raises(PreRegistrationError):
        RotationTable(ref, rows={"r": RotationRow(gross=gross)})
    with pytest.raises(PreRegistrationError):
        RotationTable(ref, rows={"r": RotationRow(gross=1.0, family_tilts={FAMILY_CARRY: tilt})})


# ----------------------------------------------- gross reaches the book as cash


def _track(pod, returns):
    observations = [
        LiveReturnObservation(EPOCH + _dt.timedelta(days=i), float(r), f"recon-{pod}-{i}")
        for i, r in enumerate(returns)
    ]
    return live_track_record(pod, observations, 252)


@st.composite
def rotating_books(draw, length=60):
    """Two live pods with declared families, plus a regime history to gate on.

    Each pod's live returns must have some dispersion. A pod whose returns never
    moved gives the risk-parity baseline a zero-variance row, which
    ``allocator.risk_parity.validate_covariance`` refuses outright ("a
    zero-variance pod would take an unbounded risk-parity weight") — a real and
    correct refusal, but a statement about the baseline rather than about the
    rotation stage this property is testing.
    """
    pods = ["pod-a", "pod-b"]
    records = []
    for pod in pods:
        returns = draw(
            st.lists(
                st.floats(min_value=-0.05, max_value=0.05, allow_nan=False,
                          allow_infinity=False, allow_subnormal=False),
                min_size=length,
                max_size=length,
            )
        )
        assume(len(set(returns)) > 1)
        records.append(_track(pod, returns))
    families = {pod: draw(st.sampled_from(FAMILIES)) for pod in pods}
    label = draw(st.sampled_from(LABELS))
    # A run long enough to clear the 5-day persistence floor, so the gross stage
    # is genuinely reached rather than held by hysteresis on every example.
    history = [
        RegimeObservation(EPOCH + _dt.timedelta(days=length - 10 + i), label, 1.0)
        for i in range(9)
    ]
    return records, families, history, label


@given(book=rotating_books())
@settings(max_examples=20)
def test_a_regime_gross_cut_releases_to_cash_and_never_levers_the_survivors(book):
    """``sum(weights) + cash == 1`` with the RULES §5 rotation table attached.

    The gross column is ABSOLUTE. If stage 3b renormalised — the obvious,
    wrong "fix" — a stress regime would keep the book fully invested while
    reporting a 60% gross, and the deleveraging row would have inverted its own
    purpose. The invariant catches that from the only direction that always
    works: the book plus the cash it released must still be the whole book.

    Also asserted: the allocated total never EXCEEDS the regime's gross. That is
    what makes "60% gross" a statement about capital at risk rather than a label
    on the audit line.
    """
    records, families, history, _ = book
    policy = AllocationPolicy(rotation_table=rules_rotation_table(), pod_families=families)
    try:
        result = allocate(records, policy=policy, regime_history=history)
    except (InsufficientLiveTrackError, UndefinedStatisticError, SolverError):
        # A degenerate live track is a real data condition and refusing is the
        # documented answer to it. PolicyError is deliberately NOT caught: the
        # policy above is constructed valid, so a refusal from it would be a
        # finding, and catching it would let this property pass by refusing
        # every example.
        return

    total = sum(result.weights.values())
    assert abs(total + result.cash_weight - 1.0) <= SUM_TOLERANCE
    assert result.cash_weight >= -SUM_TOLERANCE
    for pod, weight in result.weights.items():
        assert math.isfinite(weight) and weight >= 0.0, f"{pod} -> {weight}"

    gross = policy.rotation_table.gross_for(result.regime_decision.effective_regime)
    assert total <= gross + SUM_TOLERANCE, (
        f"allocated {total} of the book under a {gross:.0%} gross regime"
    )
    stage_names = [stage.name for stage in result.stages]
    assert "regime_gross" in stage_names
    assert stage_names.index("regime_gross") < stage_names.index("drawdown_ladder")


def test_a_sustained_stress_regime_really_does_take_forty_percent_off_the_table():
    """The companion that stops the property above from passing by refusal or by hold.

    Every claim above is conditional — on the allocation succeeding, and on the
    hysteresis gate having actually rotated. A pipeline that refused everything,
    or a gate that never rotated, would satisfy all of them. This pins one
    concrete sustained stress signal end to end and asserts the numbers RULES §5
    names: 60% invested, 40% in cash, released rather than redistributed.
    """
    returns = [0.001 * ((i % 7) - 3) for i in range(60)]
    records = [_track(pod, returns) for pod in ("pod-a", "pod-b")]
    families = {"pod-a": FAMILY_CARRY, "pod-b": FAMILY_MOMENTUM}
    history = [
        RegimeObservation(EPOCH + _dt.timedelta(days=50 + i), REGIME_STRESS_DELEVERAGING, 1.0)
        for i in range(9)
    ]
    policy = AllocationPolicy(rotation_table=rules_rotation_table(), pod_families=families)
    result = allocate(records, policy=policy, regime_history=history)

    assert result.regime_decision.rotated is True
    assert result.regime_decision.effective_regime == REGIME_STRESS_DELEVERAGING
    assert sum(result.weights.values()) == pytest.approx(0.60, abs=1e-9)
    assert result.cash_weight == pytest.approx(0.40, abs=1e-9)
