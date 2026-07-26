"""Pure normalization: cryptofeed callback objects -> canonical record rows.

Kept deliberately free of any cryptofeed / ArcticDB import so it is unit-testable
with lightweight duck-typed fakes and so the two-timestamp logic lives in one
audited place. Each ``normalize_*`` function returns a list of plain dicts whose
keys are the column constants from :mod:`cornucopia.recorder.schemas`.

The two-timestamp rule (SPEC §5):

* ``known_ts`` = the callback ``receipt_timestamp`` — when *we* could know it.
* ``event_ts`` = the exchange timestamp on the object. When the venue omits it
  we set ``event_ts = known_ts`` and ``event_ts_imputed = True`` so the
  imputation is explicit, never silent.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from . import schemas as S


def _to_utc(epoch_seconds: float | None) -> pd.Timestamp | None:
    """Convert a float epoch-seconds timestamp (cryptofeed convention) to UTC.

    Returns ``None`` if the input is missing so callers can apply the
    documented ``event_ts`` imputation.
    """
    if epoch_seconds is None:
        return None
    return pd.Timestamp(float(epoch_seconds), unit="s", tz="UTC")


def _timestamps(event_epoch: float | None, receipt_epoch: float) -> tuple[pd.Timestamp, pd.Timestamp, bool]:
    """Resolve (event_ts, known_ts, event_ts_imputed) for one record."""
    known_ts = _to_utc(receipt_epoch)
    if known_ts is None:
        raise ValueError("receipt_timestamp (known_ts) is required and must not be None")
    event_ts = _to_utc(event_epoch)
    if event_ts is None:
        return known_ts, known_ts, True
    return event_ts, known_ts, False


def _base_row(venue: str, symbol: str, event_epoch: float | None, receipt_epoch: float) -> dict[str, Any]:
    event_ts, known_ts, imputed = _timestamps(event_epoch, receipt_epoch)
    return {
        S.VENUE: str(venue),
        S.SYMBOL: str(symbol),
        S.EVENT_TS: event_ts,
        S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: imputed,
    }


def normalize_book(book: Any, receipt_timestamp: float) -> list[dict[str, Any]]:
    """Normalize a cryptofeed ``OrderBook`` update into level-delta rows.

    On a snapshot (``book.delta is None``) every level in ``book.book.bids`` /
    ``book.book.asks`` is emitted with ``is_snapshot=True``. On an incremental
    update only the changed levels in ``book.delta`` are emitted; a ``size`` of
    0 is a valid level removal and is preserved verbatim (fully reconstructable).
    """
    rows: list[dict[str, Any]] = []
    event_epoch = getattr(book, "timestamp", None)
    venue = getattr(book, "exchange", None)
    symbol = getattr(book, "symbol", None)
    base = _base_row(venue, symbol, event_epoch, receipt_timestamp)

    delta = getattr(book, "delta", None)
    if delta is None:  # full snapshot
        inner = getattr(book, "book", book)
        for side_key, side_label in (("bids", "bid"), ("asks", "ask")):
            levels = getattr(inner, side_key, {}) or {}
            for price, size in dict(levels).items():
                rows.append({**base, S.SIDE: side_label, S.PRICE: float(price),
                             S.SIZE: float(size), S.IS_SNAPSHOT: True})
    else:  # incremental delta: {'bid': [(price, size), ...], 'ask': [...]}
        for side_key, side_label in (("bid", "bid"), ("ask", "ask")):
            for price, size in delta.get(side_key, []) or []:
                rows.append({**base, S.SIDE: side_label, S.PRICE: float(price),
                             S.SIZE: float(size), S.IS_SNAPSHOT: False})
    return rows


def normalize_trade(trade: Any, receipt_timestamp: float) -> list[dict[str, Any]]:
    """Normalize a cryptofeed ``Trade`` into a single canonical row."""
    row = _base_row(
        getattr(trade, "exchange", None),
        getattr(trade, "symbol", None),
        getattr(trade, "timestamp", None),
        receipt_timestamp,
    )
    trade_id = getattr(trade, "id", None)
    side = str(getattr(trade, "side")).lower()
    row.update(
        {
            S.TRADE_ID: None if trade_id is None else str(trade_id),
            S.SIDE: side,
            S.PRICE: float(getattr(trade, "price")),
            S.SIZE: float(getattr(trade, "amount")),
        }
    )
    return [row]


def normalize_funding(funding: Any, receipt_timestamp: float) -> list[dict[str, Any]]:
    """Normalize a cryptofeed ``Funding`` object into a single canonical row."""
    row = _base_row(
        getattr(funding, "exchange", None),
        getattr(funding, "symbol", None),
        getattr(funding, "timestamp", None),
        receipt_timestamp,
    )
    mark = getattr(funding, "mark_price", None)
    next_ft = getattr(funding, "next_funding_time", None)
    row.update(
        {
            S.FUNDING_RATE: float(getattr(funding, "rate")),
            S.MARK_PRICE: None if mark is None else float(mark),
            S.NEXT_FUNDING_TS: _to_utc(next_ft),
        }
    )
    return [row]


def normalize_open_interest(oi: Any, receipt_timestamp: float) -> list[dict[str, Any]]:
    """Normalize a cryptofeed ``OpenInterest`` object into a single canonical row."""
    row = _base_row(
        getattr(oi, "exchange", None),
        getattr(oi, "symbol", None),
        getattr(oi, "timestamp", None),
        receipt_timestamp,
    )
    row[S.OPEN_INTEREST] = float(getattr(oi, "open_interest"))
    return [row]


NORMALIZERS = {
    S.CHANNEL_BOOK: normalize_book,
    S.CHANNEL_TRADES: normalize_trade,
    S.CHANNEL_FUNDING: normalize_funding,
    S.CHANNEL_OPEN_INTEREST: normalize_open_interest,
}
