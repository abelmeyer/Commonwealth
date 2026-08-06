"""Graveyard record validation (SPEC §7 ``death:`` manifest block)."""
from __future__ import annotations

import pytest

from lifecycle.graveyard import DeathRecord


def make_record(**overrides):
    kwargs = dict(
        tribute_id="T-0007",
        date="2026-08-06",
        cause="pbo",
        prosecutor_memo="https://example.invalid/memo",
    )
    kwargs.update(overrides)
    return DeathRecord(**kwargs)


def test_valid_record_constructs():
    record = make_record()
    assert record.cause == "pbo"


def test_prosecutor_memo_optional():
    record = make_record(prosecutor_memo=None)
    assert record.prosecutor_memo is None


def test_empty_tribute_id_rejected():
    with pytest.raises(ValueError):
        make_record(tribute_id="")


def test_malformed_date_rejected():
    with pytest.raises(ValueError):
        make_record(date="soon")


def test_unknown_cause_rejected():
    with pytest.raises(ValueError):
        make_record(cause="vibes")


def test_cryochamber_reason_rejected_as_death_cause():
    """A conditional-death reason must not be usable to bury a tribute
    permanently — that would be a taxonomy leak from Cryo into Graveyard."""
    with pytest.raises(ValueError):
        make_record(cause="wrong_regime")


def test_record_is_frozen():
    record = make_record()
    with pytest.raises(Exception):
        record.cause = "leakage"
