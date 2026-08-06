"""Taker fill simulation: walk the recorded L2 book, report slippage vs. mid.

SPEC §6: *"Taker fills: walk the recorded L2 book; realized slippage vs. mid."*
RULES §3 binds slippage to recorded-L2 fill simulation — never a flat
assumption — and D3's "fill only at displayed size or better" discipline is
applied here too: the walk consumes **displayed liquidity only**. No hidden or
iceberg liquidity is assumed (assuming it would flatter fills; RULES §3 only
permits changes in the conservative direction).

The order is assumed small relative to the book's refresh rate: the walk
consumes the book knowable at ``decision_ts`` and does not model the book's
reaction to our own order — that market-impact component is priced separately
by ``costs.impact`` and, eventually, by our own live fills (SPEC §12).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import BUY, SELL, book_state


@dataclass(frozen=True)
class TakerFill:
    """Result of walking the book with a marketable order.

    ``slippage_bps`` is signed so that **positive = cost**: for a buy it is
    ``(vwap - mid) / mid * 1e4``, for a sell the negation. ``None`` when
    nothing filled or no mid existed (one-sided book).
    """

    side: str
    requested_size: float
    filled_size: float
    unfilled_size: float
    vwap: Optional[float]
    mid: Optional[float]
    slippage_bps: Optional[float]
    levels_walked: int
    worst_price: Optional[float]
    decision_ts: pd.Timestamp


def simulate_taker_fill(
    book_df: pd.DataFrame,
    *,
    side: str,
    size: float,
    decision_ts: pd.Timestamp,
    validate: bool = True,
) -> TakerFill:
    """Simulate an immediate (taker) fill against the book knowable at ``decision_ts``.

    Args:
        book_df: recorded L2 frame conforming to ``BOOK_SCHEMA`` (one instrument).
        side: ``"buy"`` (walks asks) or ``"sell"`` (walks bids).
        size: order size in base units (same units as recorded book ``size``).
        decision_ts: tz-aware UTC time the order decision is made; the walk
            sees only rows with ``known_ts <= decision_ts`` (two-timestamp rule).
        validate: run the pandera schema on entry.

    Returns:
        :class:`TakerFill`. If displayed depth is insufficient the remainder is
        reported as ``unfilled_size`` — it is NOT assumed filled at the last
        price. Slippage is computed on the filled portion only, which a caller
        must treat as a lower bound on the true cost of the full size.
    """
    if side not in (BUY, SELL):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    if not size > 0:
        raise ValueError(f"size must be > 0, got {size!r}")

    state = book_state(book_df, decision_ts, validate=validate)
    ladder = state.asks if side == BUY else state.bids
    mid = state.mid

    remaining = float(size)
    notional = 0.0
    filled = 0.0
    levels = 0
    worst: Optional[float] = None
    for row in ladder.itertuples(index=False):
        if remaining <= 0:
            break
        price = float(getattr(row, S.PRICE))
        avail = float(getattr(row, S.SIZE))
        take = min(remaining, avail)
        notional += take * price
        filled += take
        remaining -= take
        worst = price
        levels += 1

    vwap = notional / filled if filled > 0 else None
    slippage: Optional[float] = None
    if vwap is not None and mid is not None and mid > 0:
        sign = 1.0 if side == BUY else -1.0
        slippage = sign * (vwap - mid) / mid * 1e4

    return TakerFill(
        side=side,
        requested_size=float(size),
        filled_size=filled,
        unfilled_size=remaining,
        vwap=vwap,
        mid=mid,
        slippage_bps=slippage,
        levels_walked=levels,
        worst_price=worst,
        decision_ts=state.asof,
    )
