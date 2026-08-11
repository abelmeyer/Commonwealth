"""observatory.regime_records: what a persisted regime reading may and may not say.

Each test here is written so that it FAILS if the corresponding claim in the
module docstring is false — in particular:

* a reading cannot claim to have been known before the period it describes
  (``known_ts < as_of``), which is the whole point of storing two timestamps;
* a NaN feature survives storage as NaN, never as a zero — a missing
  measurement must never round-trip into a measured one;
* a label the project has not pre-registered cannot enter the series;
* a verdict cannot be stored with its evidence stripped;
* a record edited on disk (``regime_id`` no longer agreeing with ``label``)
  raises instead of being believed.
"""
from __future__ import annotations

import math
from dataclasses import FrozenInstanceError

import pandas as pd
import pytest

from observatory import metrics as M
from observatory.engine import RegimeEngine, RegimeReading
from observatory.errors import RegimeRecordError
from observatory.regime_records import (
    REGIME_RECORD_SCHEMA_VERSION,
    RegimeRecord,
    sort_records,
)
from observatory.timeseries import TwoTimestampViolation

from tests.observatory.helpers import EVAL_TS, hourly_flat, pit_frame

AS_OF = pd.Timestamp("2026-07-01T00:00:00", tz="UTC")
KNOWN = pd.Timestamp("2026-07-01T00:05:00", tz="UTC")

FEATURES = {
    M.REALIZED_VOL: 0.01,
    M.FUNDING_STRESS: float("nan"),
    M.GROWTH_PROXY: -0.02,
}
THRESHOLDS = {
    M.REALIZED_VOL: 0.05,
    M.FUNDING_STRESS: -0.0005,
    M.GROWTH_PROXY: -0.05,
}


def make_record(**overrides) -> RegimeRecord:
    kwargs = dict(
        as_of=AS_OF,
        known_ts=KNOWN,
        label=M.REGIME_CALM,
        confidence=0.25,
        features=FEATURES,
        thresholds=THRESHOLDS,
        explanation="calm: no condition tripped (confidence=0.250)",
    )
    kwargs.update(overrides)
    return RegimeRecord(**kwargs)


# --------------------------------------------------------------------------
# the two timestamps
# --------------------------------------------------------------------------


def test_a_reading_cannot_claim_to_have_been_known_before_the_period_it_describes():
    """The look-ahead machine this module exists to refuse.

    A record stamped ``known_ts`` earlier than ``as_of`` says the system knew
    a period's regime before the period happened.
    """
    with pytest.raises(TwoTimestampViolation, match="precedes as_of"):
        make_record(known_ts=AS_OF - pd.Timedelta(seconds=1))


def test_a_reading_taken_live_may_have_known_ts_equal_to_as_of():
    record = make_record(known_ts=AS_OF)
    assert record.knowledge_lag == pd.Timedelta(0)


def test_knowledge_lag_reports_how_long_after_the_period_the_belief_was_formed():
    """A backfilled reading is legitimate; being unable to tell is not."""
    record = make_record(known_ts=AS_OF + pd.Timedelta(days=90))
    assert record.knowledge_lag == pd.Timedelta(days=90)


@pytest.mark.parametrize("field", ["as_of", "known_ts"])
def test_a_naive_timestamp_is_refused(field):
    with pytest.raises(RegimeRecordError, match="tz-aware"):
        make_record(**{field: pd.Timestamp("2026-07-01T00:00:00")})


# --------------------------------------------------------------------------
# the evidence
# --------------------------------------------------------------------------


def test_a_verdict_cannot_be_stored_without_the_evidence_that_produced_it():
    with pytest.raises(RegimeRecordError, match="features that produced it"):
        make_record(features={})


def test_a_record_carries_every_feature_the_engine_computed_not_just_the_winner():
    """End to end against the real engine: all seven features reach the record."""
    price = pit_frame(hourly_flat(48, 0, 100.0))
    funding = pit_frame(hourly_flat(48, 0, 0.0001))
    volume = pit_frame(hourly_flat(48, 0, 1_000.0))
    reading = RegimeEngine().label(
        price=price, funding=funding, volume=volume, eval_ts=EVAL_TS
    )

    record = RegimeRecord.from_reading(reading, known_ts=EVAL_TS)

    assert set(record.features) == set(reading.features)
    assert len(record.features) >= 7
    # And at least one of them is a genuine "not computable" NaN, kept as NaN.
    assert any(math.isnan(v) for v in record.features.values())


def test_the_evidence_cannot_be_mutated_through_a_written_record():
    record = make_record()
    with pytest.raises(TypeError):
        record.features[M.REALIZED_VOL] = 999.0
    with pytest.raises(TypeError):
        record.thresholds[M.REALIZED_VOL] = 999.0


