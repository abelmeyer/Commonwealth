"""The Warden's nightly predicate evaluation (SPEC §9): a pure function
over injected Cornucopia/Observatory readings — no I/O, no scheduling.
"""
from __future__ import annotations

import pytest

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import MissingReadingError, RevivalPredicate
from lifecycle.warden import evaluate_cryo_record, warden_run

FEE_PREDICATE = RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0)
SPREAD_PREDICATE = RevivalPredicate(metric="median_spread_bps_30d", op="<", value=4.0)


def make_record(tribute_id="T-0042", predicates=(FEE_PREDICATE, SPREAD_PREDICATE)):
    return CryoRecord(
        tribute_id=tribute_id,
        frozen="2026-11-02",
        reasons=("costs_exceed_edge",),
        predicates=predicates,
    )


def test_all_predicates_satisfied_trips():
    record = make_record()
    readings = {"maker_fee_tier": -0.01, "median_spread_bps_30d": 3.5}
    verdict = evaluate_cryo_record(record, readings)
    assert verdict.tribute_id == "T-0042"
    assert verdict.tripped is True
    assert verdict.satisfied == (FEE_PREDICATE, SPREAD_PREDICATE)
    assert verdict.unsatisfied == ()


def test_partial_satisfaction_does_not_trip():
    """Both predicates must clear together — the manifest example's point:
    a fee-sensitive strategy needs the fee tier AND the spread to improve."""
    record = make_record()
    readings = {"maker_fee_tier": -0.01, "median_spread_bps_30d": 9.0}  # fee ok, spread not
    verdict = evaluate_cryo_record(record, readings)
    assert verdict.tripped is False
    assert verdict.satisfied == (FEE_PREDICATE,)
    assert verdict.unsatisfied == (SPREAD_PREDICATE,)


def test_no_predicates_satisfied_does_not_trip():
    record = make_record()
    readings = {"maker_fee_tier": 0.02, "median_spread_bps_30d": 9.0}
    verdict = evaluate_cryo_record(record, readings)
    assert verdict.tripped is False
    assert verdict.satisfied == ()
    assert verdict.unsatisfied == (FEE_PREDICATE, SPREAD_PREDICATE)


def test_missing_reading_propagates_not_swallowed():
    record = make_record()
    with pytest.raises(MissingReadingError):
        evaluate_cryo_record(record, {"maker_fee_tier": -0.01})  # spread reading absent


def test_warden_run_evaluates_every_record_against_same_snapshot():
    tripped_record = make_record(tribute_id="T-0001", predicates=(FEE_PREDICATE,))
    frozen_record = make_record(tribute_id="T-0002", predicates=(SPREAD_PREDICATE,))
    readings = {"maker_fee_tier": -0.01, "median_spread_bps_30d": 9.0}

    verdicts = warden_run([tripped_record, frozen_record], readings)

    assert len(verdicts) == 2
    by_id = {v.tribute_id: v for v in verdicts}
    assert by_id["T-0001"].tripped is True
    assert by_id["T-0002"].tripped is False


def test_warden_run_empty_cryochamber_returns_empty():
    assert warden_run([], {}) == ()


def test_backdated_predicate_trip_reenters_via_revive():
    """Phase 6 acceptance criterion (PROGRESS.md): a backdated predicate
    trip auto-re-enters a tribute. This proves the Warden->revival hand-off
    the acceptance test exercises, using this package's own primitives."""
    from lifecycle.revival import revive

    class FakeRegistry:
        def __init__(self):
            self.registered = []

        def register_trial(self, **kwargs):
            self.registered.append(kwargs)
            return "run-1"

        def trial_count(self, family=None, district=None):
            return len(self.registered)

    record = make_record(predicates=(FEE_PREDICATE,))
    readings = {"maker_fee_tier": -0.01}  # backdated reading: the predicate now trips
    verdict = evaluate_cryo_record(record, readings)
    assert verdict.tripped is True

    registry = FakeRegistry()
    result = revive(
        record,
        family="carry",
        district="D1",
        git_sha="abc1234",
        data_start="2026-10-01",
        data_end="2026-12-01",
        registry=registry,
    )
    assert result.new_status == "in_arena"
    assert registry.registered[0]["kind"] == "revival"
