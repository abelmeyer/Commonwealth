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

import logging
from typing import Any, Optional

import pandas as pd

from ..recorder import schemas as S

log = logging.getLogger("kalshi.normalize")

VENUE_NAME = "kalshi"

# Kalshi prices are integer cents on the YES contract; the schema pins [1, 99].
_MIN_PRICE, _MAX_PRICE = 1, 99

# Field-name candidates, in preference order. The live API answered with a
# trade shape our first guess did not match (2026-08-04: every market failed
# with KeyError 'yes_price' while the tickers themselves were valid), so
# parsing accepts the documented spellings and derives the YES price from a
# NO price when that is all the venue gives. Unparseable records are SKIPPED
# and COUNTED, never guessed at — silent data loss is the failure mode this
# project exists to catch.
# Cent-denominated spellings (older API shape).
_PRICE_KEYS = ("yes_price", "price", "yes_price_cents")
_NO_PRICE_KEYS = ("no_price", "no_price_cents")
# Dollar-denominated spellings — what the live API actually returned on
# 2026-08-04: keys=[count_fp, created_time, is_block_trade, no_price_dollars,
# taker_book_side, taker_outcome_side, taker_side, ticker, trade_id,
# yes_price_dollars]. Multiply by 100 to reach the canonical integer cents.
_DOLLAR_PRICE_KEYS = ("yes_price_dollars",)
_NO_DOLLAR_PRICE_KEYS = ("no_price_dollars",)
_SIDE_KEYS = ("taker_side", "side", "taker", "taker_outcome_side")
_COUNT_KEYS = ("count", "count_fp", "size", "quantity", "contracts")

_logged_trade_shape = False
_logged_subcent = False


def _receipt_utc(receipt_epoch: float) -> pd.Timestamp:
    return pd.Timestamp(float(receipt_epoch), unit="s", tz="UTC")


def _first(payload: "dict[str, Any]", keys: "tuple[str, ...]") -> Optional[Any]:
    for key in keys:
        value = payload.get(key)
        if value is not None:
            return value
    return None


def _as_cents(value: Any, *, dollars: bool) -> Optional[float]:
    """Coerce a venue price (str/float/int) to cents, or None if unreadable."""
    try:
        cents = float(value)
    except (TypeError, ValueError):
        return None
    return cents * 100.0 if dollars else cents


def _note_subcent(raw_cents: float) -> None:
    """Flag once that the venue quotes finer than our integer-cent schema.

    Rounding is a fidelity loss, so it is announced rather than absorbed. If
    this fires for real markets, the schema's integer cents (SPEC §5) needs a
    reviewed change — not a silent rounding convention.
    """
    global _logged_subcent
    if not _logged_subcent:
        _logged_subcent = True
        log.warning(
            "Kalshi quoted a sub-cent price (%.4f cents); stored rounded to integer cents. "
            "If this recurs, the kalshi price schema needs a reviewed change.", raw_cents,
        )


def _yes_price(trade: "dict[str, Any]") -> Optional[int]:
    """Resolve the YES-side price in integer cents, or None if unreadable.

    Handles both API shapes: cent-denominated (`yes_price`) and
    dollar-denominated (`yes_price_dollars`), and derives YES from NO when
    that is all the venue gives (YES + NO = 100c on a binary contract).
    """
    cents: Optional[float] = None
    for keys, dollars in ((_PRICE_KEYS, False), (_DOLLAR_PRICE_KEYS, True)):
        raw = _first(trade, keys)
        if raw is not None:
            cents = _as_cents(raw, dollars=dollars)
            if cents is not None:
                break
    if cents is None:
        for keys, dollars in ((_NO_PRICE_KEYS, False), (_NO_DOLLAR_PRICE_KEYS, True)):
            raw = _first(trade, keys)
            if raw is not None:
                no_cents = _as_cents(raw, dollars=dollars)
                if no_cents is not None:
                    cents = 100.0 - no_cents
                    break
    if cents is None:
        return None

    price = int(round(cents))
    if abs(cents - price) > 1e-6:
        _note_subcent(cents)
    return price if _MIN_PRICE <= price <= _MAX_PRICE else None


def _flex_cents(value: Any) -> Optional[int]:
    """Read a price that may be quoted in cents OR dollars, by range.

    The venue changed denomination under us once already (D-051), and the book
    endpoint carries no field name to disambiguate — a level is just
    ``[price, count]``. Range decides, unambiguously: valid cent prices are
    integers in [1, 99]; valid dollar prices are 0.01-0.99, which cannot be
    integers in that range. Whichever reading lands in the schema's window
    wins, integers first.
    """
    try:
        raw = float(value)
    except (TypeError, ValueError):
        return None
    if raw.is_integer() and _MIN_PRICE <= int(raw) <= _MAX_PRICE:
        return int(raw)
    as_dollars = raw * 100.0
    cents = int(round(as_dollars))
    if _MIN_PRICE <= cents <= _MAX_PRICE:
        if abs(as_dollars - cents) > 1e-6:
            _note_subcent(as_dollars)
        return cents
    return None


def _note_trade_shape(trade: "dict[str, Any]") -> None:
    """Log the venue's actual field names once, so a mismatch is diagnosable."""
    global _logged_trade_shape
    if not _logged_trade_shape:
        _logged_trade_shape = True
        log.warning(
            "unparseable Kalshi trade payload; observed keys=%s (expected a price in %s, "
            "side in %s, count in %s)",
            sorted(trade), _PRICE_KEYS, _SIDE_KEYS, _COUNT_KEYS,
        )


def normalize_book(market_ticker: str, orderbook: "dict[str, Any]", receipt_epoch: float) -> "list[dict[str, Any]]":
    """One book snapshot -> one row per (side, price level).

    An empty or one-sided book is legitimate (thin event markets); missing
    sides simply contribute no rows.
    """
    known_ts = _receipt_utc(receipt_epoch)
    rows: "list[dict[str, Any]]" = []
    for side in S.KALSHI_SIDE_VALUES:
        for level in orderbook.get(side) or []:
            # A level is [price_cents, contracts]; anything else is a venue
            # shape we do not understand — skip it rather than write a row the
            # schema would reject (which would fail the whole batch).
            try:
                price = _flex_cents(level[0])
                count = int(round(float(level[1])))
            except (TypeError, ValueError, IndexError, KeyError):
                _note_trade_shape({"level": level})
                continue
            if price is None or count < 0:
                continue
            rows.append(
                {
                    S.VENUE: VENUE_NAME,
                    S.SYMBOL: str(market_ticker),
                    S.EVENT_TS: known_ts,
                    S.KNOWN_TS: known_ts,
                    S.EVENT_TS_IMPUTED: True,
                    S.SIDE: side,
                    S.PRICE: price,
                    S.SIZE: count,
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

        price = _yes_price(t)
        side = _first(t, _SIDE_KEYS)
        count = _first(t, _COUNT_KEYS)
        if price is None or side is None or count is None:
            _note_trade_shape(t)
            continue
        side = str(side).lower()
        if side not in S.KALSHI_SIDE_VALUES:
            _note_trade_shape(t)
            continue
        try:
            # count_fp arrives as a float (or a string); round rather than
            # truncate so 7.0 and "7" both mean seven contracts.
            size = int(round(float(count)))
        except (TypeError, ValueError):
            _note_trade_shape(t)
            continue
        if size < 1:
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
                S.SIDE: side,
                S.PRICE: price,
                S.SIZE: size,
            }
        )
    return rows
