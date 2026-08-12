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

**The L2 book is NOT normalized here.** It used to be — ``normalize_book`` wrote
the venue's own ``book.delta`` verbatim, which for a depth-capped feed is an
incomplete description of the book and produced the reconstruction failure of
D-114. Book rows now come from :class:`cornucopia.recorder.bookdiff.BookDiffer`,
which computes the delta itself and is reconstructable by construction. There is
deliberately no stateless book normalizer left to reach for.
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


def base_row(venue: str, symbol: str, event_epoch: float | None, receipt_epoch: float) -> dict[str, Any]:
    """The identity + two-timestamp prefix every recorded row carries.

    Public because :mod:`cornucopia.recorder.bookdiff` builds book rows and the
    two-timestamp logic must live in exactly one audited place.
    """
    event_ts, known_ts, imputed = _timestamps(event_epoch, receipt_epoch)
    return {
        S.VENUE: str(venue),
        S.SYMBOL: str(symbol),
        S.EVENT_TS: event_ts,
        S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: imputed,
    }


#: Back-compat alias for the pre-D-114 private name.
_base_row = base_row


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


#: Stateless normalizers, by channel. ``CHANNEL_BOOK`` is deliberately ABSENT:
#: the book cannot be normalized one message at a time (D-114) and is handled by
#: the stateful :class:`cornucopia.recorder.bookdiff.BookDiffer`.
NORMALIZERS = {
    S.CHANNEL_TRADES: normalize_trade,
    S.CHANNEL_FUNDING: normalize_funding,
    S.CHANNEL_OPEN_INTEREST: normalize_open_interest,
}
