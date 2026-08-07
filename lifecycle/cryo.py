"""The Cryochamber record: a frozen tribute plus its revival predicates
(SPEC §7 ``cryo:`` manifest block, SPEC §9 conditional death).

Present only for tributes in the ``cryo`` status (``lifecycle.states``). All
of a record's predicates must hold simultaneously for the Warden to trip
revival (``lifecycle.warden``) — matching the manifest's worked example,
where a fee-sensitive strategy needs BOTH the fee tier AND the spread to
have improved, not either alone.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Tuple

from lifecycle.predicates import RevivalPredicate
from lifecycle.taxonomy import validate_cryochamber_reason


def _validate_iso_date(name: str, value: str) -> None:
    try:
        _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


@dataclass(frozen=True)
class CryoRecord:
    """One tribute's frozen state: why it froze and what would thaw it.

    ``frozen`` and the predicate ``value``\\ s are validated at construction
    so a malformed manifest fails at load time, not at the Warden's next
    nightly run.
    """

    tribute_id: str
    frozen: str  # ISO date
    reasons: Tuple[str, ...]
    predicates: Tuple[RevivalPredicate, ...]

    def __post_init__(self) -> None:
        if not self.tribute_id or not str(self.tribute_id).strip():
            raise ValueError("tribute_id is mandatory")
        _validate_iso_date("frozen", self.frozen)
        if not self.reasons:
            raise ValueError("a Cryochamber record needs at least one reason (SPEC §9)")
        for reason in self.reasons:
            validate_cryochamber_reason(reason)
        if not self.predicates:
            raise ValueError(
                "a Cryochamber record needs at least one revival predicate — "
                "a freeze with no thaw condition can never re-enter the Arena"
            )
