"""Per-asset reference price tracking, fed only by already-delivered events.

The Engine needs a reference/mid price to quote the injected cost model and
to mark positions to market. This tracker computes it purely from events it
has been shown, in the order it was shown them — nothing here ever looks at
a future ``known_ts``, by construction (it has no way to; it only ever sees
what ``observe`` is called with, one event at a time).

Book mid price is recomputed fresh at the start of each new ``known_ts``
group per asset (rather than accumulated indefinitely across ticks) because
the recorded/synthetic book channel carries per-tick level snapshots, not a
strictly incremental delta feed — accumulating stale price levels across
ticks would let a mid price drift on data that is no longer live. A trade
print or a funding mark price directly overwrites the reference price for
its asset, since both are themselves authoritative touch prices at their
own ``known_ts``, and — because events are only ever observed in known_ts
order — "last write wins" is exactly "most recent known information wins."
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from cornucopia.recorder import schemas as S

from arena.events import MarketEvent


class MidPriceTracker:
    """Tracks a best-effort reference price per asset from the event stream."""

    def __init__(self) -> None:
        self._price: dict[str, float] = {}
        self._book_group_ts: dict[str, pd.Timestamp] = {}
        self._best_bid: dict[str, float] = {}
        self._best_ask: dict[str, float] = {}

    def price(self, asset: str) -> Optional[float]:
        return self._price.get(asset)

    def snapshot(self) -> dict[str, float]:
        """A defensive copy of the current per-asset reference prices."""
        return dict(self._price)

    def observe(self, event: MarketEvent) -> None:
        if event.channel == S.CHANNEL_BOOK:
            self._observe_book(event)
        elif event.channel == S.CHANNEL_TRADES:
            self._observe_trade(event)
        elif event.channel == S.CHANNEL_FUNDING:
            self._observe_funding(event)

    def _observe_book(self, event: MarketEvent) -> None:
        asset = event.symbol
        if self._book_group_ts.get(asset) != event.known_ts:
            # A new tick's worth of levels started; last tick's touch is stale.
            self._book_group_ts[asset] = event.known_ts
            self._best_bid.pop(asset, None)
            self._best_ask.pop(asset, None)

        side = event.get(S.SIDE)
        price = event.get(S.PRICE)
        size = event.get(S.SIZE)
        if size is None or size <= 0:
            return  # a level-removal delta carries no fresh touch information

        if side == "bid":
            self._best_bid[asset] = max(price, self._best_bid.get(asset, price))
        elif side == "ask":
            self._best_ask[asset] = min(price, self._best_ask.get(asset, price))

        bid, ask = self._best_bid.get(asset), self._best_ask.get(asset)
        if bid is not None and ask is not None:
            self._price[asset] = (bid + ask) / 2.0

    def _observe_trade(self, event: MarketEvent) -> None:
        price = event.get(S.PRICE)
        if price is not None:
            self._price[event.symbol] = float(price)

    def _observe_funding(self, event: MarketEvent) -> None:
        mark_price = event.get(S.MARK_PRICE)
        if mark_price is not None:
            self._price[event.symbol] = float(mark_price)
