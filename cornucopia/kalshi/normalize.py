"""Pure normalization: Kalshi REST payloads -> canonical record rows.

Same contract as the D1 normalizer: free of I/O imports, returns lists of plain
dicts keyed by the column constants in :mod:`cornucopia.recorder.schemas`, and
keeps the two-timestamp logic in one audited place.

Two-timestamp specifics for a *polled* venue:

* Book snapshots carry no exchange timestamp — ``event_ts = known_ts`` with
  ``event_ts_imputed = True``, always. The poll cadence IS the book's clock.
* Trades carry ``created_time`` from the venue — that is ``event_ts``;
  ``known_ts`` is when our poll retrieved it, which for a 2-minute cadence is
  up to ~2 minutes later. Features computing on ``known_ts`` therefore see
  Kalshi trades with honest polling latency, exactly as live trading would.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from ..recorder import schemas as S

VENUE_NAME = "kalshi"


def _receipt_utc(receipt_epoch: float) -> pd.Timestamp:
    return pd.Timestamp(float(receipt_epoch), unit="s", tz="UTC")


def normalize_book(market_ticker: str, orderbook: "dict[str, Any]", receipt_epoch: float) -> "list[dict[str, Any]]":
    """One book snapshot -> one row per (side, price level).

    An empty or one-sided book is legitimate (thin event markets); missing
    sides simply contribute no rows.
    """
    known_ts = _receipt_utc(receipt_epoch)
    rows: "list[dict[str, Any]]" = []
    for side in S.KALSHI_SIDE_VALUES:
        for level in orderbook.get(side) or []:
            price, count = level[0], level[1]
            rows.append(
                {
                    S.VENUE: VENUE_NAME,
                    S.SYMBOL: str(market_ticker),
                    S.EVENT_TS: known_ts,
                    S.KNOWN_TS: known_ts,
                    S.EVENT_TS_IMPUTED: True,
                    S.SIDE: side,
                    S.PRICE: int(price),
                    S.SIZE: int(count),
                    S.IS_SNAPSHOT: True,
                }
            )
    return rows


def normalize_trades(market_ticker: str, trades: "list[dict[str, Any]]", receipt_epoch: float) -> "list[dict[str, Any]]":
    """Trade payloads -> rows. Trades missing a stable id are dropped loudly.

    A trade without ``trade_id`` cannot be deduplicated across overlapping
    polls, so storing it would risk double-counting volume; the poller logs
    what it drops.
    """
    known_ts = _receipt_utc(receipt_epoch)
    rows: "list[dict[str, Any]]" = []
    for t in trades:
        trade_id = t.get("trade_id")
        if not trade_id:
            continue
        created = t.get("created_time")
        event_ts = None
        if created:
            ts = pd.Timestamp(created)
            # ISO strings arrive with a Z offset; treat a naive one as UTC
            # rather than crashing the cycle on a venue formatting quirk.
            event_ts = ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")
        rows.append(
            {
                S.VENUE: VENUE_NAME,
                S.SYMBOL: str(market_ticker),
                S.EVENT_TS: event_ts if event_ts is not None else known_ts,
                S.KNOWN_TS: known_ts,
                S.EVENT_TS_IMPUTED: event_ts is None,
                S.TRADE_ID: str(trade_id),
                S.SIDE: str(t["taker_side"]),
                S.PRICE: int(t["yes_price"]),
                S.SIZE: int(t["count"]),
            }
        )
    return rows