def test_a_frozen_record_refuses_field_assignment():
    record = make_record()
    with pytest.raises(FrozenInstanceError):
        record.label = M.REGIME_VOL_SPIKE


# --------------------------------------------------------------------------
# the label
# --------------------------------------------------------------------------


def test_an_invented_regime_label_cannot_enter_the_series():
    """RULES §5 / observatory.metrics name the regimes; this module does not."""
    with pytest.raises(RegimeRecordError, match="unknown regime label"):
        make_record(label="risk_off")


@pytest.mark.parametrize("label", M.REGIME_LABELS)
def test_every_pre_registered_label_is_accepted(label):
    record = make_record(label=label)
    assert record.regime_id == M.label_to_id(label)


@pytest.mark.parametrize("confidence", [-0.001, 1.001, float("nan"), float("inf")])
def test_confidence_outside_zero_to_one_is_refused(confidence):
    with pytest.raises(RegimeRecordError, match="confidence"):
        make_record(confidence=confidence)


# --------------------------------------------------------------------------
# storage round trip
# --------------------------------------------------------------------------


def test_a_record_round_trips_through_its_journal_payload_byte_identically():
    record = make_record()
    payload = record.as_record()

    rebuilt = RegimeRecord.from_record(payload)

    assert rebuilt.as_record() == payload
    assert rebuilt.as_of == record.as_of
    assert rebuilt.known_ts == record.known_ts
    assert rebuilt.label == record.label
    assert rebuilt.thresholds == record.thresholds


def test_a_nan_feature_is_stored_as_null_and_read_back_as_nan_never_as_zero():
    """The module's central storage claim: a missing measurement stays missing.

    ``village.ledger`` refuses bare NaN (it is not JSON), so the only two
    plausible encodings are ``null`` and ``0.0``. This test fails loudly if
    anyone ever picks the second.
    """
    record = make_record()
    payload = record.as_record()

    stored = dict(payload["features"])
    assert stored[M.FUNDING_STRESS] is None
    assert stored[M.FUNDING_STRESS] != 0.0

    rebuilt = RegimeRecord.from_record(payload)
    assert math.isnan(rebuilt.features[M.FUNDING_STRESS])


def test_an_infinite_feature_is_refused_rather_than_silently_clipped():
    with pytest.raises(RegimeRecordError, match="infinite"):
        make_record(features={M.REALIZED_VOL: float("inf")})


def test_a_stored_regime_id_that_disagrees_with_its_label_is_detected():
    """The tamper check that does not need the hash chain."""
    payload = make_record(label=M.REGIME_VOL_SPIKE).as_record()
    payload["regime_id"] = M.label_to_id(M.REGIME_CALM)

    with pytest.raises(RegimeRecordError, match="altered after it was written"):
        RegimeRecord.from_record(payload)


def test_a_payload_of_an_unknown_schema_version_is_refused_not_guessed_at():
    payload = make_record().as_record()
    payload["schema_version"] = REGIME_RECORD_SCHEMA_VERSION + 1

    with pytest.raises(RegimeRecordError, match="schema_version"):
        RegimeRecord.from_record(payload)


def test_a_payload_of_another_kind_is_refused():
    payload = make_record().as_record()
    payload["kind"] = "bench_shadow_day"

    with pytest.raises(RegimeRecordError, match="expected a"):
        RegimeRecord.from_record(payload)


# --------------------------------------------------------------------------
# from_reading / reading
# --------------------------------------------------------------------------


def test_from_reading_requires_an_explicit_known_ts_and_never_a_clock():
    reading = RegimeReading(
        as_of=AS_OF,
        label=M.REGIME_CALM,
        confidence=0.1,
        features=FEATURES,
        thresholds=THRESHOLDS,
        explanation="calm",
    )
    with pytest.raises(TypeError):
        RegimeRecord.from_reading(reading)  # type: ignore[call-arg]


def test_reading_downgrades_to_the_engine_type_for_a_caller_that_needs_it():
    record = make_record()
    reading = record.reading()

    assert isinstance(reading, RegimeReading)
    assert reading.as_of == record.as_of
    assert reading.label == record.label
    assert not hasattr(reading, "known_ts")


def test_sort_records_is_oldest_first_and_keeps_two_beliefs_about_one_period():
    early_belief = make_record(known_ts=AS_OF + pd.Timedelta(hours=1))
    later_belief = make_record(known_ts=AS_OF + pd.Timedelta(days=30),
                               label=M.REGIME_VOL_SPIKE, confidence=0.7)
    other_period = make_record(as_of=AS_OF + pd.Timedelta(days=1),
                               known_ts=AS_OF + pd.Timedelta(days=1))

    ordered = sort_records((later_belief, other_period, early_belief))

    assert ordered == (early_belief, later_belief, other_period)
