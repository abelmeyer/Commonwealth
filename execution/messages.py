"""The wire types: what goes into an adapter, and what comes back.

Everything here is a frozen dataclass carrying plain data. Nothing in this
module can reach a venue, and nothing in it holds a credential — see
``tests/execution/test_no_execution_capability.py``, which enforces both by
scanning the package and by proving the scan bites.

**Why ``ExecutionOrder`` wraps ``village.ProposedOrder`` instead of replacing
it.** The pre-trade gate is the authority on the fields it judges — id, pod,
instrument, side, quantity, limit price — and a parallel definition of those
fields is a place for the two to drift apart. So the six judged fields are
carried in exactly the shape the gate takes (:meth:`ExecutionOrder.as_proposed`
returns a real ``ProposedOrder``), and this class adds only what execution
needs on top: *when* the decision was made, and *how long* the order lives.

**Why the fields are not validated in ``__post_init__``.** Same reason
``village.orders`` gives: a constructor that raises moves the failure to
construction time, where an ``except`` in unrelated caller code can swallow it.
A malformed order should produce a *recorded rejection*, not a traceback. All
validation happens inside the gate and the adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from village.decision import Decision
from village.orders import ProposedOrder

# --------------------------------------------------------------- time in force

#: Immediate-or-cancel: take whatever displayed liquidity is marketable right
#: now, and let the rest expire. This is the ONLY time-in-force this package
#: supports, and the restriction is honesty rather than laziness — an order
#: that rests in the book has a queue position, and a queue position is a
#: modelling assumption (see ``arena.fills``, which offers an optimistic and a
#: conservative bound precisely because the truth is not knowable). An adapter
#: that quietly rested orders would be reporting a queue position it never
#: earned. Anything else is rejected with ``unsupported_time_in_force``.
IOC = "ioc"

SUPPORTED_TIME_IN_FORCE = (IOC,)

# ------------------------------------------------------------------- statuses

#: The order was never worked: the gate denied it, it was malformed, it
#: duplicated an id, the book was unavailable, or the outcome could not be
#: audited. No position ever moved.
REJECTED = "rejected"
#: Worked and fully filled.
FILLED = "filled"
#: Worked; some of it filled, the remainder expired (IOC).
PARTIALLY_FILLED = "partially_filled"
#: Worked; nothing was marketable, the whole order expired. Not a rejection —
#: the order was permitted and the market simply had nothing to give at the
#: price.
UNFILLED = "unfilled"

STATUSES = (REJECTED, FILLED, PARTIALLY_FILLED, UNFILLED)

# --------------------------------------------------------------- reject codes

#: The pre-trade gate said no. The gate's own codes travel in
#: ``OrderAck.gate_codes``; this package never paraphrases them.
GATE_DENIED = "gate_denied"
#: This order id has already been judged. Re-judging it is how a denial gets
#: quietly retried until it passes, so an id is burned the moment it is seen —
#: including when it is denied.
DUPLICATE_ORDER_ID = "duplicate_order_id"
UNSUPPORTED_TIME_IN_FORCE = "unsupported_time_in_force"
#: No book for the instrument at the decision time, or the book source failed.
BOOK_UNAVAILABLE = "book_unavailable"
#: The simulator returned something that is not a usable fill (negative size,
#: non-finite price, more filled than requested).
MALFORMED_SIMULATION = "malformed_simulation"
#: The optional fee model raised, or returned a negative/non-finite fee.
FEE_MODEL_FAILED = "fee_model_failed"
#: The outcome could not be written to the audit ledger. Position state is not
#: updated in this case: an unauditable fill is not a fill.
AUDIT_UNAVAILABLE = "audit_unavailable"
#: A bug in this package. Reported, recorded, and always a rejection.
INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True)
class ExecutionOrder:
    """An order handed to an adapter. Inert until an adapter judges it.

    ``decision_ts`` is the two-timestamp rule applied to execution: it is the
    ``known_ts`` cutoff the book is reconstructed at, so a simulated fill can
    only ever consume liquidity that had already arrived when the strategy
    decided. Passing a later ``decision_ts`` than the strategy actually had is
    the lookahead bug this field exists to make explicit and auditable.

    ``limit_price`` is a price cap (buy) or floor (sell) on the fill, and it is
    also what the gate values the order at for its notional limits. A market
    order still needs a price for that valuation, which is why the field is
    required rather than optional: there is no honest way to check a notional
    limit against an unpriced order, and "unknown notional" must not read as
    "small notional".
    """

    order_id: str
    pod_id: str
    instrument: str
    side: str
    quantity: float
    limit_price: float
    decision_ts: datetime
    time_in_force: str = IOC
    #: Free-form provenance (tribute id, signal name, run id). Written to the
    #: audit ledger verbatim. Never interpreted by this package.
    tags: "Tuple[str, ...]" = ()

    def as_proposed(self) -> ProposedOrder:
        """The gate's view of this order — its type, not a copy of its shape."""
        return ProposedOrder(
            order_id=self.order_id,
            pod_id=self.pod_id,
            instrument=self.instrument,
            side=self.side,
            quantity=self.quantity,
            limit_price=self.limit_price,
        )


