"""The PAPER adapter: orders in, simulated fills out, nothing leaves the box.

What it does, in one line each:

* takes an :class:`~execution.messages.ExecutionOrder`,
* puts it through the Victors' Village pre-trade gate **first**, always,
* if allowed, walks the book at the order's ``decision_ts`` for the marketable
  portion (``costs.taker``, displayed liquidity only),
* writes the fill and the outcome to the append-only audit ledger,
* and only then moves the position book.

What it cannot do: reach a network, hold a credential, set a live flag, or be
persuaded to skip the gate. Those are not policies, they are absences, and
``tests/execution/test_no_execution_capability.py`` is what makes them
checkable rather than claimed.

Six properties worth attacking, since asserting safety is easy and building it
is not:

1. **The gate is not optional and not first-among-equals — it is first.** The
   book is never *walked* before the gate has allowed the order, so a denied
   order has no simulated fill anywhere, not even a discarded one. The
   tripwire book source in the tests fails the suite if that changes.

   The honest boundary, stated here rather than left for a reader to discover:
   mid prices *are* read before the gate (:meth:`_refresh_marks`). They have
   to be — the gate's gross/net/position-notional checks cannot be computed
   against a book with no valuation, and a gate that cannot compute its checks
   denies, which would make every order fail for the wrong reason. Marking is
   read-only and carries no order semantics; working the order is what waits.

2. **A denial is final.** The order id is burned at judgement time — denial
   included — so resubmitting it is a ``duplicate_order_id`` rejection rather
   than a second bite at the gate. Without that, a caller that retries on
   denial is a loop that terminates whenever the limits happen to move, which
   is precisely the moment you least want it to.

3. **The limit price is a hard cap, and that is a gate-integrity property, not
   a convenience.** The gate values the order's notional at ``limit_price``;
   if the walk could fill above it, the executed notional would exceed the
   notional the gate approved, and the account limit would have been checked
   against a number that never happened. So every order here is a marketable
   limit order, and a fill whose VWAP breaches its own cap is rejected as a
   malformed simulation even though the book source produced it.

4. **Audit before commit.** The fill and the outcome are written to the ledger
   *before* the position book moves. If the ledger is unavailable the order is
   rejected with ``audit_unavailable`` and nothing changed — an unauditable
   fill is not a fill (SPEC §12, D-030 primitive 4).

5. **``submit`` never raises.** Same reasoning as ``village.gate.evaluate``:
   there must be nothing here for a ``try/except`` caller to catch and read as
   "no objection". A bug in this file is a recorded rejection.

6. **Unfilled size is reported, never assumed away.** IOC means the remainder
   expires. It does not rest, because a resting order has a queue position and
   a queue position is an assumption (``arena.fills`` exists to bound exactly
   that uncertainty, and it takes two models to do it honestly).

Known and deliberate omissions, stated here rather than discovered later:

* **No fees unless a fee model is supplied.** With none, ``Fill.fee`` is 0.0
  and ``Fill.fees_modelled`` is False — the flag rides on the data because a
  zero-fee fill is a flattering fill and the reader of an attribution table
  needs to see that on the row, not in a docstring. ``costs.fees`` is the
  natural thing to pass.
* **No market impact.** The walk consumes the book as recorded and does not
  model the book's reaction to our own order; ``costs.impact`` prices that
  separately (SPEC §6).
* **No latency.** The order is judged and worked at ``decision_ts``. A real
  venue would see it later, and later is worse. ``arena.latency`` models this
  for research; wiring it here is a follow-up, and until it exists these fills
  are optimistic by exactly one round trip.
* **No partial-fill sequencing.** One order produces at most one
  :class:`~execution.messages.Fill`, aggregating the levels the walk consumed
  (``levels_walked`` and ``worst_price`` keep the provenance). A real venue
  would report the pieces; the aggregate has the same economics and none of
  the false precision about arrival order.
"""
from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Set, Tuple

