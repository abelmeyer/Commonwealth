"""Revival accounting: re-entry from the Cryochamber (SPEC §9).

SPEC §9: "Revival is re-entry, not resurrection: increments the trial
counter (raises everyone's DSR bar, including its own); full Gamemaker
gauntlet on data including its death period; if graduated, enters live at
minimum allocation regardless of prior record."

This module owns the first two of those three: the trial-counter increment
and the death-period data-window check that gate a ``cryo -> in_arena``
transition. It calls ``cornucopia.trials.TrialRegistry`` — the trial
counter itself is cornucopia-owned (D-003); this package only invokes it
with ``kind="revival"``, which ``TrialRegistry`` already recognizes (see
``cornucopia.trials.TRIAL_KINDS``). Running the actual gauntlet and
handling graduation into live trading are out of this package's scope
(gamemaker/, arena/, and Victors' Village respectively) — this module hands
back a tribute in ``in_arena`` status, ready for those to run.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any

from lifecycle.cryo import CryoRecord
from lifecycle.states import transition


class RevivalError(ValueError):
    """Raised when a revival request is invalid."""


def _parse_iso_date(name: str, value: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise RevivalError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


def validate_revival_window(frozen: str, data_start: str, data_end: str) -> None:
    """The death-period data-window check: ``data_start <= frozen <= data_end``.

    A revival that evaluates the gauntlet only on data AFTER the freeze
    would never re-test the exact conditions that killed the tribute —
    exactly the blind spot RULES.md closes by requiring the death period
    inside the re-run window.
    """
    frozen_date = _parse_iso_date("frozen", frozen)
    start_date = _parse_iso_date("data_start", data_start)
    end_date = _parse_iso_date("data_end", data_end)
    if end_date < start_date:
        raise RevivalError(f"data_end {data_end} precedes data_start {data_start}")
    if not (start_date <= frozen_date <= end_date):
        raise RevivalError(
            f"revival window [{data_start}, {data_end}] does not include the "
            f"death period ({frozen}) — SPEC §9 requires the full gauntlet to "
            "re-run on data that includes the death period"
        )


@dataclass(frozen=True)
class RevivalResult:
    """One completed revival: the new trial and the tribute's new status."""

    tribute_id: str
    run_id: str
    new_status: str
    trial_count: int


def revive(
    record: CryoRecord,
    *,
    family: str,
    district: str,
    git_sha: str,
    data_start: str,
    data_end: str,
    registry: Any,
) -> RevivalResult:
    """Re-enter a frozen tribute into the Arena.

    ``registry`` is a ``cornucopia.trials.TrialRegistry`` (or a test double
    with the same surface — see ``tests/lifecycle/test_revival.py``).
    Raises ``RevivalError`` if the data window omits the death period, and
    ``lifecycle.states.IllegalTransitionError`` if called on anything other
    than a legitimate cryo re-entry (defense in depth — every caller in this
    codebase should already only call this from ``cryo``).
    """
    transition("cryo", "in_arena")
    validate_revival_window(record.frozen, data_start, data_end)

    run_id = registry.register_trial(
        tribute_id=record.tribute_id,
        family=family,
        district=district,
        kind="revival",
        git_sha=git_sha,
        data_start=data_start,
        data_end=data_end,
    )
    trial_count = registry.trial_count(family=family, district=district)
    return RevivalResult(
        tribute_id=record.tribute_id,
        run_id=run_id,
        new_status="in_arena",
        trial_count=trial_count,
    )
