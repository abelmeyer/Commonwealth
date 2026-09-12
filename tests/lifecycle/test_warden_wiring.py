"""The Warden sweep end to end: the real registry, the real evaluator, a fake
reviver (D-155).

``tests/flows/test_warden.py`` covers ``sweep_once``'s logic against fakes for
everything, and deliberately imports no ``lifecycle`` (see
``flows/contracts.py``). This suite is the other half of that arrangement and
lives on the lifecycle side: it drives the same ``flows.warden.sweep_once``
with the REAL ``CryochamberRegistry`` reading a fixture manifest tree and the
REAL ``PredicateEvaluator`` reading a fixture readings source, so the wiring
``flows.warden.default_dependencies`` performs is exercised rather than
asserted.

The reviver is a fake on purpose: a real one registers an MLflow trial, and
nothing in this repo's test suite spends one. No network, no Supabase, no
MLflow, no credentials.
"""
from __future__ import annotations

import datetime as _dt

import pytest

from flows.warden import WardenSweepError, run_once, sweep_once
from lifecycle.predicates import PredicateEvaluator
from lifecycle.warden import CryochamberRegistry
from tests.lifecycle.cryochamber_fixtures import make_cryochamber

RUN_AT = _dt.datetime(2026, 9, 12, 4, 0, tzinfo=_dt.timezone.utc)

ALL_HOLD = {"maker_fee_tier": -0.01, "median_spread_bps_30d": 3.5}
ONE_HOLDS = {"maker_fee_tier": -0.01, "median_spread_bps_30d": 9.0}


class StaticSource:
    def __init__(self, readings):
        self._readings = dict(readings)

    def readings(self, *, known_by):
        return dict(self._readings)

    def describe(self):
        return "fixture readings"


class RecordingReviver:
    """Stands in for ``lifecycle.revival.CryochamberReviver``: records the call
    instead of spending a trial."""

    def __init__(self, crash_for=frozenset()):
        self.revived: "list[str]" = []
        self.crash_for = set(crash_for)

    def revive(self, tribute_id: str) -> None:
        if tribute_id in self.crash_for:
            raise RuntimeError(f"simulated failure reviving {tribute_id}")
        self.revived.append(tribute_id)


class RecordingAlerter:
    def __init__(self):
        self.sent: "list[dict]" = []

    def send(self, title, message, severity="info"):
        self.sent.append({"title": title, "message": message, "severity": severity})
        return True


def sweep(root, readings, *, reviver=None):
    reviver = reviver or RecordingReviver()
    alerter = RecordingAlerter()
    result = sweep_once(
        CryochamberRegistry(root),
        PredicateEvaluator([StaticSource(readings)], clock=lambda: RUN_AT),
        reviver,
        alerter,
        clock=lambda: RUN_AT,
    )
    return result, reviver, alerter


# -- a tribute whose predicates all hold --------------------------------------