@dataclass(frozen=True)
class Fill:
    """One simulated execution against one order.

    ``price`` is the size-weighted average price actually paid across every
    level the walk consumed — not the touch, and not the mid. ``mid`` is the
    reference the walk started from, so ``slippage_bps`` is reconstructible
    and signed so that **positive means cost**, matching ``costs.taker``.

    ``fee`` is zero and ``fees_modelled`` is False unless the adapter was given
    a fee model. The flag is carried in the data rather than stated in a
    docstring because a fill with no fee is a *flattering* fill, and the
    downstream reader of an attribution table needs to see that on the row.
    """

    order_id: str
    pod_id: str
    instrument: str
    side: str
    quantity: float
    price: float
    notional: float
    mid: "Optional[float]"
    slippage_bps: "Optional[float]"
    levels_walked: int
    worst_price: "Optional[float]"
    filled_at: str
    fee: float = 0.0
    fees_modelled: bool = False
    venue: str = ""

    def as_record(self) -> "Dict[str, Any]":
        """The audit-ledger payload. Plain JSON types only."""
        return {
            "kind": "execution_fill",
            "venue": self.venue,
            "filled_at": self.filled_at,
            "order_id": self.order_id,
            "pod_id": self.pod_id,
            "instrument": self.instrument,
            "side": self.side,
            "quantity": self.quantity,
            "price": self.price,
            "notional": self.notional,
            "mid": self.mid,
            "slippage_bps": self.slippage_bps,
            "levels_walked": self.levels_walked,
            "worst_price": self.worst_price,
            "fee": self.fee,
            "fees_modelled": self.fees_modelled,
        }


@dataclass(frozen=True)
class OrderAck:
    """What an adapter returns for one order. Always terminal under IOC.

    ``accepted`` is derived from ``status``, not stored, for the same reason
    ``village.decision.Decision.allowed`` is derived: there is no field
    initialised to True that a refactor could strand.
    """

    order_id: str
    pod_id: str
    instrument: str
    status: str
    requested_quantity: float
    filled_quantity: float
    unfilled_quantity: float
    acknowledged_at: str
    average_price: "Optional[float]" = None
    fills: "Tuple[Fill, ...]" = ()
    reject_code: str = ""
    reason: str = ""
    gate_codes: "Tuple[str, ...]" = ()
    gate_ledger_seq: "Optional[int]" = None
    ledger_seq: "Optional[int]" = None
    venue: str = ""

    @property
    def accepted(self) -> bool:
        """True when the order was permitted and worked, filled or not."""
        return self.status != REJECTED

    @property
    def rejected(self) -> bool:
        return self.status == REJECTED

    @property
    def terminal(self) -> bool:
        """Always True. Nothing rests: IOC is the only supported time-in-force,
        so every acknowledgement is the last word on its order."""
        return True

    @property
    def fees(self) -> float:
        return sum(fill.fee for fill in self.fills)

    def as_record(self) -> "Dict[str, Any]":
        """The audit-ledger payload. Plain JSON types only."""
        return {
            "kind": "execution_order",
            "venue": self.venue,
            "acknowledged_at": self.acknowledged_at,
            "order_id": self.order_id,
            "pod_id": self.pod_id,
            "instrument": self.instrument,
            "status": self.status,
            "accepted": self.accepted,
            "requested_quantity": _jsonable(self.requested_quantity),
            "filled_quantity": _jsonable(self.filled_quantity),
            "unfilled_quantity": _jsonable(self.unfilled_quantity),
            "average_price": _jsonable(self.average_price),
            "reject_code": self.reject_code,
            "reason": self.reason,
            "gate_codes": list(self.gate_codes),
            "gate_ledger_seq": self.gate_ledger_seq,
            "fill_count": len(self.fills),
        }


@dataclass(frozen=True)
class CancelAck:
    """The answer to a cancellation request.

    Under IOC there is never anything resting to cancel, so this is always a
    refusal with a stated reason. It exists because the protocol a live adapter
    will implement needs it, and because "the paper adapter silently pretends
    to cancel" is a worse answer than "nothing was resting".
    """

    order_id: str
    cancelled: bool
    reason: str


def gate_summary(decision: Decision) -> "Tuple[Tuple[str, ...], str]":
    """The gate's codes and reason, passed through without paraphrase.

    Rewording a denial is how a denial gets softened. The adapter reports the
    gate's own words.
    """
    return tuple(decision.codes), decision.reason


def _jsonable(value: Any) -> Any:
    """NaN and ±inf become their repr so a malformed order stays writable.

    The audit ledger refuses non-JSON floats (``allow_nan=False``), and a
    malformed order is precisely the record most worth keeping.
    """
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return repr(value)
        return value
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    return repr(value)