from execution.books import BookSource
from execution.errors import BookUnavailable
from execution.messages import (
    AUDIT_UNAVAILABLE,
    BOOK_UNAVAILABLE,
    DUPLICATE_ORDER_ID,
    FEE_MODEL_FAILED,
    FILLED,
    GATE_DENIED,
    INTERNAL_ERROR,
    MALFORMED_SIMULATION,
    PARTIALLY_FILLED,
    REJECTED,
    SUPPORTED_TIME_IN_FORCE,
    UNFILLED,
    UNSUPPORTED_TIME_IN_FORCE,
    CancelAck,
    ExecutionOrder,
    Fill,
    OrderAck,
    gate_summary,
)
from execution.positions import PositionBook
from village.gate import PreTradeGate
from village.ledger import AuditLedger

PAPER_VENUE = "paper"

#: Relative tolerance for the arithmetic sanity checks on a simulated fill.
#: Tight enough that a real breach of the price cap is caught, loose enough
#: that float summation across book levels is not mistaken for one.
_TOLERANCE = 1e-9

#: ``(instrument, side, quantity, price) -> fee``. Must be finite and >= 0; a
#: fee model that returns a rebate is not supported, because a negative cost is
#: the one direction RULES §3 forbids a cost assumption from moving in without
#: a dated amendment.
FeeModel = Callable[[str, str, float, float], float]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_str(value: object) -> str:
    try:
        return str(value)
    except Exception:  # noqa: BLE001 - a __str__ that raises is still an order id
        return "<unprintable>"


