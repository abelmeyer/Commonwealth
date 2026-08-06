"""Cryochamber record validation (SPEC §7 ``cryo:`` manifest block)."""
from __future__ import annotations

import pytest

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate

PREDICATE = RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0)


def make_record(**overrides):
    kwargs = dict(
        tribute_id="T-0042",
        frozen="2026-11-02",
        reasons=("costs_exceed_edge",),
        predicates=(PREDICATE,),
    )
    kwargs.update(overrides)
    return CryoRecord(**kwargs)


def test_valid_record_constructs():
    record = make_record()
    assert record.tribute_id == "T-0042"
    assert record.reasons == ("costs_exceed_edge",)


def test_empty_tribute_id_rejected():
    with pytest.raises(ValueError):
        make_record(tribute_id="")


def test_malformed_frozen_date_rejected():
    with pytest.raises(ValueError):
        make_record(frozen="not-a-date")


def test_empty_reasons_rejected():
    with pytest.raises(ValueError):
        make_record(reasons=())


def test_unknown_reason_rejected():
    with pytest.raises(ValueError):
        make_record(reasons=("vibes",))


def test_graveyard_cause_rejected_as_cryo_reason():
    """A permanent-death cause has no business freezing a tribute."""
    with pytest.raises(ValueError):
        make_record(reasons=("pbo",))


def test_empty_predicates_rejected():
    with pytest.raises(ValueError):
        make_record(predicates=())


def test_record_is_frozen():
    record = make_record()
    with pytest.raises(Exception):
        record.tribute_id = "T-9999"
