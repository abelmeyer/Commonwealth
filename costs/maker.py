"""Maker fill simulation via a queue-position model (SPEC §6).

Model
-----
We place a passive limit order and *join at the back of the displayed level*:
the queue ahead of us is the full size resting at our price on our side of the
book, knowable at ``join_ts``. As trades print, cumulative traded volume **at
our price level** consumes the queue ahead first (FIFO / price-time priority);
only volume beyond that fills us. A trade printing *through* our price (below
a resting bid / above a resting ask) means price priority exhausted our level
first, so it fills our entire remainder.

Documented assumptions (each one chosen to be conservative or neutral, per
RULES §3 — costs may only be made MORE conservative without an amendment):

1. **FIFO price-time priority.** Kraken spot matches orders price-time FIFO,
   so the queue model matches the venue we trade (D-036). Venue nuances for
   other districts (pro-rata, Kalshi's book) get their own documented variants
   when those connectors land.
2. **Join at the back; no cancellations ahead of us.** Real queues shrink as
   orders ahead cancel; ignoring that overstates our wait and understates fill
   probability — conservative. Replaced by queue-position estimates calibrated
   from our own live fills (SPEC §12).
3. **Displayed size only.** Hidden/iceberg liquidity ahead of us is not
   modelled; on Kraken spot displayed L2 is the book we record.
4. **No market reaction to our order.** Our resting order does not change
   others' behaviour; the (adverse) selection of who fills us is measured
   separately by ``costs.adverse``.
5. **Trade attribution by taker side.** The recorder stores each trade's
   aggressor side. A resting bid is consumed by ``sell``-aggressor prints, a
   resting ask by ``buy``-aggressor prints; prints on the other side of the
   book are ignored.
6. **Two-timestamp rule.** The queue at join is the book knowable at
   ``join_ts``; consuming trades are those with ``known_ts > join_ts``, in
   ``known_ts`` order. Nothing in the simulation sees data before it arrived.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import ASK, BID, BUY, SELL, book_state, require_single_instrument, require_utc_timestamp


@dataclass(frozen=True)
class MakerFill:
    """Result of resting a limit order under the FIFO queue-position model.

    ``fill_ts`` is the ``known_ts`` of the trade that completed the fill
    (None if never fully filled within the data / timeout); ``first_fill_ts``
    the ``known_ts`` of the first partial fill. ``traded_through`` records
    whether a print through our price finished the order.
    """

    side: str
    limit_price: float
    requested_size: float
    filled_size: float
    unfilled_size: float
    queue_ahead_at_join: float
    join_ts: pd.Timestamp
    first_fill_ts: Optional[pd.Timestamp]
    fill_ts: Optional[pd.Timestamp]
    traded_through: bool
    volume_at_level: float


def simulate_maker_fill(
    book_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    *,
    side: str,
    limit_price: float,
    size: float,
    join_ts: pd.Timestamp,
    timeout: Optional[pd.Timedelta] = None,
    validate: bool = True,
) -> MakerFill:
    """Simulate a passive limit order joining the back of ``limit_price``'s queue.

    Args:
        book_df: recorded L2 frame (``BOOK_SCHEMA``), one instrument — used only
            to size the queue ahead at ``join_ts``.
        trades_df: recorded prints (``TRADES_SCHEMA``) for the same instrument.
        side: our order side — ``"buy"`` rests on the bid, ``"sell"`` on the ask.
        limit_price: our limit, on the venue tick grid (exact price match
            against recorded levels/prints; see ``BookState.depth_at``).
        size: order size in base units.
        join_ts: tz-aware UTC time we join the queue.
        timeout: optionally stop consuming trades after ``join_ts + timeout``
            (an unfilled remainder models cancel-after-timeout).
        validate: run the pandera schemas on entry.

    Returns:
        :class:`MakerFill`; fills happen at ``limit_price`` by construction.
    """
    if side not in (BUY, SELL):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    if not size > 0:
        raise ValueError(f"size must be > 0, got {size!r}")
    if not limit_price > 0:
        raise ValueError(f"limit_price must be > 0, got {limit_price!r}")
    join_ts = require_utc_timestamp(join_ts, "join_ts")
    if validate:
        trades_df = S.validate(S.CHANNEL_TRADES, trades_df)
    require_single_instrument(trades_df, "trades_df")

    book_side = BID if side == BUY else ASK
    state = book_state(book_df, join_ts, validate=validate)
    queue_ahead = state.depth_at(book_side, limit_price)

    aggressor = SELL if side == BUY else BUY  # prints that consume our side
    prints = trades_df[
        (trades_df[S.KNOWN_TS] > join_ts) & (trades_df[S.SIDE] == aggressor)
    ]
    if timeout is not None:
        prints = prints[prints[S.KNOWN_TS] <= join_ts + timeout]
    prints = prints.sort_values(S.KNOWN_TS, kind="stable")

    remaining = float(size)
    queue = float(queue_ahead)
    volume_at_level = 0.0
    first_fill_ts: Optional[pd.Timestamp] = None
    fill_ts: Optional[pd.Timestamp] = None
    traded_through = False

    for row in prints.itertuples(index=False):
        price = float(getattr(row, S.PRICE))
        qty = float(getattr(row, S.SIZE))
        ts = getattr(row, S.KNOWN_TS)

        through = price < limit_price if side == BUY else price > limit_price
        if through:
            # Price traded through our level: price priority means our whole
            # remaining order was in front of that print.
            if first_fill_ts is None:
                first_fill_ts = ts
            fill_ts = ts
            remaining = 0.0
            traded_through = True
            break

        if price != limit_price:
            continue  # print at a better level on our side; our queue untouched

        volume_at_level += qty
        if queue > 0:
            eats = min(queue, qty)
            queue -= eats
            qty -= eats
        if qty > 0 and remaining > 0:
            filled_now = min(qty, remaining)
            remaining -= filled_now
            if first_fill_ts is None:
                first_fill_ts = ts
            if remaining <= 0:
                fill_ts = ts
                break

    filled = float(size) - remaining
    return MakerFill(
        side=side,
        limit_price=float(limit_price),
        requested_size=float(size),
        filled_size=filled,
        unfilled_size=remaining,
        queue_ahead_at_join=float(queue_ahead),
        join_ts=join_ts,
        first_fill_ts=first_fill_ts,
        fill_ts=fill_ts,
        traded_through=traded_through,
        volume_at_level=volume_at_level,
    )