class PaperExecutionAdapter:
    """Simulated execution against recorded or synthetic books.

    ``__slots__`` is a safety mechanism here, not a memory optimisation: it
    makes the class *structurally* unable to acquire an attribute it was not
    declared with, so ``adapter.api_key = ...`` raises ``AttributeError``
    rather than quietly succeeding. Combined with the absence of any
    credential-shaped constructor parameter, there is no place in this object
    for a key to live — which is a stronger claim than "we do not use one".
    """

    __slots__ = (
        "_gate",
        "_book",
        "_positions",
        "_ledger",
        "_fee_model",
        "_venue",
        "_clock",
        "_judged",
        "_fills",
    )

    def __init__(
        self,
        gate: PreTradeGate,
        book: BookSource,
        positions: PositionBook,
        ledger: AuditLedger,
        *,
        fee_model: "Optional[FeeModel]" = None,
        venue: str = PAPER_VENUE,
        clock: "Optional[Callable[[], datetime]]" = None,
    ) -> None:
        """Every collaborator is required. None of them has a default.

        A gate defaulting to ``None`` would make an ungated adapter one
        forgotten argument away, and "the caller usually passes one" is not a
        safety property. The ledger is required for the same reason: an adapter
        that can be constructed without an audit trail will eventually be.
        """
        if gate is None:
            raise ValueError("a PreTradeGate is required; there is no ungated mode")
        if book is None:
            raise ValueError("a BookSource is required")
        if positions is None:
            raise ValueError("a PositionBook is required")
        if ledger is None:
            raise ValueError("an AuditLedger is required; SPEC §12 primitive 4 is not optional")
        self._gate = gate
        self._book = book
        self._positions = positions
        self._ledger = ledger
        self._fee_model = fee_model
        self._venue = venue
        self._clock = clock or _utcnow
        self._judged: "Set[str]" = set()
        self._fills: "List[Fill]" = []

    # ------------------------------------------------------------- public API

    @property
    def venue(self) -> str:
        return self._venue

    @property
    def position_book(self) -> PositionBook:
        """The book this adapter moves — the very object it was constructed with.

        By identity, so a caller holding a :class:`~execution.positions.PositionBook`
        can assert ``adapter.position_book is my_book`` and know there is one
        accounting path rather than two. That assertion is the whole reason
        this accessor exists (``bench.shadow._require_shared_state``), and it
        is deliberately the *caller* who performs the ``is`` check: an
        ``adapter.shares_book(x)`` predicate would move the proof inside the
        object being questioned.

        No capability is widened by exposing it. The book is a required
        constructor argument, so anyone who could obtain an adapter already
        held it, and every route that *changes* the book still runs through
        :meth:`submit` and therefore through the gate.
        """
        return self._positions

    def submit(self, order: ExecutionOrder) -> OrderAck:
        """Judge and work one order. Never raises; never allows on error."""
        order_id = _safe_str(getattr(order, "order_id", ""))
        pod_id = _safe_str(getattr(order, "pod_id", ""))
        instrument = _safe_str(getattr(order, "instrument", ""))
        try:
            return self._submit(order, order_id, pod_id, instrument)
        except Exception as exc:  # noqa: BLE001 - the whole point is to catch everything
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=_requested_quantity(order),
                code=INTERNAL_ERROR,
                reason=f"{exc.__class__.__name__}: {exc}",
            )

    def cancel(self, order_id: str) -> CancelAck:
        """Always a refusal, with the reason stated.

        Nothing rests under IOC, so there is never an order to pull. Returning
        ``cancelled=True`` would be a lie that a live adapter's caller could
        write code against and then be surprised by.
        """
        return CancelAck(
            order_id=_safe_str(order_id),
            cancelled=False,
            reason=(
                "nothing rests: this adapter supports immediate-or-cancel only, "
                "so every acknowledgement is already terminal"
            ),
        )

    def positions(self) -> "Dict[str, float]":
        return self._positions.positions()

    def fills(self) -> "Tuple[Fill, ...]":
        return tuple(self._fills)

    @property
    def realized_pnl(self) -> float:
        """Realized P&L net of fees, since the position book's last day reset."""
        return self._positions.realized_pnl

    @property
    def fees_paid(self) -> float:
        return self._positions.fees_paid

    # -------------------------------------------------------------- internals

    def _submit(
        self,
        order: ExecutionOrder,
        order_id: str,
        pod_id: str,
        instrument: str,
    ) -> OrderAck:
        requested = _requested_quantity(order)

        if order_id in self._judged:
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=DUPLICATE_ORDER_ID,
                reason=(
                    "this order id has already been judged; re-judging a decided "
                    "order is how a denial becomes a retry"
                ),
            )
        # Burned before anything else can fail, denial included. An id that
        # reached the gate is spent whatever the gate said.
        self._judged.add(order_id)

        tif = getattr(order, "time_in_force", None)
        if tif not in SUPPORTED_TIME_IN_FORCE:
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=UNSUPPORTED_TIME_IN_FORCE,
                reason=(
                    f"time_in_force={tif!r} is not supported; this adapter "
                    f"simulates {SUPPORTED_TIME_IN_FORCE} only, because a resting "
                    "order implies a queue position it has not modelled"
                ),
            )

        self._refresh_marks(order, instrument)

        # ---- the gate, before the market. Nothing below runs on a denial.
        decision = self._gate.evaluate(order.as_proposed())
        if not decision.allowed:
            codes, reason = gate_summary(decision)
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=GATE_DENIED,
                reason=reason,
                gate_codes=codes,
                gate_ledger_seq=decision.ledger_seq,
            )

        try:
            sim = self._book.marketable_fill(
                instrument,
                order.side,
                requested,
                order.decision_ts,
                # The cap. See property 3 in the module docstring: the gate
                # approved a notional computed at this price, so the fill must
                # not be allowed to exceed it.
                limit_price=order.limit_price,
            )
        except BookUnavailable as exc:
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=BOOK_UNAVAILABLE,
                reason=str(exc),
                gate_codes=(),
                gate_ledger_seq=decision.ledger_seq,
            )
        except Exception as exc:  # noqa: BLE001 - a broken book source denies too
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=BOOK_UNAVAILABLE,
                reason=f"book source failed: {exc.__class__.__name__}: {exc}",
                gate_ledger_seq=decision.ledger_seq,
            )

        problem = _simulation_problem(sim, order, requested)
        if problem:
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=MALFORMED_SIMULATION,
                reason=problem,
                gate_ledger_seq=decision.ledger_seq,
            )

        filled = float(sim.filled_size)
        if filled <= 0:
            ack = OrderAck(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                status=UNFILLED,
                requested_quantity=requested,
                filled_quantity=0.0,
                unfilled_quantity=requested,
                acknowledged_at=self._now(),
                reason=(
                    "permitted, but no displayed liquidity was marketable at or "
                    "better than the limit price"
                ),
                gate_ledger_seq=decision.ledger_seq,
                venue=self._venue,
            )
            return self._record_outcome(ack, fill=None)

        fee, fee_error = self._fee_for(instrument, order.side, filled, float(sim.vwap))
        if fee_error:
            return self._reject(
                order_id=order_id,
                pod_id=pod_id,
                instrument=instrument,
                requested=requested,
                code=FEE_MODEL_FAILED,
                reason=fee_error,
                gate_ledger_seq=decision.ledger_seq,
            )

        fill = Fill(
            order_id=order_id,
            pod_id=pod_id,
            instrument=instrument,
            side=order.side,
            quantity=filled,
            price=float(sim.vwap),
            notional=filled * float(sim.vwap),
            mid=sim.mid,
            slippage_bps=sim.slippage_bps,
            levels_walked=sim.levels_walked,
            worst_price=sim.worst_price,
            filled_at=_safe_str(order.decision_ts),
            fee=fee,
            fees_modelled=self._fee_model is not None,
            venue=self._venue,
        )
        unfilled = max(0.0, requested - filled)
        ack = OrderAck(
            order_id=order_id,
            pod_id=pod_id,
            instrument=instrument,
            status=FILLED if unfilled <= requested * _TOLERANCE else PARTIALLY_FILLED,
            requested_quantity=requested,
            filled_quantity=filled,
            unfilled_quantity=unfilled,
            acknowledged_at=self._now(),
            average_price=float(sim.vwap),
            fills=(fill,),
            gate_ledger_seq=decision.ledger_seq,
            venue=self._venue,
        )
        return self._record_outcome(ack, fill=fill)

    # ------------------------------------------------------------------ marks

    def _refresh_marks(self, order: ExecutionOrder, instrument: str) -> None:
        """Re-mark every held instrument, plus the one being traded, at the
        order's own ``decision_ts``.

        A mark the book cannot supply is *omitted*, not guessed: the gate then
        denies with ``position_data_unusable`` rather than valuing a position
        at a price nobody published. Stamping the snapshot with ``decision_ts``
        also means the gate's staleness kill is measuring the right thing — the
        age of the information the order was decided on.
        """
        marks: "Dict[str, float]" = {}
        wanted = set(self._positions.positions())
        wanted.add(instrument)
        for name in wanted:
            try:
                mid = self._book.mid(name, order.decision_ts)
            except Exception:  # noqa: BLE001 - an unmarkable instrument denies
                continue
            if mid is not None and isinstance(mid, (int, float)) and math.isfinite(mid) and mid > 0:
                marks[name] = float(mid)
        self._positions.refresh_marks(marks, as_of=order.decision_ts)

    # -------------------------------------------------------------------- fee

    def _fee_for(
        self, instrument: str, side: str, quantity: float, price: float
    ) -> "Tuple[float, str]":
        if self._fee_model is None:
            return 0.0, ""
        try:
            fee = self._fee_model(instrument, side, quantity, price)
        except Exception as exc:  # noqa: BLE001
            return 0.0, f"fee model raised: {exc.__class__.__name__}: {exc}"
        if not isinstance(fee, (int, float)) or not math.isfinite(fee):
            return 0.0, f"fee model returned a non-finite fee: {fee!r}"
        if fee < 0:
            return 0.0, (
                f"fee model returned a rebate ({fee!r}); a negative cost needs a "
                "dated RULES §3 amendment, not a code path"
            )
        return float(fee), ""

    # ------------------------------------------------------- audit and commit

    def _record_outcome(self, ack: OrderAck, fill: "Optional[Fill]") -> OrderAck:
        """Write the fill and the outcome, then move the book. In that order.

        If the ledger refuses, the order becomes an ``audit_unavailable``
        rejection and the position book is untouched — so there is no state in
        this process that the audit trail does not know about.
        """
        try:
            if fill is not None:
                self._ledger.append(fill.as_record())
            entry = self._ledger.append(ack.as_record())
        except Exception as exc:  # noqa: BLE001 - LedgerError and anything else alike
            return self._reject(
                order_id=ack.order_id,
                pod_id=ack.pod_id,
                instrument=ack.instrument,
                requested=ack.requested_quantity,
                code=AUDIT_UNAVAILABLE,
                reason=(
                    "outcome could not be recorded, so it did not happen: "
                    f"{exc.__class__.__name__}: {exc}"
                ),
                gate_ledger_seq=ack.gate_ledger_seq,
            )

        if fill is not None:
            self._positions.apply_fill(
                instrument=fill.instrument,
                side=fill.side,
                quantity=fill.quantity,
                price=fill.price,
                mid=fill.mid,
                fee=fill.fee,
                known_ts=None,
            )
            self._fills.append(fill)
        return replace(ack, ledger_seq=entry.seq)

    def _reject(
        self,
        *,
        order_id: str,
        pod_id: str,
        instrument: str,
        requested: float,
        code: str,
        reason: str,
        gate_codes: "Tuple[str, ...]" = (),
        gate_ledger_seq: "Optional[int]" = None,
    ) -> OrderAck:
        """Build the rejection and record it on a best-effort basis.

        Best-effort is right here and only here: the rejection stands whether
        or not it can be written down. A ledger failure must never be able to
        turn a rejection into anything else.
        """
        ack = OrderAck(
            order_id=order_id,
            pod_id=pod_id,
            instrument=instrument,
            status=REJECTED,
            requested_quantity=requested,
            filled_quantity=0.0,
            unfilled_quantity=requested,
            acknowledged_at=self._now(),
            reject_code=code,
            reason=reason,
            gate_codes=gate_codes,
            gate_ledger_seq=gate_ledger_seq,
            venue=self._venue,
        )
        try:
            entry = self._ledger.append(ack.as_record())
        except Exception:  # noqa: BLE001 - the rejection stands regardless
            return ack
        return replace(ack, ledger_seq=entry.seq)

    def _now(self) -> str:
        try:
            return self._clock().isoformat()
        except Exception:  # noqa: BLE001 - a broken clock is not a reason to trade
            return ""


