"""D2 paper execution adapter — a STUB (SPEC §4 ``District.execute()``).

CLAUDE.md hard safety invariant: "NEVER set any live-trading flag to true,
add real exchange credentials, or modify risk.yaml limits without an explicit
human instruction." This module holds to that structurally, not by
convention: it accepts NO credentials of any kind, makes NO network calls,
and its one order-facing method always raises rather than accepting or
placing an order. Wiring a real Alpaca paper-API client (``alpaca-py`` or
similar, paper-only key, trading-scoped, withdrawals N/A on paper) is
explicitly future work — SPEC §4 calls out "paper execute adapter stub"
because D2 is "Never live in v1," so a stub is the complete, correct
deliverable for this track, not a placeholder for something this track
should have finished.

``tests/districts/test_execute.py`` proves the no-network, no-credentials,
no-order-placement invariants with a source scan, the same technique
``mission_control`` uses to prove its own read-only invariant
(docs/parallel-tracks.md Track L/I).
"""
from __future__ import annotations

from ..protocol import Instrument

PAPER_STUB = "paper_stub"


class PaperExecutionAdapter:
    """``districts.protocol.ExecutionAdapter`` stub for District 2.

    ``mode`` is ``"paper_stub"`` — deliberately distinct from a future
    ``"paper"`` (actually wired to Alpaca's paper API) or ``"live"``, so a
    caller can tell at a glance that no order this adapter "submits" ever
    reaches anywhere.
    """

    mode = PAPER_STUB

    def submit_order(
        self, instrument: Instrument, side: str, size: float, order_type: str = "market"
    ) -> "object":
        """Always raises. No order is ever placed by this adapter.

        Wiring District 2 to Alpaca's paper API is future work (SPEC §4);
        when it lands, it is a *different* adapter (``mode="paper"``) with
        its own credential handling (trading-scoped paper key from ``.env``
        only, per CLAUDE.md) — not a change to this stub's behavior.
        """
        raise NotImplementedError(
            "PaperExecutionAdapter is a stub (SPEC §4, District 2 'Never live "
            "in v1'): it accepts no credentials and places no orders. Real "
            "Alpaca paper-API wiring is a future, separate adapter."
        )
