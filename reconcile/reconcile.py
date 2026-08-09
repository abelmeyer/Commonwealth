"""Top-level entry point: one call, one report (SPEC §12)."""
from __future__ import annotations

from decimal import Decimal

from reconcile.fills import reconcile_fills
from reconcile.positions import compute_position, reconcile_positions
from reconcile.records import FillRecord
from reconcile.report import ReconciliationReport
from reconcile.tolerance import Tolerance


def reconcile(
    our_fills: tuple[FillRecord, ...],
    venue_fills: tuple[FillRecord, ...],
    *,
    our_positions: dict[str, Decimal] | None = None,
    venue_positions: dict[str, Decimal] | None = None,
    qty_tolerance: Tolerance | None = None,
    price_tolerance: Tolerance | None = None,
    position_tolerance: Tolerance | None = None,
) -> ReconciliationReport:
    """Reconcile our internal fill/position record against a venue statement.

    Runs both checks SPEC §12 calls for: fill-level matching by
    ``venue_fill_id`` (missing/duplicate/quantity/price) and position-level
    matching (SPEC §12: "hourly internal-position vs. exchange-position
    check; any mismatch alerts and halts new orders").

    Positions default to being derived by summing the fills passed in. Pass
    ``our_positions``/``venue_positions`` explicitly when either side's
    statement gives stated ending positions directly rather than (or in
    addition to) a fill list — a venue statement commonly does.
    """
    fill_discrepancies = reconcile_fills(
        our_fills,
        venue_fills,
        qty_tolerance=qty_tolerance,
        price_tolerance=price_tolerance,
    )
    position_discrepancies = reconcile_positions(
        our_positions if our_positions is not None else compute_position(our_fills),
        venue_positions if venue_positions is not None else compute_position(venue_fills),
        tolerance=position_tolerance,
    )
    return ReconciliationReport(
        fill_discrepancies=fill_discrepancies,
        position_discrepancies=position_discrepancies,
    )
