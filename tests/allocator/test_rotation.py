"""Rotation with hysteresis EXACTLY per the RULES §5 table — the simulated flip
test is the Phase 7 acceptance (SPEC §11, Track BB).

Two claims are pinned here, and each direction is a separate failure mode:

1. **Damping.** A regime signal oscillating at the boundary must NOT flip
   allocations each tick. If this fails, the book pays a structural rotation's
   turnover for noise, daily.
2. **Responsiveness.** A sustained regime change DOES rotate. If this fails,
   hysteresis has quietly become "never rotate", which passes every damping
   test forever and does nothing.

A test suite that checked only (1) could be satisfied by deleting the rotation
feature; only (2) makes (1) meaningful.

The table numbers are pinned against RULES §5 verbatim (gross 100%/60%/85%;
carry −50% → ×0.50, reversal +25% → ×1.25, momentum −30% → ×0.70; persistence
≥ 5 trading days; ≤ 1 structural rotation per 2 weeks). RULES marks them
"finalized at Phase 7 start via amendment; placeholders" — until that
amendment, THESE are the pre-registered numbers, and a drift in any of them is
a RULES change that must arrive as a dated amendment, not a code edit. If this
test fails after such an amendment, updating it IS the application of the
amendment; if it fails without one, the code is wrong.
"""
from __future__ import annotations

import datetime as _dt

import pytest

from allocator import (
    DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS,
    DEFAULT_PERSISTENCE_DAYS,
    FAMILY_CARRY,
    FAMILY_MOMENTUM,
    FAMILY_REVERSAL,
    REGIME_CHOP_LOW_TREND,
    REGIME_RISK_ON_LOW_VOL,
    REGIME_STRESS_DELEVERAGING,
    AllocationPolicy,
    PolicyError,
    PreRegistrationError,
    RegimeObservation,
    RegimeTiltTable,
    RotationRow,
    RotationTable,
    allocate,
    rules_rotation_table,
    simulate_rotation,
)
from tests.allocator.conftest import EPOCH, deterministic_returns, track

FAMILIES = {"pod-carry": FAMILY_CARRY, "pod-momo": FAMILY_MOMENTUM, "pod-rev": FAMILY_REVERSAL}


def three_family_pods(length=180):
    return [
        track(deterministic_returns(length, 0.0006, 0.004, phase=0.0), pod="pod-carry"),
        track(deterministic_returns(length, 0.0004, 0.008, phase=1.0), pod="pod-momo"),
        track(deterministic_returns(length, 0.0005, 0.012, phase=2.0), pod="pod-rev"),
    ]


def rules_policy():
    return AllocationPolicy(rotation_table=rules_rotation_table(), pod_families=FAMILIES)


def labels_to_history(labels, start=EPOCH):
    return [
        RegimeObservation(start + _dt.timedelta(days=i), label)
        for i, label in enumerate(labels)
    ]


# --------------------------------------------------------------------------
# The table, number by number, against RULES §5
# --------------------------------------------------------------------------


def test_the_table_carries_exactly_the_rules_regimes():
    table = rules_rotation_table()
    assert table.regimes == (
        REGIME_CHOP_LOW_TREND,
        REGIME_RISK_ON_LOW_VOL,
        REGIME_STRESS_DELEVERAGING,
    )
    assert "RULES.md §5" in table.preregistration_ref


def test_risk_on_row_is_gross_100_and_neutral():
    row = rules_rotation_table().row_for(REGIME_RISK_ON_LOW_VOL)
    assert row.gross == 1.0
    assert row.family_tilts == {}


def test_stress_row_is_gross_60_carry_minus_50_reversal_plus_25():
    row = rules_rotation_table().row_for(REGIME_STRESS_DELEVERAGING)
    assert row.gross == 0.60
    assert row.family_tilts == {FAMILY_CARRY: 0.50, FAMILY_REVERSAL: 1.25}


def test_chop_row_is_gross_85_momentum_minus_30():
    row = rules_rotation_table().row_for(REGIME_CHOP_LOW_TREND)
    assert row.gross == 0.85
    assert row.family_tilts == {FAMILY_MOMENTUM: 0.70}


