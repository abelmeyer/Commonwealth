"""The lifecycle state machine's structural invariants (SPEC §7 §9).

The one invariant that matters most: Graveyard is terminal. This is
enforced STRUCTURALLY (no entry in the transition table), not by
convention, so this file enumerates every one of the 7×7 = 49 ordered
status pairs and checks each against the machine directly — a future edit
that accidentally wires an escape hatch out of ``graveyard`` fails this
test even if nobody thought to add a case for it.
"""
from __future__ import annotations

import itertools

import pytest

from lifecycle.states import (
    STATUSES,
    IllegalTransitionError,
    UnknownStatusError,
    is_legal_transition,
    legal_next_statuses,
    transition,
)

# The complete legal transition set, hand-derived from SPEC §8/§9 prose —
# this is the oracle the enumeration test below checks the module against.
EXPECTED_LEGAL = {
    ("draft", "in_arena"),
    ("in_arena", "judged"),
    ("in_arena", "cryo"),
    ("in_arena", "graveyard"),
    ("judged", "victor"),
    ("judged", "cryo"),
    ("judged", "graveyard"),
    ("victor", "bench"),
    ("bench", "victor"),
    ("bench", "cryo"),
    ("bench", "graveyard"),
    ("cryo", "in_arena"),
}


def test_expected_legal_set_matches_module_for_every_pair():
    """Enumerate all 49 ordered (from, to) pairs over the 7 statuses."""
    all_pairs = list(itertools.product(STATUSES, repeat=2))
    assert len(all_pairs) == 49
    for from_status, to_status in all_pairs:
        expected = (from_status, to_status) in EXPECTED_LEGAL
        assert is_legal_transition(from_status, to_status) is expected, (
            f"{from_status} -> {to_status}: expected legal={expected}"
        )


def test_graveyard_has_zero_outgoing_transitions_to_any_status():
    """The invariant, stated directly: no (graveyard, X) pair is ever legal,
    including graveyard -> graveyard."""
    for to_status in STATUSES:
        assert is_legal_transition("graveyard", to_status) is False
    assert legal_next_statuses("graveyard") == frozenset()


def test_graveyard_transition_always_raises():
    for to_status in STATUSES:
        with pytest.raises(IllegalTransitionError):
            transition("graveyard", to_status)


def test_no_status_transitions_to_itself():
    for status in STATUSES:
        assert is_legal_transition(status, status) is False


def test_legal_transition_returns_transition_record():
    result = transition("draft", "in_arena")
    assert result.from_status == "draft"
    assert result.to_status == "in_arena"


def test_illegal_transition_raises_with_legal_targets_named():
    with pytest.raises(IllegalTransitionError, match="in_arena"):
        transition("draft", "victor")


@pytest.mark.parametrize("bad_status", ["", "live", "DRAFT", "in-arena"])
def test_unknown_status_rejected_on_either_side(bad_status):
    with pytest.raises(UnknownStatusError):
        is_legal_transition(bad_status, "draft")
    with pytest.raises(UnknownStatusError):
        is_legal_transition("draft", bad_status)
    with pytest.raises(UnknownStatusError):
        legal_next_statuses(bad_status)


def test_every_status_reachable_and_every_non_terminal_has_an_exit():
    """Sanity check on the machine's shape: no status is stranded."""
    reachable_targets = {to for _, to in EXPECTED_LEGAL}
    assert reachable_targets == set(STATUSES) - {"draft"}  # draft is only an entry point
    for status in STATUSES:
        if status == "graveyard":
            continue
        assert legal_next_statuses(status), f"{status} has no legal exit"
