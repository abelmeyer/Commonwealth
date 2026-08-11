"""Every way the reconciliation record refuses.

One base class so a caller can catch the package, specific subclasses so a
caller can tell "this record is malformed" from "this run was already
written". Nothing here is caught inside the package: a refusal means the
reconciliation record would otherwise have acquired a fact that is not true,
or would have lost one that is, and both of those reach the operator.

Note what is deliberately absent: there is no error meaning "trading is
halted". A halt is not an exception in this package — it is a recorded
fact with a timestamp and a reason, returned as data
(:class:`reconcile.halt.HaltStatus`) for a human and the allocator to act
on. SPEC §12 halts new orders; nothing in ``reconcile/`` places, blocks, or
releases an order.
"""
from __future__ import annotations


class ReconcileError(Exception):
    """Base class for every refusal in ``reconcile/``."""


class ReconciliationRecordError(ReconcileError):
    """A reconciliation run record is malformed, or disagrees with itself.

    The sharpest case: a stored record whose ``halt_trading`` flag does not
    match its own discrepancy list. That record was edited after it was
    written — SPEC §12 admits no discrepancy that does not halt — and the
    discrepancy list, not the flag, is what the reader is told to believe.
    """


class ReconciliationJournalError(ReconcileError):
    """The append-only run journal refused a write, or could not be read."""


class DuplicateReconciliationRun(ReconciliationJournalError):
    """A run with this ``run_id`` is already in the journal.

    ``run_id`` is content-addressed (scope, timestamp, counts, discrepancies),
    so a collision means the identical run is being written twice. A second
    copy is indistinguishable from a legitimate record once written and would
    double-count in any "how often did we reconcile" reading of the journal.
    A run is written once.
    """


class OutOfOrderReconciliationRun(ReconciliationJournalError):
    """A run timestamped before this scope's latest recorded run.

    Back-dating is the one edit that does not need to touch an existing
    record to rewrite history: slip a clean run in behind a dirty one and the
    halt appears to have been resolved before it was raised. The journal only
    moves forward per scope.
    """


class HaltIndexError(ReconcileError):
    """The halt index (the cheap "are we halted right now" view) could not be
    written or read.

    Never fatal to the record itself: the index is a cache of the journal and
    is rebuilt from it on demand. It is still raised rather than swallowed,
    because an operator whose halt light silently stopped updating is exactly
    the person this package exists to protect.
    """
