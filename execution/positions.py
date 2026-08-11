"""The position book: what we hold, what it cost, and what the gate reads.

**This module does not implement position accounting.** It delegates to
``arena.portfolio.Portfolio`` — the same weighted-average-entry, realize-on-
reduce-or-flip ledger every Arena backtest is scored with. That is deliberate
and it is the point of D-005: research and live are only comparable if a fill
means the same thing to both, and the surest way to guarantee that is for there
to be one implementation of "what a fill does to a position". A second copy
here would be a place for the paper P&L and the backtest P&L to disagree
silently, which is exactly the gap the attribution table exists to close
(SPEC §12).

**It also implements ``village.orders.PositionSource``**, so the pre-trade gate
checks its limits against the adapter's own book rather than against a number
somebody passed in. The loop closes: fills move the book, the book is what the
gate sees, and the gate is what permits the next fill.

Three refusals worth stating, because each is a place where a convenient
default would be a silent lie:

* **An unmarked instrument is omitted, not marked at cost.** The gate needs a
  mark for every held instrument to compute exposure; a missing one makes it
  deny with ``position_data_unusable``. Substituting the last fill price would
  turn "we cannot value this" into a number, and a stale number understates
  exposure precisely when the feed is broken.
* **A snapshot for another pod is refused.** The gate asks by ``pod_id``;
  answering with a different pod's book would authorise an order against
  limits it was never checked against.
* **Fees make the day's loss bigger, never smaller.** ``realized_pnl_today``
  is realized P&L *net of fees paid*, so the gate's daily-loss check trips
  earlier with fees than without. The conservative direction is the only one
  RULES §3 permits a cost assumption to move in.
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime
from typing import Dict, Mapping, Optional

import pandas as pd

from arena.orders import Fill as ArenaFill
from arena.orders import Side
from arena.portfolio import Portfolio
from execution.errors import PositionBookError
from village.orders import PortfolioSnapshot

_arena_fill_ids = itertools.count(1)


class PositionBook:
    """One pod's simulated book: positions, average cost, realized P&L, marks.

    Not thread-safe, and deliberately not made so: one adapter, one book, one
    caller. A lock here would invite the belief that two threads submitting
    against one gate is a supported thing to do, and it is not — the gate's
    limit checks are read-then-act, so two concurrent submissions could each
    pass a limit that only one of them fits under.
    """

    def __init__(self, pod_id: str) -> None:
        if not pod_id:
            raise PositionBookError("pod_id must be a non-empty string")
        self._pod_id = pod_id
        self._portfolio = Portfolio(starting_cash=0.0)
        self._marks: "Dict[str, float]" = {}
        self._as_of: "Optional[datetime]" = None
        self._fees_paid = 0.0

    # ------------------------------------------------------------- properties

    @property
    def pod_id(self) -> str:
        return self._pod_id

    @property
    def portfolio(self) -> Portfolio:
        """The one ``arena.portfolio.Portfolio`` this book delegates to.

        Returned **by identity, never copied**. A copy would be a second
        accounting path, which is the exact failure this module exists to
        prevent (D-005): research and live are only comparable if one fill
        means one thing to both, and a caller handed a snapshot would be
        reasoning about a book that stopped moving the moment it was handed
        over.

        It exists so a caller can *prove* it is looking at the same ledger the
        adapter moves — ``bench.shadow`` hands this object to the strategy as
        ``arena.engine.EventContext.portfolio``, which is the same object the
        Arena hands it. Before this accessor existed the Bench reached for
        ``position_book._portfolio`` and asserted on a private attribute
        (D-113); the coupling was real either way, and a public accessor makes
        it a stated contract rather than a reach that a rename breaks silently.

        This is not a mutation route. Fills go through :meth:`apply_fill`,
        which validates what the portfolio will not; nothing in this package
        or in ``bench`` writes through this property, and code that does is
        bypassing the validation that keeps a NaN size out of the book.
        """
        return self._portfolio

    @property
    def fees_paid(self) -> float:
        return self._fees_paid

    @property
    def cash_flow(self) -> float:
        """Net cash moved by fills, fees included. Starts at zero, so this is a
        delta rather than a balance — the adapter funds nothing."""
        return self._portfolio.cash - self._fees_paid

    @property
    def realized_pnl(self) -> float:
        """Realized P&L net of fees, since the last :meth:`start_new_day`."""
        return self._portfolio.realized_pnl_total - self._fees_paid

    def position(self, instrument: str) -> float:
        """Signed units held: positive long, negative short."""
        return self._portfolio.position(instrument).qty

    def average_price(self, instrument: str) -> float:
        """Weighted-average entry price of the open position (0.0 when flat)."""
        return self._portfolio.position(instrument).avg_price

    def positions(self) -> "Dict[str, float]":
        """Every non-flat position. Flat instruments are dropped rather than
        reported as zero — a zero position is not a holding, and carrying it
        would make the gate demand a mark for something we do not own."""
        return {
            asset: pos.qty
            for asset, pos in self._portfolio.positions.items()
            if pos.qty != 0
        }

    def marks(self) -> "Dict[str, float]":
        return dict(self._marks)

    # ---------------------------------------------------------------- updates

    def apply_fill(
        self,
        *,
        instrument: str,
        side: str,
        quantity: float,
        price: float,
        mid: "Optional[float]" = None,
        fee: float = 0.0,
        known_ts: "Optional[datetime]" = None,
    ) -> None:
        """Apply one simulated fill. Rejects anything it cannot account for.

        The validation here is not defensive clutter: a NaN size or a negative
        price that reaches the portfolio corrupts every later position silently,
        and the adapter's contract is that a fill it cannot account for becomes
        a rejection with no state change at all.
        """
        if side not in (Side.BUY.value, Side.SELL.value):
            raise PositionBookError(f"unknown side: {side!r}")
        if not (isinstance(quantity, (int, float)) and math.isfinite(quantity) and quantity > 0):
            raise PositionBookError(f"fill quantity must be finite and > 0, got {quantity!r}")
        if not (isinstance(price, (int, float)) and math.isfinite(price) and price > 0):
            raise PositionBookError(f"fill price must be finite and > 0, got {price!r}")
        if not (isinstance(fee, (int, float)) and math.isfinite(fee) and fee >= 0):
            raise PositionBookError(f"fee must be finite and >= 0, got {fee!r}")

        reference = float(mid) if (mid is not None and math.isfinite(mid) and mid > 0) else float(price)
        notional = float(quantity) * float(price)
        sign = 1.0 if side == Side.BUY.value else -1.0
        slippage_bps = sign * (float(price) - reference) / reference * 1e4

        self._portfolio.apply_fill(
            ArenaFill(
                order_id=next(_arena_fill_ids),
                asset=instrument,
                side=Side(side),
                size=float(quantity),
                ref_price=reference,
                price=float(price),
                known_ts=pd.Timestamp(known_ts) if known_ts is not None else pd.Timestamp.utcnow(),
                bps_expected=slippage_bps,
                bps_std=0.0,
                bps_realized=slippage_bps,
                notional=notional,
                cost_usd=abs(slippage_bps) / 1e4 * notional,
            )
        )
        self._fees_paid += float(fee)

    def refresh_marks(self, marks: "Mapping[str, float]", as_of: datetime) -> None:
        """Replace the mark set wholesale and stamp it with its own time.

        Wholesale, not merged: a mark that stopped being published should
        disappear, and merging would keep an arbitrarily old price alive under
        a fresh ``as_of``, which is the staleness kill defeating itself. Marks
        that are not finite and positive are dropped for the same reason.
        """
        self._marks = {
            instrument: float(price)
            for instrument, price in marks.items()
            if isinstance(price, (int, float)) and math.isfinite(price) and price > 0
        }
        self._as_of = as_of

    def start_new_day(self) -> None:
        """Reset the realized-P&L and fee counters the daily-loss limit reads.

        Positions and average prices survive — a new trading day does not
        flatten the book. Calling this is the *operator's* decision about where
        a day boundary sits; this package does not own a calendar, and guessing
        one would silently reset a loss limit at the wrong moment.
        """
        self._portfolio.realized_pnl_total = 0.0
        for pos in self._portfolio.positions.values():
            pos.realized_pnl = 0.0
        self._fees_paid = 0.0

    # -------------------------------------------------- village.PositionSource

    def snapshot(self, pod_id: str) -> PortfolioSnapshot:
        """The gate's view of this book. Raises if it cannot answer honestly.

        The gate turns any raise into ``position_source_unavailable``, which is
        a denial — so a book that has never been marked, or that is asked about
        the wrong pod, stops trading instead of authorising it.
        """
        if pod_id != self._pod_id:
            raise PositionBookError(
                f"this book belongs to pod {self._pod_id!r}, was asked for {pod_id!r}"
            )
        if self._as_of is None:
            raise PositionBookError(
                "no marks have been recorded; a book with no valuation cannot "
                "prove an exposure limit is respected"
            )
        # Every mark we have is passed through, including for instruments we do
        # not hold: the gate needs the held set covered and ignores the rest,
        # and filtering here would mean the snapshot's mark set depended on the
        # position set — a coupling with no upside and one failure mode (an
        # order in a new instrument arriving with its mark filtered away).
        return PortfolioSnapshot(
            pod_id=self._pod_id,
            as_of=self._as_of,
            positions=self.positions(),
            marks=dict(self._marks),
            realized_pnl_today=self.realized_pnl,
        )
