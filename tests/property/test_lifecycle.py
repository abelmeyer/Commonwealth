"""Lifecycle invariants that must hold on ALL inputs (SPEC §7/§9).

``tests/lifecycle/test_states.py`` already enumerates every (from, to) pair over
the seven statuses — for a 7×7 table, enumeration is complete and a property
test adds nothing there. What enumeration does *not* cover is **paths**: a
tribute's history is a sequence of transition attempts, and the SPEC's claim is
about the sequence ("never revived"), not about a single step. Death is a
property of the walk, so the walk is what is generated here.
"""
from __future__ import annotations

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import assume, given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from lifecycle.graveyard import DeathRecord  # noqa: E402
from lifecycle.states import (  # noqa: E402
    STATUSES,
    TERMINAL_STATUSES,
    IllegalTransitionError,
    UnknownStatusError,
    is_legal_transition,
    legal_next_statuses,
    transition,
)
from lifecycle.taxonomy import GRAVEYARD_CAUSES  # noqa: E402

pytestmark = pytest.mark.property

statuses = st.sampled_from(STATUSES)
walks = st.lists(statuses, min_size=1, max_size=12)


def _walk(start: str, requested):
    """Apply every legal step in ``requested``, skipping the illegal ones.

    Returns the full visited sequence. Skipping rather than raising is what a
    real caller does — it tries a transition, gets refused, and stays where it
    was — and it is the harder case for the terminal claim, because the walk
    keeps going after the refusal instead of stopping.
    """
    visited = [start]
    current = start
    for target in requested:
        if is_legal_transition(current, target):
            applied = transition(current, target)
            assert applied.from_status == current
            assert applied.to_status == target
            current = target
        visited.append(current)
    return visited


@given(start=statuses, requested=walks)
def test_graveyard_is_terminal_under_any_path(start, requested):
    """Once a tribute reaches the Graveyard it never leaves it, on any path.

    SPEC §9: "never revived". This is the invariant the whole taxonomy rests on
    — a revived corpse would re-enter the Arena carrying a verdict that was
    already spent, and the trial counter would under-count its family.
    """
    visited = _walk(start, requested)
    if "graveyard" not in visited:
        return
    first_death = visited.index("graveyard")
    assert set(visited[first_death:]) == {"graveyard"}, (
        f"escaped the Graveyard: {visited}"
    )


@given(start=statuses, requested=walks)
def test_no_walk_ever_leaves_a_terminal_status(start, requested):
    """Generalises the above over ``TERMINAL_STATUSES`` rather than the literal.

    If a status is ever added to ``TERMINAL_STATUSES`` without its outgoing
    transitions being removed, this fails and the one above still passes.
    """
    visited = _walk(start, requested)
    for index, status in enumerate(visited):
        if status in TERMINAL_STATUSES:
            assert set(visited[index:]) == {status}, f"left terminal {status}: {visited}"


@given(status=statuses)
def test_terminal_statuses_have_no_legal_successor(status):
    assume(status in TERMINAL_STATUSES)
    assert legal_next_statuses(status) == frozenset()
    for target in STATUSES:
        assert not is_legal_transition(status, target)
        with pytest.raises(IllegalTransitionError):
            transition(status, target)


@given(status=statuses)
def test_no_status_transitions_to_itself(status):
    """A transition is an event, never a no-op re-entry (states.py docstring)."""
    assert not is_legal_transition(status, status)


@given(from_status=statuses, to_status=statuses)
def test_transition_raises_exactly_when_the_step_is_illegal(from_status, to_status):
    """``transition`` and ``is_legal_transition`` can never disagree.

    Two entry points to one table is two chances to drift apart; a caller that
    asks permission and a caller that just tries must get the same answer.
    """
    legal = is_legal_transition(from_status, to_status)
    if legal:
        assert transition(from_status, to_status).to_status == to_status
        assert to_status in legal_next_statuses(from_status)
    else:
        with pytest.raises(IllegalTransitionError):
            transition(from_status, to_status)
        assert to_status not in legal_next_statuses(from_status)


@given(unknown=st.text(max_size=20), known=statuses)
def test_any_unknown_status_is_rejected_from_either_side(unknown, known):
    """An unknown status is never silently treated as illegal-but-valid.

    The distinction matters: ``UnknownStatusError`` says "this is not a status",
    ``IllegalTransitionError`` says "this step is not allowed". A typo that
    degraded into the second would read as a legitimate refusal.
    """
    assume(unknown not in STATUSES)
    with pytest.raises(UnknownStatusError):
        legal_next_statuses(unknown)
    with pytest.raises(UnknownStatusError):
        is_legal_transition(unknown, known)
    with pytest.raises(UnknownStatusError):
        is_legal_transition(known, unknown)
    with pytest.raises(UnknownStatusError):
        transition(unknown, known)


@given(
    tribute_id=st.text(alphabet="abcdefghijklmnopqrstuvwxyz-0123456789", min_size=1, max_size=12),
    cause=st.sampled_from(sorted(GRAVEYARD_CAUSES)),
    date=st.dates().map(lambda d: d.isoformat()),
    memo=st.one_of(st.none(), st.text(max_size=30)),
)
def test_any_valid_death_record_constructs(tribute_id, cause, date, memo):
    record = DeathRecord(tribute_id=tribute_id, date=date, cause=cause, prosecutor_memo=memo)
    assert record.cause in GRAVEYARD_CAUSES
    assert record.tribute_id == tribute_id


@given(
    tribute_id=st.text(alphabet="abcdefghij", min_size=1, max_size=8),
    cause=st.text(max_size=20),
    date=st.dates().map(lambda d: d.isoformat()),
)
def test_any_unrecognised_cause_of_death_is_rejected(tribute_id, cause, date):
    """A death with an off-taxonomy cause is not a death this system records.

    SPEC §9's taxonomy is what the Graveyard is *for*; a free-text cause would
    make the Dataview queries over it silently incomplete.
    """
    assume(cause not in GRAVEYARD_CAUSES)
    with pytest.raises(ValueError):
        DeathRecord(tribute_id=tribute_id, date=date, cause=cause)


@given(
    tribute_id=st.text(alphabet="abcdefghij", min_size=1, max_size=8),
    cause=st.sampled_from(sorted(GRAVEYARD_CAUSES)),
    date=st.text(max_size=12),
)
def test_any_non_iso_death_date_is_rejected(tribute_id, cause, date):
    def is_iso_date(value):
        import datetime as _dt

        try:
            _dt.date.fromisoformat(value)
        except (TypeError, ValueError):
            return False
        return True

    assume(not is_iso_date(date))
    with pytest.raises(ValueError):
        DeathRecord(tribute_id=tribute_id, date=date, cause=cause)


@given(
    tribute_id=st.sampled_from(["", "   ", "\t"]),
    cause=st.sampled_from(sorted(GRAVEYARD_CAUSES)),
    date=st.dates().map(lambda d: d.isoformat()),
)
def test_an_anonymous_death_is_rejected(tribute_id, cause, date):
    with pytest.raises(ValueError):
        DeathRecord(tribute_id=tribute_id, date=date, cause=cause)
