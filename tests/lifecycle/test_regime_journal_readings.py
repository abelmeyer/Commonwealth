"""``lifecycle.predicates.RegimeJournalReadings`` — where the Warden's
Observatory readings actually come from (D-155).

The journal (``observatory.regime_journal``) is the only Observatory store
that records *when* a reading became known, which is why it is the source: the
two-timestamp rule becomes a query parameter rather than a promise. These
tests use a real journal written into ``tmp_path`` — no network, no Supabase,
no credentials.
"""
from __future__ import annotations

import datetime as _dt

import pandas as pd
import pytest

import observatory.metrics as M
from lifecycle.predicates import (
    PredicateEvaluator,
    ReadingsUnavailableError,
    RegimeJournalReadings,
)
from observatory.engine import RegimeReading
from observatory.regime_journal import RegimeJournal

AS_OF = pd.Timestamp("2026-09-11T00:00:00", tz="UTC")
KNOWN_AT = pd.Timestamp("2026-09-12T03:40:00", tz="UTC")
RUN_AT = _dt.datetime(2026, 9, 12, 4, 0, tzinfo=_dt.timezone.utc)

FEATURES = {M.REALIZED_VOL: 0.02, M.GROWTH_PROXY: -0.01}
THRESHOLDS = {M.REALIZED_VOL: 0.05, M.GROWTH_PROXY: -0.05}


def make_reading(as_of=AS_OF, label=M.REGIME_CALM, confidence=0.8) -> RegimeReading:
    return RegimeReading(
        as_of=as_of,
        label=label,
        confidence=confidence,
        features=FEATURES,
        thresholds=THRESHOLDS,
        explanation=f"{label}: fixture",
    )


@pytest.fixture
def journal(tmp_path) -> RegimeJournal:
    return RegimeJournal(tmp_path / "observatory" / "regime_readings.jsonl")


def source(journal, **kwargs) -> RegimeJournalReadings:
    return RegimeJournalReadings(journal, **kwargs)


# -- the happy path -----------------------------------------------------------


def test_the_latest_reading_becomes_the_flat_metric_map(journal):
    journal.append(make_reading(), known_ts=KNOWN_AT)
    readings = source(journal).readings(known_by=RUN_AT)

    assert readings[M.REALIZED_VOL] == pytest.approx(0.02)
    assert readings[M.REGIME_CONFIDENCE] == pytest.approx(0.8)
    assert readings[M.REGIME_ID] == float(M.label_to_id(M.REGIME_CALM))


def test_a_predicate_on_a_journal_metric_can_be_answered_end_to_end(journal):
    """The whole point of this source: a manifest predicate naming an
    ``observatory.*`` metric gets a real answer from the recorded series."""
    journal.append(make_reading(), known_ts=KNOWN_AT)
    checker = PredicateEvaluator([source(journal)], clock=lambda: RUN_AT)

    assert checker.holds("T-0042", {"metric": M.REALIZED_VOL, "op": "<", "value": 0.05}) is True
    assert checker.holds("T-0042", {"metric": M.REALIZED_VOL, "op": ">", "value": 0.05}) is False


# -- the two-timestamp rule ---------------------------------------------------


def test_a_reading_that_became_known_after_the_run_instant_is_not_used(journal):
    """Knowledge the run did not have cannot decide the run's verdicts. With
    only a later-known reading on file, the source has nothing to say — and
    says so, rather than reaching forward for it."""
    journal.append(make_reading(), known_ts=pd.Timestamp("2026-09-12T06:00:00", tz="UTC"))
    with pytest.raises(ReadingsUnavailableError):
        source(journal).readings(known_by=RUN_AT)


def test_the_reading_used_is_the_latest_one_knowable_at_the_run_instant(journal):
    """A later belief about the same period exists but was formed after the
    run: the run still answers with what it actually held."""
    journal.append(make_reading(confidence=0.4), known_ts=KNOWN_AT)
    journal.append(
        make_reading(as_of=pd.Timestamp("2026-09-12T00:00:00", tz="UTC"), confidence=0.9),
        known_ts=pd.Timestamp("2026-09-13T03:40:00", tz="UTC"),
    )
    readings = source(journal).readings(known_by=RUN_AT)
    assert readings[M.REGIME_CONFIDENCE] == pytest.approx(0.4)


# -- outages ------------------------------------------------------------------


def test_an_empty_journal_is_an_outage_not_a_calm_regime(journal):
    """``observatory.regime_journal`` is emphatic that an empty series is 'no
    history yet' and never ``calm``. Nothing may be revived on it."""
    with pytest.raises(ReadingsUnavailableError, match="no reading"):
        source(journal).readings(known_by=RUN_AT)


def test_a_corrupt_journal_is_an_outage(journal):
    journal.append(make_reading(), known_ts=KNOWN_AT)
    journal.path.write_text("{not json at all\n", encoding="utf-8")
    with pytest.raises(ReadingsUnavailableError):
        source(journal).readings(known_by=RUN_AT)


def test_a_stale_reading_is_refused_rather_than_compared(journal):
    """Three weeks old is not a measurement of tonight; comparing a threshold
    against it is a guess that nothing changed, and the Cryochamber exists
    because things change."""
    journal.append(
        make_reading(as_of=pd.Timestamp("2026-08-20T00:00:00", tz="UTC")),
        known_ts=pd.Timestamp("2026-08-21T03:40:00", tz="UTC"),
    )
    with pytest.raises(ReadingsUnavailableError, match="freshness"):
        source(journal).readings(known_by=RUN_AT)


def test_a_reading_from_last_night_is_fresh_enough(journal):
    """One missed nightly run must not turn every predicate into an outage."""
    journal.append(
        make_reading(as_of=pd.Timestamp("2026-09-10T00:00:00", tz="UTC")),
        known_ts=pd.Timestamp("2026-09-11T04:00:00", tz="UTC"),
    )
    assert source(journal).readings(known_by=RUN_AT)[M.REALIZED_VOL] == pytest.approx(0.02)


def test_the_freshness_bound_can_be_disabled_explicitly(journal):
    """Opting out is possible but has to be typed — the default is the bound."""
    journal.append(
        make_reading(as_of=pd.Timestamp("2026-01-01T00:00:00", tz="UTC")),
        known_ts=pd.Timestamp("2026-01-02T00:00:00", tz="UTC"),
    )
    assert source(journal, max_age=None).readings(known_by=RUN_AT)


# -- construction is inert ----------------------------------------------------


def test_constructing_the_source_opens_nothing(tmp_path, monkeypatch):
    """D-112: ``flows.warden.default_dependencies`` builds one of these while
    merely describing a deployment."""
    monkeypatch.chdir(tmp_path)
    RegimeJournalReadings()
    assert list(tmp_path.iterdir()) == []


def test_describe_names_the_source_without_opening_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "not yet opened" in RegimeJournalReadings().describe()
    assert list(tmp_path.iterdir()) == []
