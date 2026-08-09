"""mentors.grammar — the SPEC §10 hypothesis grammar and family/district
assignment."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mentors.errors import GrammarRejected  # noqa: E402
from mentors.grammar import (  # noqa: E402
    UNIVERSE_DISTRICTS,
    assign_family_district,
    validate_hypothesis,
)

from tests.mentors.fixtures import hypothesis  # noqa: E402


def test_valid_hypothesis_has_no_grammar_errors():
    assert validate_hypothesis(hypothesis()) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"signal_family": "not_a_family"},
        {"universe": "not_a_universe"},
        {"horizon": "eight_hours"},
        {"horizon": "0h"},
        {"conditioning_variable": ""},
        {"conditioning_variable": "   "},
        {"sizing_scheme": "yolo_max_leverage"},
        {"predicted_sign": "up"},
        {"entry_rules": ""},
        {"exit_rules": ""},
        {"kill_criteria": ()},
        {"name": "Not Snake Case"},
        {"name": "1starts_with_digit"},
    ],
)
def test_each_grammar_axis_is_enforced(overrides):
    errors = validate_hypothesis(hypothesis(**overrides))
    assert errors, f"expected a grammar violation for {overrides}"


def test_multiple_violations_are_all_reported_not_just_the_first():
    bad = hypothesis(signal_family="nope", universe="nope", sizing_scheme="nope")
    errors = validate_hypothesis(bad)
    assert len(errors) >= 3


@pytest.mark.parametrize("universe,expected_district", sorted(UNIVERSE_DISTRICTS.items()))
def test_assign_family_district_covers_every_registered_universe(universe, expected_district):
    family, district = assign_family_district(hypothesis(universe=universe))
    assert family == "carry"  # signal_family fixed by the fixture
    assert district == expected_district


def test_assign_family_district_matches_rules_slate_h1():
    """RULES §4 H1: cross-sectional funding carry, district D1."""
    h1 = hypothesis(signal_family="carry", universe="top100_perps")
    family, district = assign_family_district(h1)
    assert (family, district) == ("carry", "D1")


def test_assign_family_district_rejects_unknown_universe_even_if_hand_built():
    """Belt-and-suspenders: assign_family_district re-checks its own
    preconditions instead of trusting that validate_hypothesis already ran
    (same defensive pattern as intake.registrar._row_from_validated)."""
    unvalidated = hypothesis(universe="totally_made_up")
    with pytest.raises(ValueError):
        assign_family_district(unvalidated)


def test_draft_pipeline_raises_grammar_rejected_with_every_error():
    """GrammarRejected (raised by mentors.draft, exercised directly here via
    its error-collection contract) carries the full error list, not just a
    boolean."""
    errors = validate_hypothesis(hypothesis(signal_family="nope", horizon="nope"))
    exc = GrammarRejected(errors)
    assert len(exc.errors) == 2
    assert "nope" in str(exc)
