"""Victors' Village exceptions.

Every failure in this package is loud. Nothing here returns a permissive
default, an empty config, or a ``None`` that a caller could mistake for
"fine" — a limit that could not be loaded, parsed or verified raises, and
the pre-trade gate turns that raise into a DENY (SPEC §12, D-030 primitive 3).
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Union


class VillageError(Exception):
    """Base class for every Victors' Village safety-primitive failure."""


class MandateError(VillageError):
    """The per-pod mandate could not be loaded or is not valid.

    Carries every validation error found, not just the first, so an operator
    fixing a mandate file sees the whole list in one pass.
    """

    def __init__(self, path: Union[str, Path], errors: "List[str]") -> None:
        self.path = Path(path)
        self.errors = list(errors)
        joined = "; ".join(self.errors) if self.errors else "(no errors given)"
        super().__init__(f"{self.path}: mandate rejected — {joined}")


class RiskLimitsError(VillageError):
    """The account-wide risk limits file could not be loaded or is not valid."""

    def __init__(self, path: Union[str, Path], errors: "List[str]") -> None:
        self.path = Path(path)
        self.errors = list(errors)
        joined = "; ".join(self.errors) if self.errors else "(no errors given)"
        super().__init__(f"{self.path}: risk limits rejected — {joined}")


class LedgerError(VillageError):
    """The audit ledger could not be appended to, read, or verified.

    A gate decision that cannot be recorded is not a decision the system is
    allowed to act on: the gate downgrades to DENY when this is raised
    (SPEC §12, D-030 primitive 4).
    """


class LedgerTampered(LedgerError):
    """The audit ledger's hash chain does not verify — a record was edited,
    deleted, reordered, or forged after the fact."""
