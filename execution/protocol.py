"""The ``ExecutionAdapter`` contract, and what it deliberately does not contain.

An adapter is the boundary between "we decided to trade" and "something
happened". SPEC §12 puts the live one behind a broker integration; this
package's only implementation is the PAPER one, and the live adapter is
explicitly **not** in this track — it needs operator approval that does not
exist, and building it "ready to switch on" is how a live flag ends up one
boolean away from true.

## The contract

``submit`` — judge one order and return an acknowledgement. Never raises.
``cancel`` — ask for a resting order to be pulled.
``positions`` — the current signed book.
``fills`` — every fill this adapter has produced, in order.
``venue`` — a label for the audit ledger.

## What is NOT in the contract, and why

There is **no** ``connect``, ``authenticate``, ``set_credentials``,
``api_key``, or ``enable_live``. Not "unimplemented" — absent. A protocol that
declares ``connect()`` is a protocol that says every adapter has a connection,
and the first thing a future live adapter would do is fill in the blank the
interface left for it. Whatever a live adapter eventually needs to hold, it
should have to *add* to this contract under review, not inherit from it by
default.

The credential-shaped absence is enforced, not merely intended:
``tests/execution/test_no_execution_capability.py`` scans every class in this
package for a field, constructor parameter, or attribute whose name reads as a
credential, scans the source for environment-variable access, and proves both
scans bite by planting a violation in a throwaway copy of the source.

## The one behavioural clause

**Every order passes the pre-trade gate first, and a denial is final.** Final
means three specific things, each of which a test pins:

1. A denied order never reaches the book — the market is not even *consulted*,
   so a denial cannot be a fill that was simulated and then discarded.
2. No position, P&L or fill state changes on a denial.
3. The order id is burned at judgement time, denial included. Resubmitting it
   is rejected as a duplicate rather than re-judged, because re-judging is how
   a denial becomes a retry loop that ends when the limits happen to move.

There is no parameter, flag, keyword or method on any adapter in this package
that skips the gate.
"""
from __future__ import annotations

from typing import Dict, Tuple

from execution.messages import CancelAck, ExecutionOrder, Fill, OrderAck

try:  # pragma: no cover - typing shim; py3.9 has Protocol in typing
    from typing import Protocol, runtime_checkable
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol, runtime_checkable  # type: ignore


@runtime_checkable
class ExecutionAdapter(Protocol):
    """What a strategy is allowed to ask of an execution venue."""

    @property
    def venue(self) -> str:  # pragma: no cover - protocol
        """A label for the audit ledger, e.g. ``paper``. Never a credential."""
        ...

    def submit(self, order: ExecutionOrder) -> OrderAck:  # pragma: no cover - protocol
        """Judge and work one order.

        Must not raise. Every failure — a denial, a broken book, a bug — comes
        back as a rejected :class:`~execution.messages.OrderAck`, so that a
        caller cannot read a swallowed exception as an absence of objection.
        """
        ...

    def cancel(self, order_id: str) -> CancelAck:  # pragma: no cover - protocol
        """Ask for a resting order to be pulled. Must not raise."""
        ...

    def positions(self) -> "Dict[str, float]":  # pragma: no cover - protocol
        """Signed units held per instrument; flat instruments omitted."""
        ...

    def fills(self) -> "Tuple[Fill, ...]":  # pragma: no cover - protocol
        """Every fill produced so far, oldest first."""
        ...
