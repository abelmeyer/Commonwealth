"""The tribute lifecycle state machine (SPEC §7 manifest ``status``, §8-9).

Seven statuses, taken verbatim from the SPEC §7 manifest schema enum:
draft, in_arena, judged, victor, bench, cryo, graveyard.

The legal transition set is derived from the SPEC prose, not invented:

* ``draft -> in_arena``: submission / trial registration (SPEC §7
  ``trials_at_entry``).
* ``in_arena -> judged``: the full Gamemaker gauntlet (SPEC §8, all 8 steps
  through the locked final holdout) completes without a hard fail.
* ``in_arena -> cryo`` / ``in_arena -> graveyard``: SPEC §8 — "any hard fail
  → Graveyard or Cryochamber per taxonomy (§9)" — a hard fail mid-gauntlet
  (e.g. leakage caught by the LLM audit, step 1) kills the tribute before it
  ever reaches a full ``judged`` verdict.
* ``judged -> victor`` / ``judged -> cryo`` / ``judged -> graveyard``: the
  final verdict once every gauntlet step, including the locked holdout, has
  run (SPEC §9 taxonomy).
* ``cryo -> in_arena``: SPEC §9 — "Predicate trips → alert + automatic
  re-entry to Arena." Revival is re-entry, not resurrection (see
  ``lifecycle.revival``): the tribute re-runs the full gauntlet.
* ``victor -> bench``: SPEC §9 — "victors breaching drawdown rules or
  demoted by regime tilt go to the Bench."
* ``bench -> victor``: SPEC §9 — "Re-promotion requires benched shadow
  performance, not stale backtests."
* ``bench -> cryo`` / ``bench -> graveyard``: SPEC §9 Bench exit (v1.4,
  D-098) — the Bench is a probation, not a retirement home. Conditional
  shadow failure freezes with predicates; a shadow record that *refutes*
  the edge is permanent death (cause ``shadow_refuted``).

``graveyard`` has no outgoing transition anywhere in this table — permanent
death is structural, not a convention any caller has to remember (SPEC §9:
"never revived"). ``tests/lifecycle/test_states.py`` enumerates every
(from, to) pair over all seven statuses and asserts this.
"""
from __future__ import annotations

from dataclasses import dataclass

STATUSES = ("draft", "in_arena", "judged", "victor", "bench", "cryo", "graveyard")

TERMINAL_STATUSES = frozenset({"graveyard"})

_TRANSITIONS = {
    "draft": frozenset({"in_arena"}),
    "in_arena": frozenset({"judged", "cryo", "graveyard"}),
    "judged": frozenset({"victor", "cryo", "graveyard"}),
    "victor": frozenset({"bench"}),
    "bench": frozenset({"victor", "cryo", "graveyard"}),
    "cryo": frozenset({"in_arena"}),
    "graveyard": frozenset(),
}


class UnknownStatusError(ValueError):
    """Raised for a status outside the SPEC §7 enum."""


class IllegalTransitionError(ValueError):
    """Raised for a (from, to) pair not present in the lifecycle machine."""


def _check_known(status: str) -> None:
    if status not in STATUSES:
        raise UnknownStatusError(f"unknown status {status!r}; expected one of {STATUSES}")


@dataclass(frozen=True)
class Transition:
    """A single applied transition, for callers that want a record of it."""

    from_status: str
    to_status: str


def legal_next_statuses(from_status: str) -> frozenset:
    """The set of statuses reachable in one step from ``from_status``."""
    _check_known(from_status)
    return _TRANSITIONS[from_status]


def is_legal_transition(from_status: str, to_status: str) -> bool:
    """Whether ``from_status -> to_status`` is a single legal step.

    A status transitioning to itself is NOT legal — every transition in this
    machine corresponds to a real SPEC-described event (submission, gauntlet
    verdict, predicate trip, drawdown breach, re-promotion); there is no
    no-op re-entry into the same status.
    """
    _check_known(from_status)
    _check_known(to_status)
    return to_status in _TRANSITIONS[from_status]


def transition(from_status: str, to_status: str) -> Transition:
    """Apply ``from_status -> to_status``, raising if the step is illegal."""
    if not is_legal_transition(from_status, to_status):
        raise IllegalTransitionError(
            f"{from_status!r} -> {to_status!r} is not a legal lifecycle transition "
            f"(legal targets from {from_status!r}: {sorted(_TRANSITIONS[from_status])})"
        )
    return Transition(from_status=from_status, to_status=to_status)
