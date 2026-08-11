"""Reconciliation: our internal fill/position record vs. a venue statement
(SPEC §12).

SPEC §12 requires an hourly internal-position vs. exchange-position check
where "any mismatch alerts and halts new orders." This package is that
check, generalized to also match fills one-by-one so a mismatch can be
attributed to a specific trade rather than only to a net drift in position.

Scope, per CLAUDE.md's worker-session boundary for this track: fill
matching (``reconcile.fills``), position matching (``reconcile.positions``),
the shared exact-arithmetic tolerance primitive (``reconcile.tolerance``),
the structured report (``reconcile.report``), and the durable record of every
run (``reconcile.runs``, ``reconcile.journal``, ``reconcile.halt``). This
package does not place orders, does not halt trading itself, and does not
read live venue credentials — it is a pure function over two already-obtained
record sets, plus an append-only record of what that function said;
``ReconciliationReport.halt_trading`` is a signal for a caller (SPEC §12's
Victors' Village) to act on, not an action taken here.

Public surface::

    from reconcile import FillRecord, Tolerance, reconcile
    from reconcile import ReconciliationReport, Discrepancy, DiscrepancyCategory
    from reconcile import reconcile_fills, compute_position, reconcile_positions
    from reconcile import ReconciliationJournal, ReconciliationRun, ReconciliationScope
    from reconcile import HaltStatus, RunCounts, RunTolerances

A clean statement reconciles silently — ``report.clean`` is True and
``report.discrepancies`` is empty. Any discrepancy, of any category, sets
``report.halt_trading`` True; there is no "warning" severity.

**Every run is recorded, clean ones included.** A verdict that exists only in
memory is a halt nobody can audit afterwards, and storing only the failures
makes silence ambiguous between "we checked and it matched" and "the check
never ran" — two facts that demand opposite responses.
``ReconciliationJournal`` writes each run into the same append-only,
hash-chained ledger the rest of the system uses, and ``HaltStatus`` answers
"are we halted, since when, and for what" without reading the history.
"""
from __future__ import annotations

from reconcile.errors import (
    DuplicateReconciliationRun,
    HaltIndexError,
    OutOfOrderReconciliationRun,
    ReconcileError,
    ReconciliationJournalError,
    ReconciliationRecordError,
)
from reconcile.fills import reconcile_fills
from reconcile.halt import HaltIndex, HaltStatus
from reconcile.journal import ReconciliationJournal
from reconcile.positions import compute_position, reconcile_positions
from reconcile.reconcile import reconcile
from reconcile.records import FillRecord, Side
from reconcile.report import Discrepancy, DiscrepancyCategory, ReconciliationReport
from reconcile.runs import (
    RECONCILIATION_RUN_KIND,
    ReconciliationRun,
    ReconciliationScope,
    RunCounts,
    RunTolerances,
)
from reconcile.tolerance import Tolerance

__all__ = [
    "RECONCILIATION_RUN_KIND",
    "Discrepancy",
    "DiscrepancyCategory",
    "DuplicateReconciliationRun",
    "FillRecord",
    "HaltIndex",
    "HaltIndexError",
    "HaltStatus",
    "OutOfOrderReconciliationRun",
    "ReconcileError",
    "ReconciliationJournal",
    "ReconciliationJournalError",
    "ReconciliationRecordError",
    "ReconciliationReport",
    "ReconciliationRun",
    "ReconciliationScope",
    "RunCounts",
    "RunTolerances",
    "Side",
    "Tolerance",
    "compute_position",
    "reconcile",
    "reconcile_fills",
    "reconcile_positions",
]