def _requested_quantity(order: ExecutionOrder) -> float:
    quantity = getattr(order, "quantity", float("nan"))
    try:
        return float(quantity)
    except (TypeError, ValueError):
        return float("nan")


def _simulation_problem(sim, order: ExecutionOrder, requested: float) -> str:
    """Arithmetic the book source must satisfy, checked independently of it.

    A book source is a collaborator, and a collaborator that returns nonsense
    should not be able to make it into the position book. These checks are the
    reason a lying source (one that fills more than was asked, or above the
    cap) produces a recorded rejection rather than a corrupt position.
    """
    filled = getattr(sim, "filled_size", None)
    if not isinstance(filled, (int, float)) or not math.isfinite(filled) or filled < 0:
        return f"filled_size is not a usable quantity: {filled!r}"
    if filled > requested * (1.0 + _TOLERANCE):
        return f"filled_size {filled!r} exceeds the requested quantity {requested!r}"
    if filled <= 0:
        return ""

    vwap = getattr(sim, "vwap", None)
    if not isinstance(vwap, (int, float)) or not math.isfinite(vwap) or vwap <= 0:
        return f"a non-zero fill has no usable price: vwap={vwap!r}"

    cap = order.limit_price
    if isinstance(cap, (int, float)) and math.isfinite(cap) and cap > 0:
        if order.side == "buy" and vwap > cap * (1.0 + _TOLERANCE):
            return (
                f"fill VWAP {vwap!r} is above the limit price {cap!r}: the gate "
                "approved a notional this fill would exceed"
            )
        if order.side == "sell" and vwap < cap * (1.0 - _TOLERANCE):
            return (
                f"fill VWAP {vwap!r} is below the limit price {cap!r}: the gate "
                "approved a notional this fill would exceed"
            )
    return ""
