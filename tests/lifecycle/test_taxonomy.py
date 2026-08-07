"""Permanent vs conditional death taxonomy (SPEC §9)."""
from __future__ import annotations

import pytest

from lifecycle.taxonomy import (
    CRYOCHAMBER_CAUSES,
    GRAVEYARD_CAUSES,
    UnknownCauseError,
    validate_cryochamber_reason,
    validate_graveyard_cause,
)


def test_taxonomies_are_disjoint():
    """A single cause string must never satisfy both — a caller could
    otherwise route a permanent kill into a revivable freeze."""
    assert GRAVEYARD_CAUSES.isdisjoint(CRYOCHAMBER_CAUSES)


@pytest.mark.parametrize(
    "cause",
    ["lookahead", "leakage", "no_mechanism", "failed_holdout", "pbo", "irreproducible", "other"],
)
def test_graveyard_causes_from_spec_accepted(cause):
    validate_graveyard_cause(cause)  # must not raise


@pytest.mark.parametrize(
    "reason",
    ["costs_exceed_edge", "wrong_regime", "capacity_below_minimum", "insufficient_data", "structural"],
)
def test_cryochamber_reasons_from_spec_accepted(reason):
    validate_cryochamber_reason(reason)  # must not raise


def test_unknown_graveyard_cause_rejected():
    with pytest.raises(UnknownCauseError):
        validate_graveyard_cause("vibes")


def test_unknown_cryochamber_reason_rejected():
    with pytest.raises(UnknownCauseError):
        validate_cryochamber_reason("vibes")


def test_cryochamber_cause_is_not_a_valid_graveyard_cause():
    with pytest.raises(UnknownCauseError):
        validate_graveyard_cause("costs_exceed_edge")


def test_graveyard_cause_is_not_a_valid_cryochamber_reason():
    with pytest.raises(UnknownCauseError):
        validate_cryochamber_reason("pbo")
