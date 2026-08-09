"""Shared exact-arithmetic tolerance primitive (SPEC §12).

CLAUDE.md's reconciliation instruction is explicit: never float-compare
positions without a stated tolerance and a documented reason for it. This
module is the single place that rule is enforced, so both fill matching
(``reconcile.fills``) and position matching (``reconcile.positions``) share
one validated definition of "close enough" instead of each re-implementing
the check.

Every quantity in this package is a ``decimal.Decimal``. Callers that pass
``float`` get a ``TypeError`` immediately rather than a silently-imprecise
comparison later.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Tolerance:
    """A comparison tolerance that cannot exist without a documented reason.

    ``value`` is the maximum absolute difference treated as "the same
    number". ``reason`` must be a non-empty explanation of why any
    difference at all is acceptable (e.g. "venue statement rounds to the
    instrument's 1e-8 tick size"). A zero tolerance needs no reason — exact
    equality is always self-justifying.
    """

    value: Decimal
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal):
            raise TypeError(f"tolerance value must be a Decimal, got {type(self.value).__name__}")
        if self.value < 0:
            raise ValueError("tolerance value must be >= 0")
        if self.value > 0 and not (self.reason and self.reason.strip()):
            raise ValueError(
                "a non-zero tolerance requires a non-empty documented reason "
                "(SPEC §12 / CLAUDE.md: never float-compare positions without one)"
            )

    @classmethod
    def exact(cls) -> "Tolerance":
        """Zero tolerance — values must match exactly."""
        return cls(value=Decimal("0"), reason=None)

    def matches(self, a: Decimal, b: Decimal) -> bool:
        if not isinstance(a, Decimal) or not isinstance(b, Decimal):
            raise TypeError("Tolerance.matches requires Decimal operands")
        return abs(a - b) <= self.value
