"""The Graveyard record: permanent death, never revivable (SPEC §7 ``death:``
manifest block, SPEC §9).

There is no revival path for a ``DeathRecord`` anywhere in this package —
``lifecycle.states`` gives ``graveyard`` zero outgoing transitions, and
nothing in this module reads a ``DeathRecord`` back into a live status.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Optional

from lifecycle.taxonomy import validate_graveyard_cause


def _validate_iso_date(name: str, value: str) -> None:
    try:
        _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


@dataclass(frozen=True)
class DeathRecord:
    """One tribute's permanent kill: when, why, and the Prosecutor's memo.

    ``prosecutor_memo`` is a link (SPEC §7), not the memo text itself — this
    package does not own the Prosecutor workflow (SPEC §8 step 7), only the
    lifecycle bookkeeping around its verdict.
    """

    tribute_id: str
    date: str  # ISO date
    cause: str
    prosecutor_memo: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.tribute_id or not str(self.tribute_id).strip():
            raise ValueError("tribute_id is mandatory")
        _validate_iso_date("date", self.date)
        validate_graveyard_cause(self.cause)