def test_hysteresis_defaults_match_rules_section_5():
    """RULES §5: 'persist ≥ 5 trading days'; 'structural rotations ≤ 1 per 2 weeks'."""
    assert DEFAULT_PERSISTENCE_DAYS == 5
    assert DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS == 14


def test_an_unknown_regime_gets_the_neutral_row():
    row = rules_rotation_table().row_for("some_future_observatory_label")
    assert row.gross == 1.0
    assert row.family_tilts == {}
    none_row = rules_rotation_table().row_for(None)
    assert none_row.gross == 1.0


# --------------------------------------------------------------------------
# THE SIMULATED FLIP TEST (acceptance): damping
# --------------------------------------------------------------------------


def test_a_signal_oscillating_every_tick_never_rotates():
    """The literal boundary oscillation: stress / risk-on alternating daily."""
    labels = [
        REGIME_STRESS_DELEVERAGING if i % 2 else REGIME_RISK_ON_LOW_VOL for i in range(60)
    ]
    path = simulate_rotation(labels_to_history(labels), initial_regime=REGIME_RISK_ON_LOW_VOL)
    assert path.rotations() == ()
    assert path.final_regime == REGIME_RISK_ON_LOW_VOL


def test_runs_just_below_the_persistence_floor_never_rotate():
    """Four-day regime runs — one short of the ≥5-day requirement — forever."""
    labels = []
    for block in range(15):
        labels.extend([REGIME_STRESS_DELEVERAGING if block % 2 else REGIME_RISK_ON_LOW_VOL] * 4)
    path = simulate_rotation(labels_to_history(labels), initial_regime=REGIME_RISK_ON_LOW_VOL)
    assert path.rotations() == ()


def test_oscillation_does_not_flip_allocations_each_tick():
    """The acceptance claim at the allocation level: same book every tick.

    The regime label flips daily for eight weeks; the allocation produced on
    every single day must be identical to the day before — same weights, same
    cash — because the hysteresis gate never lets the flicker through.
    """
    records = three_family_pods()
    policy = rules_policy()
    labels = [
        REGIME_STRESS_DELEVERAGING if i % 2 else REGIME_RISK_ON_LOW_VOL for i in range(56)
    ]
    history = labels_to_history(labels, start=EPOCH + _dt.timedelta(days=200))

    previous = None
    for day in range(20, len(history)):
        result = allocate(
            records,
            policy=policy,
            regime_history=history[: day + 1],
            current_regime=REGIME_RISK_ON_LOW_VOL,
            last_rotation_on=None,
            as_of=history[day].as_of,
        )
        assert result.regime_decision.rotated is False
        if previous is not None:
            for pod in result.pod_ids:
                assert result.weights[pod] == pytest.approx(previous.weights[pod], abs=1e-12)
            assert result.cash_weight == pytest.approx(previous.cash_weight, abs=1e-12)
        previous = result
    # And the oscillation never took gross off 100%: the book stayed fully
    # allocated the whole time (ladder inactive on these tracks).
    assert previous.total_allocated == pytest.approx(1.0, abs=1e-9)


# --------------------------------------------------------------------------
# THE SIMULATED FLIP TEST (acceptance): a sustained change DOES rotate
# --------------------------------------------------------------------------


def test_a_sustained_regime_change_rotates_exactly_once():
    labels = [REGIME_RISK_ON_LOW_VOL] * 20 + [REGIME_STRESS_DELEVERAGING] * 20
    path = simulate_rotation(labels_to_history(labels), initial_regime=REGIME_RISK_ON_LOW_VOL)

    rotations = path.rotations()
    assert len(rotations) == 1
    # Qualifies on the 5th consecutive stress day (calendar-inclusive run).
    assert rotations[0].as_of == EPOCH + _dt.timedelta(days=20 + DEFAULT_PERSISTENCE_DAYS - 1)
    assert path.final_regime == REGIME_STRESS_DELEVERAGING


