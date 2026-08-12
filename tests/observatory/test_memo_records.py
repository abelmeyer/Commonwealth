"""observatory.memo_records: tilt-proposal adaptation and predicate gauging.

Per docs/parallel-tracks.md Track BC: synthetic/record-shaped inputs only,
no live database or LLM anywhere in this suite.
"""
from __future__ import annotations

import datetime as dt
import math

import pytest

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate
from observatory.memo_records import (
    NEAR_TRIPPING_THRESHOLD,
    PredicateGauge,
    TiltProposal,
    predicate_gauges,
    tilt_proposal_from_allocation,
)


# --------------------------------------------------------------------------
# tilt_proposal_from_allocation
# --------------------------------------------------------------------------


def _deterministic_returns(n, mean, vol, phase=0.0):
    return [mean + vol * math.sin(2.0 * math.pi * (i + phase) / 4.0) for i in range(n)]


def _real_allocation_result():
    """A genuine ``allocator.AllocationResult`` from the real package.

    Built locally (not imported from tests/allocator/conftest.py, which is
    scoped to that track's own suite) to prove the adapter reads the real
    object's shape, not just a hand-rolled fake.
    """
    from allocator import AllocationPolicy, LiveReturnObservation, allocate, live_track_record

    epoch = dt.date(2026, 1, 1)

    def track(pod, mean, vol, phase):
        returns = _deterministic_returns(150, mean, vol, phase)
        obs = [
            LiveReturnObservation(epoch + dt.timedelta(days=i), r, f"recon-{pod}-{i}")
            for i, r in enumerate(returns)
        ]
        return live_track_record(pod, obs, periods_per_year=252)

    records = [
        track("pod-a", 0.0006, 0.004, 0.0),
        track("pod-b", 0.0004, 0.008, 1.0),
    ]
    return allocate(records, policy=AllocationPolicy())


def test_tilt_proposal_from_real_allocation_result_reads_regime_tilt_stage():
    result = _real_allocation_result()
    proposal = tilt_proposal_from_allocation("2026-06-01", result)

    tilt_stage = next(s for s in result.stages if s.name == "regime_tilt")
    assert proposal.tilt_weights == tilt_stage.weights
    assert proposal.effective_regime == result.regime_decision.effective_regime
    assert proposal.candidate_regime == result.regime_decision.candidate_regime
    assert proposal.rotated == result.regime_decision.rotated
    assert proposal.reason == result.regime_decision.reason
    assert proposal.preregistration_ref == result.policy.tilt_table.preregistration_ref
    assert proposal.as_of == "2026-06-01"


def test_tilt_proposal_from_allocation_never_reads_the_ladder_stage():
    """The adapter must read the tilt stage, not the final (ladder-adjusted) weights."""
    result = _real_allocation_result()
    proposal = tilt_proposal_from_allocation("2026-06-01", result)
    final_stage = result.stages[-1]
    assert final_stage.name == "drawdown_ladder"
    if final_stage.weights != dict(result.stages[2].weights):
        assert proposal.tilt_weights != final_stage.weights


def test_tilt_proposal_from_allocation_is_duck_typed():
    """No import-time or call-time dependency on the real allocator package."""

    class _FakeStage:
        def __init__(self, name, weights):
            self.name = name
            self.weights = weights

    class _FakeDecision:
        effective_regime = "vol_spike"
        candidate_regime = "vol_spike"
        rotated = True
        reason = "rotating to 'vol_spike'"

    class _FakeTiltTable:
        preregistration_ref = "RULES.md Amendment 9"

    class _FakePolicy:
        tilt_table = _FakeTiltTable()

    class _FakeResult:
        stages = (
            _FakeStage("baseline", {"pod-a": 0.6, "pod-b": 0.4}),
            _FakeStage("regime_tilt", {"pod-a": 0.7, "pod-b": 0.3}),
        )
        regime_decision = _FakeDecision()
        policy = _FakePolicy()

    proposal = tilt_proposal_from_allocation(dt.date(2026, 6, 1), _FakeResult())
    assert proposal.as_of == "2026-06-01"
    assert proposal.tilt_weights == {"pod-a": 0.7, "pod-b": 0.3}
    assert proposal.rotated is True
    assert proposal.preregistration_ref == "RULES.md Amendment 9"


def test_tilt_proposal_from_allocation_missing_tilt_stage_yields_empty_weights():
    class _FakeDecision:
        effective_regime = None
        candidate_regime = None
        rotated = False
        reason = "no readings"

    class _FakePolicy:
        class tilt_table:
            preregistration_ref = "none: neutral table, no tilts applied"

    class _FakeResult:
        stages = ()
        regime_decision = _FakeDecision()
        policy = _FakePolicy()

    proposal = tilt_proposal_from_allocation("2026-06-01", _FakeResult())
    assert proposal.tilt_weights == {}


