"""Position-level reconciliation (SPEC §12: "hourly internal-position vs.
exchange-position check; any mismatch alerts and halts new orders").

This is a check independent of fill matching: it catches a bug in our own
position bookkeeping even when every individual fill matched, and catches a
venue-side booking error even when our fills are internally consistent.
"""
from __future__ import annotations

from decimal import Decimal

from reconcile.records import FillRecord
from reconcile.report import Discrepancy, DiscrepancyCategory, decimal_str
from reconcile.tolerance import Tolerance


def compute_position(fills: tuple[FillRecord, ...]) -> dict[str, Decimal]:
    """Net signed position per symbol from a set of fills, summed exactly."""
    position: dict[str, Decimal] = {}
    for fill in fills:
        position[fill.symbol] = position.get(fill.symbol, Decimal("0")) + fill.signed_qty
    return position


def reconcile_positions(
    our_positions: dict[str, Decimal],
    venue_positions: dict[str, Decimal],
    *,
    tolerance: Tolerance | None = None,
) -> tuple[Discrepancy, ...]:
    """Compare per-symbol net positions and return every discrepancy found.

    A symbol present on only one side is a discrepancy UNLESS the absent
    side's implied position is exactly zero (a flat symbol not worth
    listing is not a discrepancy). ``key`` on the resulting ``Discrepancy``
    is the bare symbol — there is no fill-level id at this granularity.
    """
    tolerance = tolerance or Tolerance.exact()
    discrepancies: list[Discrepancy] = []

    for symbol in sorted(set(our_positions) | set(venue_positions)):
        ours = our_positions.get(symbol, Decimal("0"))
        venue = venue_positions.get(symbol, Decimal("0"))

        if not isinstance(ours, Decimal) or not isinstance(venue, Decimal):
            raise TypeError("positions must be Decimal (exact arithmetic, SPEC §12)")

        if symbol not in our_positions and venue != 0:
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.MISSING_ON_OUR_SIDE,
                    symbol=symbol,
                    key=symbol,
                    detail=(
                        f"venue statement shows a position of {decimal_str(venue)} in "
                        f"{symbol} that we have no record of"
                    ),
                )
            )
            continue
        if symbol not in venue_positions and ours != 0:
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.MISSING_ON_THEIR_SIDE,
                    symbol=symbol,
                    key=symbol,
                    detail=(
                        f"our record shows a position of {decimal_str(ours)} in "
                        f"{symbol} that the venue statement has no record of"
                    ),
                )
            )
            continue

        if not tolerance.matches(ours, venue):
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.QUANTITY_MISMATCH,
                    symbol=symbol,
                    key=symbol,
                    detail=(
                        f"position mismatch in {symbol}: "
                        f"ours={decimal_str(ours)} venue={decimal_str(venue)}"
                    ),
                )
            )

    return tuple(discrepancies)