def test_the_sustained_rotation_actually_moves_the_book_per_the_rules_row():
    """After the stress rotation: gross 60%, carry halved, reversal up 25%."""
    records = three_family_pods()
    policy = rules_policy()
    start = EPOCH + _dt.timedelta(days=200)
    history = labels_to_history(
        [REGIME_RISK_ON_LOW_VOL] * 10 + [REGIME_STRESS_DELEVERAGING] * 6, start=start
    )

    before = allocate(
        records,
        policy=policy,
        regime_history=history[:10],
        current_regime=REGIME_RISK_ON_LOW_VOL,
        as_of=history[9].as_of,
    )
    after = allocate(
        records,
        policy=policy,
        regime_history=history,
        current_regime=REGIME_RISK_ON_LOW_VOL,
        as_of=history[-1].as_of,
    )

    assert before.regime_decision.rotated is False
    assert before.total_allocated == pytest.approx(1.0, abs=1e-9)
    assert after.regime_decision.rotated is True
    assert after.regime_decision.effective_regime == REGIME_STRESS_DELEVERAGING

    # Gross 60%: the book shrinks absolutely and the release goes to cash.
    assert after.total_allocated == pytest.approx(0.60, abs=1e-9)
    assert after.cash_weight == pytest.approx(0.40, abs=1e-9)

    # Family tilts are relative: carry/momo falls by exactly 0.50, rev/momo
    # rises by exactly 1.25 (momentum is untitled in stress, so it is the
    # clean denominator; renormalisation and gross cancel in the ratios).
    ratio = lambda r, a, b: r.weights[a] / r.weights[b]  # noqa: E731
    assert ratio(after, "pod-carry", "pod-momo") == pytest.approx(
        0.50 * ratio(before, "pod-carry", "pod-momo"), rel=1e-9
    )
    assert ratio(after, "pod-rev", "pod-momo") == pytest.approx(
        1.25 * ratio(before, "pod-rev", "pod-momo"), rel=1e-9
    )


def test_the_rotation_cap_holds_a_qualified_second_rotation():
    """Stress qualifies and rotates; chop then qualifies 5 days later but must
    wait out the 14-day cap before it can move the book."""
    labels = (
        [REGIME_RISK_ON_LOW_VOL] * 10
        + [REGIME_STRESS_DELEVERAGING] * 5
        + [REGIME_CHOP_LOW_TREND] * 20
    )
    path = simulate_rotation(labels_to_history(labels), initial_regime=REGIME_RISK_ON_LOW_VOL)

    rotations = path.rotations()
    assert len(rotations) == 2
    assert rotations[0].decision.effective_regime == REGIME_STRESS_DELEVERAGING
    assert rotations[1].decision.effective_regime == REGIME_CHOP_LOW_TREND
    gap = (rotations[1].as_of - rotations[0].as_of).days
    assert gap >= DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS


def test_a_long_alternating_history_rotates_at_most_once_per_fortnight():
    """RULES §5's cap, end to end through the walker over ~a year of flapping."""
    labels = []
    for block in range(36):
        labels.extend(
            [REGIME_STRESS_DELEVERAGING if block % 2 else REGIME_RISK_ON_LOW_VOL] * 10
        )
    path = simulate_rotation(labels_to_history(labels))
    rotations = path.rotations()
    assert len(rotations) >= 2  # the walker does rotate on sustained runs
    for first, second in zip(rotations, rotations[1:]):
        assert (second.as_of - first.as_of).days >= DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS


def test_hysteresis_holds_positioning_through_a_post_rotation_flicker():
    """Once positioned for stress, a sub-persistence flicker back to risk-on
    must not un-rotate the book."""
    labels = (
        [REGIME_STRESS_DELEVERAGING] * 6
        + [REGIME_RISK_ON_LOW_VOL] * 3
        + [REGIME_STRESS_DELEVERAGING] * 3
    )
    path = simulate_rotation(labels_to_history(labels))
    assert len(path.rotations()) == 1
    assert path.final_regime == REGIME_STRESS_DELEVERAGING


def test_simulate_rotation_is_pure():
    labels = [REGIME_RISK_ON_LOW_VOL] * 10 + [REGIME_STRESS_DELEVERAGING] * 10
    first = simulate_rotation(labels_to_history(labels))
    second = simulate_rotation(labels_to_history(labels))
    assert [s.regime_after for s in first.steps] == [s.regime_after for s in second.steps]
    assert first.final_last_rotation_on == second.final_last_rotation_on


