"""Reconciliation: our internal fill/position record vs. a venue statement
(SPEC §12).

SPEC §12 requires an hourly internal-position vs. exchange-position check
where "any mismatch alerts and halts new orders." This package is that
check, generalized to also match fills one-by-one so a mismatch can be
attributed to a specific trade rather than only to a net drift in position.

Scope, per CLAUDE.md's worker-session boundary for this track: fill
matching (``reconcile.fills``), position matching (``reconcile.positions``),
the shared exact-arithmetic tolerance primitive (``reconcile.tolerance``),
and the structured report (``reconcile.report``). This package does not
place orders, does not halt trading itself, and does not read live venue
credentials — it is a pure function over two already-obtained record sets;
``ReconciliationReport.halt_trading`` is a signal for a caller (SPEC §12's
Victors' Village) to act on, not an action taken here.

Public surface::

    from reconcile import FillRecord, Tolerance, reconcile
    from reconcile import ReconciliationReport, Discrepancy, DiscrepancyCategory
    from reconcile import reconcile_fills, compute_position, reconcile_positions

A clean statement reconciles silently — ``report.clean`` is True and
``report.discrepancies`` is empty. Any discrepancy, of any category, sets
``report.halt_trading`` True; there is no "warning" severity.
"""
from __future__ import annotations

from reconcile.fills import reconcile_fills
from reconcile.positions import compute_position, reconcile_positions
from reconcile.reconcile import reconcile
from reconcile.records import FillRecord, Side
from reconcile.report import Discrepancy, DiscrepancyCategory, ReconciliationReport
from reconcile.tolerance import Tolerance

__all__ = [
    "Discrepancy",
    "DiscrepancyCategory",
    "FillRecord",
    "ReconciliationReport",
    "Side",
    "Tolerance",
    "compute_position",
    "reconcile",
    "reconcile_fills",
    "reconcile_positions",
]
