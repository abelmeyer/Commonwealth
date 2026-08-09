"""The structured reconciliation report (SPEC §12).

SPEC §12 is explicit: "any mismatch alerts and halts new orders." An
unreconciled discrepancy is therefore never a warning that scrolls past —
``ReconciliationReport.clean`` is False and ``halt_trading`` is True the
moment even one ``Discrepancy`` exists, and a caller has to notice that
before it can proceed. A clean statement produces an empty discrepancy list
and reconciles silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class DiscrepancyCategory(str, Enum):
    """The five discrepancy categories this package detects."""

    MISSING_ON_OUR_SIDE = "missing_on_our_side"
    MISSING_ON_THEIR_SIDE = "missing_on_their_side"
    QUANTITY_MISMATCH = "quantity_mismatch"
    PRICE_MISMATCH = "price_mismatch"
    DUPLICATE = "duplicate"
    # Added by the integrator after Track AM's property suite found that side
    # and symbol were documented as compared but never actually were (D-106).
    # These are not cosmetic: a side disagreement is a 2x position error, the
    # single worst mundane reconciliation failure, and it was reconciling
    # CLEANLY. A symbol disagreement under a shared venue_fill_id means the two
    # records are not the same trade at all.
    SIDE_MISMATCH = "side_mismatch"
    SYMBOL_MISMATCH = "symbol_mismatch"


@dataclass(frozen=True)
class Discrepancy:
    """One reconciliation failure, always tied to a symbol and a key.

    ``key`` is the identifier the discrepancy was found under: a
    ``venue_fill_id`` for fill-level discrepancies, a bare symbol for
    position-level ones. ``detail`` is a human-readable, fully-specific
    explanation (values included) — the report must never say only
    "mismatch" without saying what the numbers were.
    """

    category: DiscrepancyCategory
    symbol: str
    key: str
    detail: str

    def to_dict(self) -> dict:
        return {
            "category": self.category.value,
            "symbol": self.symbol,
            "key": self.key,
            "detail": self.detail,
        }


def decimal_str(value: Decimal) -> str:
    return format(value, "f")


@dataclass(frozen=True)
class ReconciliationReport:
    """The combined output of a fill and/or position reconciliation.

    ``fill_discrepancies`` and ``position_discrepancies`` are kept separate
    so a caller can distinguish a per-trade problem from a net-position
    problem, but ``clean``/``halt_trading`` are computed over the union —
    a position-level match cannot paper over a fill-level miss, and vice
    versa.
    """

    fill_discrepancies: tuple[Discrepancy, ...] = field(default_factory=tuple)
    position_discrepancies: tuple[Discrepancy, ...] = field(default_factory=tuple)

    @property
    def discrepancies(self) -> tuple[Discrepancy, ...]:
        return self.fill_discrepancies + self.position_discrepancies

    @property
    def clean(self) -> bool:
        return len(self.discrepancies) == 0

    @property
    def halt_trading(self) -> bool:
        """SPEC §12: any mismatch alerts and halts new orders."""
        return not self.clean

    def by_category(self, category: DiscrepancyCategory) -> tuple[Discrepancy, ...]:
        return tuple(d for d in self.discrepancies if d.category is category)

    def to_dict(self) -> dict:
        return {
            "clean": self.clean,
            "halt_trading": self.halt_trading,
            "fill_discrepancies": [d.to_dict() for d in self.fill_discrepancies],
            "position_discrepancies": [d.to_dict() for d in self.position_discrepancies],
        }
