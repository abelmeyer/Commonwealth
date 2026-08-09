"""Regime tilts and hysteresis (SPEC §11, deliverable 5 — interface-only).

The Observatory has not landed, so there are no real regime labels and no real
tilt numbers to test. What CAN be tested completely, today, is the mechanism:
the hysteresis gate is a pure function of a label history, so synthetic
sequences pin every branch of it exactly.

The three rules from SPEC §11:
  * a new regime must persist >= N days (default 5) before tilts apply;
  * structural rotations are capped at <= 1 per 2 weeks;
  * the tilt table must be pre-registered in RULES.md before it moves capital.

Plus the property that makes hysteresis worth having at all: a flickering label
must produce no rotations.
"""
from __future__ import annotations

import datetime as dt

import pytest

from allocator import (
    DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS,
    DEFAULT_PERSISTENCE_DAYS,
    HysteresisPolicy,
    PolicyError,
    PreRegistrationError,
    RegimeObservation,
    RegimeTiltTable,
    resolve_regime,
    tilt_multipliers,
)

EPOCH = dt.date(2026, 1, 1)


def history(labels, start=EPOCH, confidence=1.0):
    return [
        RegimeObservation(start + dt.timedelta(days=i), label, confidence)
        for i, label in enumerate(labels)
    ]


def test_spec_defaults():
    assert DEFAULT_PERSISTENCE_DAYS == 5
    assert DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS == 14
    policy = HysteresisPolicy()
    assert policy.persistence_days == 5
    assert policy.min_days_between_rotations == 14


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


@pytest.mark.parametrize("days", [1, 2, 3, 4])
def test_a_new_regime_below_persistence_does_not_rotate(days):
    obs = history(["calm"] * 10 + ["stress"] * days)
    decision = resolve_regime(obs, current_regime="calm")

    assert decision.rotated is False
    assert decision.effective_regime == "calm"
    assert decision.candidate_regime == "stress"
    assert decision.persisted_days == days
    assert f"{days}/5" in decision.reason


def test_persistence_boundary_is_inclusive_at_exactly_five_days():
    """Exactly N days is enough — ">= N days" in SPEC §11."""
    obs = history(["calm"] * 10 + ["stress"] * 5)
    decision = resolve_regime(obs, current_regime="calm")

    assert decision.persisted_days == 5
    assert decision.rotated is True
    assert decision.effective_regime == "stress"


def test_persistence_is_measured_in_calendar_days_not_observation_count():
    """A missed Observatory reading must not silently shorten a regime that in
    fact persisted. Five calendar days with one gap still counts as five."""
    obs = [
        RegimeObservation(EPOCH, "calm", 1.0),
        RegimeObservation(EPOCH + dt.timedelta(days=1), "stress", 1.0),
        # no reading on day 2
        RegimeObservation(EPOCH + dt.timedelta(days=3), "stress", 1.0),
        RegimeObservation(EPOCH + dt.timedelta(days=5), "stress", 1.0),
    ]
    decision = resolve_regime(obs, current_regime="calm")

    assert decision.persisted_days == 5
    assert decision.rotated is True


def test_a_flicker_never_rotates():
    """The reason hysteresis exists: an alternating label would otherwise
    rebalance the whole book daily, paying structural turnover for noise."""
    obs = history(["calm", "stress"] * 30)
    decision = resolve_regime(obs, current_regime="calm")

    assert decision.rotated is False
    assert decision.persisted_days == 1


def test_an_unchanged_regime_needs_no_rotation():
    obs = history(["calm"] * 40)
    decision = resolve_regime(obs, current_regime="calm")

    assert decision.rotated is False
    assert decision.effective_regime == "calm"
    assert "unchanged" in decision.reason


def test_first_ever_rotation_from_no_positioning():
    obs = history(["calm"] * 6)
    decision = resolve_regime(obs, current_regime=None)

    assert decision.rotated is True
    assert decision.effective_regime == "calm"


# --------------------------------------------------------------------------
# The rotation cap
# --------------------------------------------------------------------------