def test_tilt_proposal_is_frozen():
    proposal = TiltProposal(
        as_of="2026-06-01", effective_regime=None, candidate_regime=None, rotated=False,
        reason="r", preregistration_ref="none", tilt_weights={},
    )
    with pytest.raises(Exception):
        proposal.rotated = True


# --------------------------------------------------------------------------
# predicate_gauges
# --------------------------------------------------------------------------


def _cryo_record(predicates):
    return CryoRecord(
        tribute_id="T-0002",
        frozen="2026-07-10",
        reasons=("costs_exceed_edge",),
        predicates=predicates,
    )


def test_predicate_gauges_marks_a_currently_satisfied_predicate_tripped_at_full_proximity():
    record = _cryo_record((RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0),))
    gauges = predicate_gauges(record, {"maker_fee_tier": -0.0001})
    assert len(gauges) == 1
    g = gauges[0]
    assert g.tripped is True
    assert g.proximity == 1.0
    assert g.current == -0.0001
    assert g.tribute_id == "T-0002"


def test_predicate_gauges_missing_reading_is_no_data_not_a_fabricated_zero():
    record = _cryo_record((RevivalPredicate(metric="spread_bps", op="<=", value=5.0),))
    gauges = predicate_gauges(record, {})  # no reading for spread_bps at all
    g = gauges[0]
    assert g.current is None
    assert g.proximity is None
    assert g.tripped is False


def test_predicate_gauges_nan_reading_is_no_data_not_silently_not_tripped():
    """A NaN reading must never be fed to a bare comparison operator, which
    would read NaN <= threshold as False ("not tripped") -- exactly the
    silent-NaN-as-a-verdict failure mode observatory.engine avoids for its
    own features (see module docstring)."""
    record = _cryo_record((RevivalPredicate(metric="spread_bps", op="<=", value=5.0),))
    gauges = predicate_gauges(record, {"spread_bps": float("nan")})
    g = gauges[0]
    assert g.current is None
    assert g.proximity is None


@pytest.mark.parametrize("junk", [float("inf"), float("-inf"), True, "4.0", None])
def test_predicate_gauges_any_unmeasurable_reading_is_no_data(junk):
    """The screen matches what ``lifecycle.predicates`` refuses, exactly.

    ``evaluate_predicate`` raises ``UnmeasurableReadingError`` for every value
    here, so anything this module let through would surface as an exception
    out of a memo render rather than as a "no data" row. ``True`` is the
    non-obvious one: it compares as 1.0 and would gauge confidently.
    """
    record = _cryo_record((RevivalPredicate(metric="spread_bps", op="<=", value=5.0),))
    g = predicate_gauges(record, {"spread_bps": junk})[0]
    assert g.current is None
    assert g.proximity is None
    assert g.tripped is False


def test_predicate_gauges_never_drops_a_predicate_for_lacking_data():
    record = _cryo_record(
        (
            RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0),
            RevivalPredicate(metric="spread_bps", op="<=", value=5.0),
        )
    )
    gauges = predicate_gauges(record, {"maker_fee_tier": 0.0002})  # spread_bps absent
    assert len(gauges) == 2
    metrics = {g.metric for g in gauges}
    assert metrics == {"maker_fee_tier", "spread_bps"}


def test_predicate_gauges_proximity_increases_as_current_approaches_threshold():
    record = _cryo_record((RevivalPredicate(metric="spread_bps", op="<=", value=5.0),))
    far = predicate_gauges(record, {"spread_bps": 50.0})[0]
    near = predicate_gauges(record, {"spread_bps": 5.5})[0]
    assert far.proximity < near.proximity
    assert near.proximity < 1.0  # not tripped yet, so never claims 100%
    assert near.proximity >= NEAR_TRIPPING_THRESHOLD


def test_predicate_gauges_zero_threshold_does_not_divide_by_zero():
    record = _cryo_record((RevivalPredicate(metric="funding_stress", op="<=", value=0.0),))
    gauges = predicate_gauges(record, {"funding_stress": 10.0})
    assert gauges[0].proximity is not None
    assert math.isfinite(gauges[0].proximity)


def test_predicate_gauge_is_frozen():
    gauge = PredicateGauge(
        tribute_id="T-0002", metric="m", op="<=", threshold=0.0,
        current=0.0, proximity=1.0, tripped=True,
    )
    with pytest.raises(Exception):
        gauge.tripped = False