def test_the_walker_records_the_rotation_date_as_carried_state():
    labels = [REGIME_STRESS_DELEVERAGING] * 8
    path = simulate_rotation(labels_to_history(labels))
    rotation = path.rotations()[0]
    assert path.final_last_rotation_on == rotation.as_of
    assert rotation.regime_before is None
    assert rotation.regime_after == REGIME_STRESS_DELEVERAGING


# --------------------------------------------------------------------------
# Guards: pre-registration, families, policy wiring
# --------------------------------------------------------------------------


def test_a_non_neutral_table_requires_a_preregistration_reference():
    with pytest.raises(PreRegistrationError, match="preregistration_ref"):
        RotationTable(
            preregistration_ref="",
            rows={REGIME_STRESS_DELEVERAGING: RotationRow(gross=0.6)},
        )


def test_a_neutral_table_needs_no_reference():
    table = RotationTable.neutral()
    assert table.is_neutral
    assert table.gross_for(REGIME_STRESS_DELEVERAGING) == 1.0


@pytest.mark.parametrize("bad_gross", [0.0, -0.5, 1.2, float("nan"), float("inf")])
def test_gross_outside_zero_one_is_refused(bad_gross):
    with pytest.raises(PolicyError, match="gross"):
        RotationRow(gross=bad_gross)


@pytest.mark.parametrize("bad_tilt", [0.0, -0.25, float("nan")])
def test_non_positive_family_tilts_are_refused(bad_tilt):
    with pytest.raises(PolicyError, match="strictly positive"):
        RotationRow(gross=1.0, family_tilts={FAMILY_CARRY: bad_tilt})


def test_a_pod_without_a_declared_family_is_an_error_not_a_default():
    """A carry pod missing from the family map would dodge the −50% aimed at it."""
    table = rules_rotation_table()
    with pytest.raises(PolicyError, match="no declared strategy family"):
        table.pod_multipliers(
            REGIME_STRESS_DELEVERAGING,
            {"pod-carry": FAMILY_CARRY},
            ["pod-carry", "pod-momo"],
        )


def test_a_family_the_row_does_not_tilt_gets_exactly_one():
    table = rules_rotation_table()
    multipliers = table.pod_multipliers(
        REGIME_STRESS_DELEVERAGING, FAMILIES, ["pod-carry", "pod-momo", "pod-rev"]
    )
    assert multipliers == {"pod-carry": 0.50, "pod-momo": 1.0, "pod-rev": 1.25}


def test_policy_refuses_a_rotation_table_without_pod_families():
    with pytest.raises(PolicyError, match="pod_families"):
        AllocationPolicy(rotation_table=rules_rotation_table())


def test_policy_refuses_pod_families_without_a_rotation_table():
    with pytest.raises(PolicyError, match="rotation_table"):
        AllocationPolicy(pod_families=FAMILIES)


def test_policy_refuses_two_tilt_mechanisms_at_once():
    pod_keyed = RegimeTiltTable(
        preregistration_ref="RULES.md §5", tilts={"stress": {"pod-a": 0.5}}
    )
    with pytest.raises(PolicyError, match="exactly once"):
        AllocationPolicy(
            rotation_table=rules_rotation_table(),
            pod_families=FAMILIES,
            tilt_table=pod_keyed,
        )


def test_rotation_table_is_immutable():
    table = rules_rotation_table()
    with pytest.raises(AttributeError):
        table.preregistration_ref = "something else"
    row = table.row_for(REGIME_STRESS_DELEVERAGING)
    with pytest.raises(AttributeError):
        row.gross = 1.0


def test_weights_plus_cash_still_sum_to_one_under_gross():
    records = three_family_pods()
    history = labels_to_history(
        [REGIME_STRESS_DELEVERAGING] * 6, start=EPOCH + _dt.timedelta(days=200)
    )
    result = allocate(
        records, policy=rules_policy(), regime_history=history, as_of=history[-1].as_of
    )
    assert result.total_allocated + result.cash_weight == pytest.approx(1.0, abs=1e-9)
    assert [s.name for s in result.stages] == [
        "baseline",
        "live_performance",
        "regime_tilt",
        "regime_gross",
        "drawdown_ladder",
    ]
