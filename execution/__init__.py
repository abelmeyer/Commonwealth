"""``execution/`` — the adapter boundary, and the one adapter that exists.

SPEC §12's Victors' Village has two halves. ``village/`` is the defensive one:
it judges orders and writes the judgement down, and it is structurally unable
to send anything. This package is the half that *acts* on a permission — and
the only implementation in it is a PAPER adapter that acts on it against a
recorded or synthetic order book.

**The live adapter is not here and is not this track's work.** It requires
explicit operator approval that does not exist (CLAUDE.md hard safety
invariants: no live-trading flag, no exchange credentials, no risk-limit edits
without an instruction recorded in DECISIONS.md). Nothing in this package is a
partially-built live path: there is no credential field, no connection method,
no environment lookup and no live flag to flip. A future live adapter will have
to *add* those things under review rather than fill in blanks this package left
for it.

What is here:

* :class:`~execution.protocol.ExecutionAdapter` — the contract, and a careful
  account of what it deliberately omits.
* :class:`~execution.paper.PaperExecutionAdapter` — gate-first simulated
  execution, positions tracked, everything audited.
* :class:`~execution.books.BookSource` and
  :class:`~execution.books.RecordedBookSource` — liquidity from recorded L2 or
  a synthetic ladder, both ending in the *same* ``costs.taker`` walk.
* :class:`~execution.positions.PositionBook` — position accounting delegated to
  ``arena.portfolio``, so a fill means the same thing live as in a backtest
  (D-005), and readable by the gate as a ``village`` position source.

The invariant that ties it together: **every order goes through the pre-trade
gate first, and a denial is final.** Denied orders never reach the book, never
move a position, and cannot be resubmitted under the same id.
"""
from __future__ import annotations

from execution.books import (
    BookSource,
    RecordedBookSource,
    SimulatedFill,
    synthetic_book_frame,
    synthetic_book_source,
)
from execution.errors import BookUnavailable, ExecutionError, PositionBookError
from execution.messages import (
    AUDIT_UNAVAILABLE,
    BOOK_UNAVAILABLE,
    DUPLICATE_ORDER_ID,
    FEE_MODEL_FAILED,
    FILLED,
    GATE_DENIED,
    INTERNAL_ERROR,
    IOC,
    MALFORMED_SIMULATION,
    PARTIALLY_FILLED,
    REJECTED,
    STATUSES,
    SUPPORTED_TIME_IN_FORCE,
    UNFILLED,
    UNSUPPORTED_TIME_IN_FORCE,
    CancelAck,
    ExecutionOrder,
    Fill,
    OrderAck,
)
from execution.paper import PAPER_VENUE, PaperExecutionAdapter
from execution.positions import PositionBook
from execution.protocol import ExecutionAdapter

__all__ = [
    "AUDIT_UNAVAILABLE",
    "BOOK_UNAVAILABLE",
    "BookSource",
    "BookUnavailable",
    "CancelAck",
    "DUPLICATE_ORDER_ID",
    "ExecutionAdapter",
    "ExecutionError",
    "ExecutionOrder",
    "FEE_MODEL_FAILED",
    "FILLED",
    "Fill",
    "GATE_DENIED",
    "INTERNAL_ERROR",
    "IOC",
    "MALFORMED_SIMULATION",
    "OrderAck",
    "PAPER_VENUE",
    "PARTIALLY_FILLED",
    "PaperExecutionAdapter",
    "PositionBook",
    "PositionBookError",
    "REJECTED",
    "RecordedBookSource",
    "STATUSES",
    "SUPPORTED_TIME_IN_FORCE",
    "SimulatedFill",
    "UNFILLED",
    "UNSUPPORTED_TIME_IN_FORCE",
    "synthetic_book_frame",
    "synthetic_book_source",
]