@pytest.mark.parametrize("days_since", [0, 1, 7, 13])
def test_rotation_cap_blocks_a_qualified_regime(days_since):
    obs = history(["calm"] * 10 + ["stress"] * 10)
    last_rotation = obs[-1].as_of - dt.timedelta(days=days_since)

    decision = resolve_regime(obs, current_regime="calm", last_rotation_on=last_rotation)

    assert decision.rotated is False
    assert decision.effective_regime == "calm"
    assert "rotation cap" in decision.reason
    assert f"{days_since}/14" in decision.reason


def test_rotation_cap_boundary_is_inclusive_at_fourteen_days():
    obs = history(["calm"] * 10 + ["stress"] * 10)
    last_rotation = obs[-1].as_of - dt.timedelta(days=14)

    decision = resolve_regime(obs, current_regime="calm", last_rotation_on=last_rotation)

    assert decision.rotated is True
    assert decision.effective_regime == "stress"


def test_at_most_one_rotation_per_fortnight_over_a_long_history():
    """Walk a year of daily readings that alternate every 20 days and confirm
    the cap holds end to end — the property SPEC §11 actually states."""
    labels = []
    for block in range(18):
        labels.extend([("calm" if block % 2 == 0 else "stress")] * 20)
    obs = history(labels)

    current = None
    last_rotation = None
    rotations = []
    for i in range(len(obs)):
        decision = resolve_regime(
            obs[: i + 1], current_regime=current, last_rotation_on=last_rotation
        )
        if decision.rotated:
            rotations.append(obs[i].as_of)
            current = decision.effective_regime
            last_rotation = obs[i].as_of

    for earlier, later in zip(rotations, rotations[1:]):
        assert (later - earlier).days >= 14, f"rotations {earlier} -> {later} broke the cap"


# --------------------------------------------------------------------------
# Confidence
# --------------------------------------------------------------------------


def test_a_low_confidence_reading_holds_positioning():
    obs = history(["calm"] * 10 + ["stress"] * 10, confidence=0.3)
    policy = HysteresisPolicy(min_confidence=0.5)

    decision = resolve_regime(obs, policy=policy, current_regime="calm")

    assert decision.rotated is False
    assert "below the" in decision.reason


def test_a_low_confidence_reading_breaks_the_persistence_run():
    """Two confident days either side of an unconfident one is not a five-day
    regime — a low-confidence reading is not evidence the regime held."""
    obs = [
        RegimeObservation(EPOCH + dt.timedelta(days=i), "stress", 1.0 if i != 8 else 0.1)
        for i in range(10)
    ]
    policy = HysteresisPolicy(min_confidence=0.5)

    decision = resolve_regime(obs, policy=policy, current_regime="calm")

    assert decision.persisted_days == 1
    assert decision.rotated is False


# --------------------------------------------------------------------------
# Pre-registration
# --------------------------------------------------------------------------


def test_a_tilt_table_with_multipliers_requires_a_preregistration_reference():
    """SPEC §11: the tilt table is written in RULES.md before going live. A tilt
    invented after a drawdown is not a regime model."""
    with pytest.raises(PreRegistrationError, match="RULES.md"):
        RegimeTiltTable(preregistration_ref="", tilts={"stress": {"pod-a": 0.5}})

    with pytest.raises(PreRegistrationError):
        RegimeTiltTable(preregistration_ref="   ", tilts={"stress": {"pod-a": 0.5}})


def test_a_referenced_tilt_table_is_accepted():
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5, "pod-b": 1.2}},
    )
    assert table.is_neutral is False
    assert table.regimes == ("stress",)


def test_the_shipped_default_is_neutral_and_inert():
    """Interface-only until the Observatory lands: the hook is wired and
    nothing tilts."""
    table = RegimeTiltTable.neutral()
    assert table.is_neutral is True
    assert table.multipliers_for("anything", ["a", "b"]) == {"a": 1.0, "b": 1.0}
    assert table.multipliers_for(None, ["a", "b"]) == {"a": 1.0, "b": 1.0}


