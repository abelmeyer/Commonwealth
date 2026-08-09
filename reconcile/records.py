"""Record shapes for reconciliation inputs (SPEC §12).

Both sides of a reconciliation — our internal fill/position record and a
venue statement — are expressed in these same shapes so ``reconcile.fills``
and ``reconcile.positions`` treat them identically regardless of source.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Side = Literal["buy", "sell"]

_SIDE_SIGN: dict[Side, int] = {"buy": 1, "sell": -1}


@dataclass(frozen=True)
class FillRecord:
    """One fill, as recorded on either our side or the venue's side.

    ``venue_fill_id`` is the exchange-assigned trade identifier and is the
    ONLY key used to match a fill across the two sides — symbol/side/qty/
    price are compared, never used for matching, so a genuine price or
    quantity discrepancy on the same trade is detected rather than treated
    as two different trades.
    """

    venue_fill_id: str
    symbol: str
    side: Side
    qty: Decimal
    price: Decimal

    def __post_init__(self) -> None:
        if not self.venue_fill_id:
            raise ValueError("venue_fill_id must be non-empty")
        if not self.symbol:
            raise ValueError("symbol must be non-empty")
        if self.side not in _SIDE_SIGN:
            raise ValueError(f"side must be 'buy' or 'sell', got {self.side!r}")
        if not isinstance(self.qty, Decimal) or not isinstance(self.price, Decimal):
            raise TypeError("qty and price must be Decimal (exact arithmetic, SPEC §12)")
        if self.qty <= 0:
            raise ValueError("qty must be positive; direction comes from side")
        if self.price <= 0:
            raise ValueError("price must be positive")

    @property
    def signed_qty(self) -> Decimal:
        """Position contribution: +qty for buy, -qty for sell."""
        return self.qty * _SIDE_SIGN[self.side]
