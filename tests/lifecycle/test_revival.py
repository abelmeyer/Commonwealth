"""Revival accounting (SPEC §9): trial-counter increment + the death-period
data-window check, against a fake ``cornucopia.trials.TrialRegistry``
double (same pattern as ``tests/cornucopia/test_trials.py``).
"""
from __future__ import annotations

import pytest

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate
from lifecycle.revival import RevivalError, revive, validate_revival_window

PREDICATE = RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0)


class FakeRegistry:
    """In-memory double for cornucopia.trials.TrialRegistry — this package
    only imports the real one; it does not own or re-test it."""

    def __init__(self, existing_count=0):
        self.registered = []
        self._existing_count = existing_count

    def register_trial(self, **kwargs):
        self.registered.append(kwargs)
        return f"run-{len(self.registered)}"

    def trial_count(self, family=None, district=None):
        return self._existing_count + len(self.registered)


def make_record(frozen="2026-11-02"):
    return CryoRecord(
        tribute_id="T-0042",
        frozen=frozen,
        reasons=("costs_exceed_edge",),
        predicates=(PREDICATE,),
    )


def test_validate_revival_window_accepts_frozen_date_inside_range():
    validate_revival_window("2026-11-02", "2026-10-01", "2026-12-01")  # must not raise


def test_validate_revival_window_rejects_frozen_date_before_range():
    with pytest.raises(RevivalError):
        validate_revival_window("2026-09-01", "2026-10-01", "2026-12-01")


def test_validate_revival_window_rejects_frozen_date_after_range():
    with pytest.raises(RevivalError):
        validate_revival_window("2026-12-15", "2026-10-01", "2026-12-01")


def test_validate_revival_window_rejects_reversed_range():
    with pytest.raises(RevivalError):
        validate_revival_window("2026-11-02", "2026-12-01", "2026-10-01")


def test_revive_registers_a_revival_trial_and_increments_counter():
    registry = FakeRegistry(existing_count=5)
    record = make_record()

    result = revive(
        record,
        family="carry",
        district="D1",
        git_sha="abc1234",
        data_start="2026-10-01",
        data_end="2026-12-01",
        registry=registry,
    )

    assert result.tribute_id == "T-0042"
    assert result.run_id == "run-1"
    assert result.new_status == "in_arena"
    assert result.trial_count == 6  # 5 pre-existing + this revival, raising the bar for everyone
    (registered,) = registry.registered
    assert registered["kind"] == "revival"
    assert registered["tribute_id"] == "T-0042"
    assert registered["data_start"] == "2026-10-01"
    assert registered["data_end"] == "2026-12-01"


def test_revive_refuses_window_that_omits_death_period():
    registry = FakeRegistry()
    record = make_record(frozen="2026-11-02")

    with pytest.raises(RevivalError):
        revive(
            record,
            family="carry",
            district="D1",
            git_sha="abc1234",
            data_start="2026-11-03",  # starts AFTER the freeze date
            data_end="2026-12-01",
            registry=registry,
        )
    assert registry.registered == []  # refused before touching the trial counter


def test_revive_is_the_only_legal_path_out_of_cryo_and_lands_in_arena():
    """Cross-check against the state machine: revive's outcome must itself
    be a legal (cryo -> in_arena) transition, not a special case beside it."""
    from lifecycle.states import is_legal_transition

    registry = FakeRegistry()
    record = make_record()
    result = revive(
        record,
        family="carry",
        district="D1",
        git_sha="abc1234",
        data_start="2026-10-01",
        data_end="2026-12-01",
        registry=registry,
    )
    assert is_legal_transition("cryo", result.new_status)


def test_revive_raises_registry_errors_without_masking_them():
    """A registry rejection (e.g. bad family/district) must surface, not be
    swallowed — the trial counter's integrity is not this module's to
    second-guess (D-003 lives in cornucopia.trials)."""

    class RejectingRegistry(FakeRegistry):
        def register_trial(self, **kwargs):
            raise ValueError("unknown family")

    registry = RejectingRegistry()
    record = make_record()
    with pytest.raises(ValueError, match="unknown family"):
        revive(
            record,
            family="not-a-real-family",
            district="D1",
            git_sha="abc1234",
            data_start="2026-10-01",
            data_end="2026-12-01",
            registry=registry,
        )