def test_a_tribute_whose_predicates_all_hold_is_revived_and_alerted(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    result, reviver, alerter = sweep(tmp_path, ALL_HOLD)

    assert result.ok
    assert result.revived == ["T-0042"]
    assert reviver.revived == ["T-0042"]
    (outcome,) = result.outcomes
    assert (outcome.predicates_checked, outcome.predicates_held) == (2, 2)
    assert outcome.revived is True
    assert alerter.sent[0]["title"] == "Warden: tribute revived"


def test_partial_satisfaction_does_not_revive(tmp_path):
    """ALL, not ANY — SPEC §7's worked example needs the fee tier AND the
    spread to have improved."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    result, reviver, alerter = sweep(tmp_path, ONE_HOLDS)

    assert result.ok
    assert result.revived == []
    assert reviver.revived == []
    assert alerter.sent == []
    assert result.outcomes[0].predicates_held == 1


# -- the missing reading, through the whole loop ------------------------------


def test_a_missing_reading_leaves_the_tribute_frozen_and_fails_the_run(tmp_path):
    """The safety case end to end: an incomplete snapshot does not revive, is
    recorded against the tribute, and turns the run red."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    result, reviver, alerter = sweep(tmp_path, {"maker_fee_tier": -0.01})

    assert not result.ok
    assert result.failed == ["T-0042"]
    assert reviver.revived == []
    assert alerter.sent == []
    error = result.outcomes[0].error
    assert "MissingReadingError" in error
    assert "median_spread_bps_30d" in error  # names the metric that was absent
    assert "T-0042" in error


def test_an_unmeasurable_reading_leaves_the_tribute_frozen_and_fails_the_run(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    readings = dict(ALL_HOLD, median_spread_bps_30d=float("nan"))
    result, reviver, _ = sweep(tmp_path, readings)

    assert result.failed == ["T-0042"]
    assert reviver.revived == []
    assert "UnmeasurableReadingError" in result.outcomes[0].error


def test_run_once_turns_a_failed_tribute_into_a_hard_failure(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    with pytest.raises(WardenSweepError) as excinfo:
        run_once(
            CryochamberRegistry(tmp_path),
            PredicateEvaluator([StaticSource({})], clock=lambda: RUN_AT),
            RecordingReviver(),
            RecordingAlerter(),
            clock=lambda: RUN_AT,
        )
    assert excinfo.value.result.failed == ["T-0042"]


# -- isolation across tributes ------------------------------------------------


def test_one_tributes_missing_metric_does_not_hide_the_others(tmp_path):
    """The sweep's per-tribute isolation, driven by the real pieces: T-0042's
    metrics are present and hold, T-0043's are not."""
    make_cryochamber(
        tmp_path,
        {"tribute_id": "T-0042"},
        {
            "tribute_id": "T-0043",
            "family": "carry",
            "predicates": [{"metric": "funding_inversion_days", "op": ">=", "value": 5}],
        },
    )
    result, reviver, _ = sweep(tmp_path, ALL_HOLD)

    assert reviver.revived == ["T-0042"]
    assert result.failed == ["T-0043"]
    assert result.revived == ["T-0042"]


def test_a_failing_revive_leaves_the_tribute_exactly_as_it_was(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    result, reviver, alerter = sweep(
        tmp_path, ALL_HOLD, reviver=RecordingReviver(crash_for={"T-0042"})
    )

    assert result.failed == ["T-0042"]
    assert reviver.revived == []
    assert alerter.sent == []
    # Still frozen, because nothing but the reviver could have changed that.
    assert [t.id for t in CryochamberRegistry(tmp_path).list_cryo_tributes()] == ["T-0042"]


# -- the empty Cryochamber ----------------------------------------------------


def test_an_empty_cryochamber_is_a_clean_quiet_sweep(tmp_path):
    """Today's real state, and the shape the nightly unit will report every
    night until something is frozen."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "status": "draft"})
    result, reviver, alerter = sweep(tmp_path, ALL_HOLD)

    assert result.ok
    assert result.outcomes == []
    assert reviver.revived == []
    assert alerter.sent == []
    assert "0 evaluated" in result.summary()


# -- one snapshot for the whole sweep -----------------------------------------


def test_every_tribute_in_a_sweep_is_judged_against_the_same_readings(tmp_path):
    class CountingSource(StaticSource):
        def __init__(self, readings):
            super().__init__(readings)
            self.calls = 0

        def readings(self, *, known_by):
            self.calls += 1
            return super().readings(known_by=known_by)

    make_cryochamber(
        tmp_path,
        {"tribute_id": "T-0042"},
        {"tribute_id": "T-0043", "family": "carry"},
        {"tribute_id": "T-0044", "family": "vol"},
    )
    source = CountingSource(ALL_HOLD)
    result = sweep_once(
        CryochamberRegistry(tmp_path),
        PredicateEvaluator([source], clock=lambda: RUN_AT),
        RecordingReviver(),
        RecordingAlerter(),
        clock=lambda: RUN_AT,
    )
    assert sorted(result.revived) == ["T-0042", "T-0043", "T-0044"]
    assert source.calls == 1