def test_an_unknown_regime_yields_neutral_multipliers_rather_than_an_error():
    """The Observatory may emit a label the table has never seen. The safe
    response to 'no pre-registered view' is to do nothing, not to refuse to
    allocate."""
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}},
    )
    assert table.multipliers_for("never-seen", ["pod-a", "pod-b"]) == {"pod-a": 1.0, "pod-b": 1.0}


def test_a_pod_absent_from_the_table_is_untilted():
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}},
    )
    assert table.multipliers_for("stress", ["pod-a", "pod-b"]) == {"pod-a": 0.5, "pod-b": 1.0}


@pytest.mark.parametrize("bad", [0.0, -0.5])
def test_a_zero_or_negative_tilt_is_refused(bad):
    """Zeroing a pod is a benching decision; it belongs to the ladder, where the
    released capital goes to cash instead of being renormalised away."""
    with pytest.raises(PolicyError, match="strictly positive"):
        RegimeTiltTable(preregistration_ref="ref", tilts={"stress": {"pod-a": bad}})


# --------------------------------------------------------------------------
# Tilts follow the EFFECTIVE regime
# --------------------------------------------------------------------------


def test_tilts_follow_the_effective_regime_not_the_latest_label():
    """The whole point of the gate: a candidate regime that has not earned a
    rotation must not tilt the book."""
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}, "calm": {"pod-a": 1.1}},
    )
    obs = history(["calm"] * 10 + ["stress"] * 2)

    decision = resolve_regime(obs, current_regime="calm")
    assert decision.candidate_regime == "stress"
    assert decision.effective_regime == "calm"

    assert tilt_multipliers(table, decision, ["pod-a"]) == {"pod-a": 1.1}


def test_tilts_apply_once_the_rotation_is_earned():
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}, "calm": {"pod-a": 1.1}},
    )
    obs = history(["calm"] * 10 + ["stress"] * 6)

    decision = resolve_regime(obs, current_regime="calm")
    assert decision.rotated is True
    assert tilt_multipliers(table, decision, ["pod-a"]) == {"pod-a": 0.5}


# --------------------------------------------------------------------------
# Refusals and edges
# --------------------------------------------------------------------------


def test_empty_history_holds_current_positioning():
    decision = resolve_regime([], current_regime="calm")
    assert decision.rotated is False
    assert decision.effective_regime == "calm"
    assert "no Observatory readings" in decision.reason


def test_out_of_order_history_is_refused():
    obs = history(["calm", "calm", "calm"])
    with pytest.raises(PolicyError, match="strictly increasing"):
        resolve_regime([obs[0], obs[2], obs[1]])


def test_duplicate_dates_are_refused():
    obs = [RegimeObservation(EPOCH, "calm"), RegimeObservation(EPOCH, "stress")]
    with pytest.raises(PolicyError, match="strictly increasing"):
        resolve_regime(obs)


@pytest.mark.parametrize("bad", [-0.1, 1.1, float("nan")])
def test_invalid_confidence_is_refused(bad):
    with pytest.raises(PolicyError, match="confidence"):
        RegimeObservation(EPOCH, "calm", bad)


def test_empty_label_is_refused():
    with pytest.raises(PolicyError, match="non-empty"):
        RegimeObservation(EPOCH, "   ")


def test_datetime_in_place_of_date_is_refused():
    with pytest.raises(PolicyError, match="datetime.date"):
        RegimeObservation(dt.datetime(2026, 1, 1, 9, 30), "calm")


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"persistence_days": 0}, "at least 1"),
        ({"min_days_between_rotations": -1}, "non-negative"),
        ({"min_confidence": 1.5}, "min_confidence"),
    ],
)
def test_invalid_hysteresis_policies_are_refused(kwargs, match):
    with pytest.raises(PolicyError, match=match):
        HysteresisPolicy(**kwargs)


def test_regime_objects_are_immutable():
    obs = RegimeObservation(EPOCH, "calm")
    with pytest.raises(AttributeError):
        obs.label = "stress"
    table = RegimeTiltTable.neutral()
    with pytest.raises(AttributeError):
        table.preregistration_ref = "forged"
