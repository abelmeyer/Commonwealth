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

# Settlement (D-151). The outcome field is documented as `result`; the
# settlement instant has three plausible spellings and we take the first that
# parses, imputing the poll time only when the venue gives none — and saying
# so in `event_ts_imputed`, because "we do not know when it settled" and "it
# settled when we noticed" are different facts.
_RESULT_KEYS = ("result", "settlement_result", "outcome")
_SETTLED_TS_KEYS = ("settlement_timestamp", "settled_time", "close_time", "expiration_time")
_SETTLEMENT_PRICE_KEYS = ("settlement_price", "settlement_value")
_SETTLEMENT_DOLLAR_KEYS = ("settlement_price_dollars",)
# What the venue calls a market that ended without resolving either way.
_VOID_RESULT_SPELLINGS = ("void", "voided", "cancelled", "canceled", "no_result", "")

# Diagnostic latches, one set PER PAYLOAD KIND. A single shared latch was a
# real instrumentation bug: the first unreadable trade silenced the book
# diagnostic, so a 2026-08-04 run reported book_rows=0 across 347 markets with
# no clue why. Each kind now reports every DISTINCT shape it meets, up to a
# cap, so one live run diagnoses everything instead of one thing per round trip.
_MAX_SHAPES_PER_KIND = 4
_seen_shapes: "dict[str, set]" = {}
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


# Side-array spellings inside the orderbook container. `yes_dollars` /
# `no_dollars` is the live 2026-08-05 shape: levels are ["0.8800", "16.00"]
# string pairs — a DOLLAR price and a float contract count, matching the same
# decimal turn the trade payload took in D-051. `_flex_cents` already reads
# either denomination by range, so only the key names needed teaching.
_BOOK_SIDE_KEYS = {
    "yes": ("yes", "yes_dollars", "yes_levels", "yes_book", "yes_orders"),
    "no": ("no", "no_dollars", "no_levels", "no_book", "no_orders"),
}
# Per-level field spellings when a level is an object rather than a pair.
_LEVEL_PRICE_KEYS = _PRICE_KEYS + _DOLLAR_PRICE_KEYS + ("price_dollars", "price_cents")
_LEVEL_COUNT_KEYS = _COUNT_KEYS


def _level_signature(level: Any) -> str:
    return f"dict{sorted(level)}" if isinstance(level, dict) else type(level).__name__


def _level_price_count(level: Any) -> "tuple[Optional[int], Optional[int]]":
    """Read (price_cents, contracts) from a level in pair OR object form."""
    if isinstance(level, dict):
        price_raw = _first(level, _LEVEL_PRICE_KEYS)
        count_raw = _first(level, _LEVEL_COUNT_KEYS)
    else:
        try:
            price_raw, count_raw = level[0], level[1]
        except (TypeError, IndexError, KeyError):
            return None, None
    price = _flex_cents(price_raw) if price_raw is not None else None
    try:
        count = int(round(float(count_raw))) if count_raw is not None else None
    except (TypeError, ValueError):
        count = None
    return price, count


def _note_shape(kind: str, signature: Any, detail: str) -> None:
    """Report each distinct unreadable payload shape per kind, up to a cap.

    The venue has changed its field names once already (D-051); this is how we
    learn the new shape from one operator run instead of guessing.
    """
    seen = _seen_shapes.setdefault(kind, set())
    key = str(signature)
    if key in seen or len(seen) >= _MAX_SHAPES_PER_KIND:
        return
    seen.add(key)
    log.warning("unparseable Kalshi %s payload; %s", kind, detail)


def _note_trade_shape(trade: "dict[str, Any]") -> None:
    keys = sorted(trade)
    _note_shape(
        "trade", keys,
        f"observed keys={keys} (expected a price in {_PRICE_KEYS + _DOLLAR_PRICE_KEYS}, "
        f"side in {_SIDE_KEYS}, count in {_COUNT_KEYS})",
    )


def normalize_book(market_ticker: str, orderbook: "dict[str, Any]", receipt_epoch: float) -> "list[dict[str, Any]]":
    """One book snapshot -> one row per (side, price level).

    An empty or one-sided book is legitimate (thin event markets); missing
    sides simply contribute no rows.
    """
    known_ts = _receipt_utc(receipt_epoch)
    rows: "list[dict[str, Any]]" = []
    if not isinstance(orderbook, dict):
        _note_shape("orderbook", type(orderbook).__name__,
                    f"expected a dict of sides, got {type(orderbook).__name__}: "
                    f"{repr(orderbook)[:200]}")
        return rows

    saw_levels = False
    for side in S.KALSHI_SIDE_VALUES:
        levels = _first(orderbook, _BOOK_SIDE_KEYS[side])
        for level in levels or []:
            saw_levels = True
            price, count = _level_price_count(level)
            if price is None or count is None or count < 0:
                _note_shape("book level", _level_signature(level),
                            f"could not read a [price, count] from {repr(level)[:200]}")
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

    # book_rows=0 across every market is the signature of a container-shape
    # change, not a thin book — say so, with the keys the venue actually sent.
    if not saw_levels and orderbook:
        _note_shape("orderbook", sorted(orderbook),
                    f"no side arrays found; observed keys={sorted(orderbook)} "
                    f"(looked for {_BOOK_SIDE_KEYS}), sample="
                    f"{repr(next(iter(orderbook.values())))[:200]}")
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
            # The last silent drop in this module (D-066). A readable payload
            # whose count rounds below one contract is still a DROPPED trade,
            # and on 2026-08-06 this path alone accounted for ~1,600 of every
            # ~37,800 trades polled with nothing in the log to say so. Report
            # the raw value: if these are fractional `count_fp` counts the
            # rounding is the bug, and if they are honest zeros they are not.
            _note_shape(
                "trade-size", repr(count),
                f"count={count!r} rounds to {size} contracts (below the 1-contract floor) "
                f"so the trade is DROPPED; count key resolved from {_COUNT_KEYS}",
            )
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


def _settled_ts(market: "dict[str, Any]") -> "tuple[Optional[pd.Timestamp], bool]":
    """(when it settled, was that imputed). Accepts epoch seconds or ISO-8601."""
    for key in _SETTLED_TS_KEYS:
        raw = market.get(key)
        if raw in (None, "", 0):
            continue
        try:
            if isinstance(raw, (int, float)):
                return pd.Timestamp(float(raw), unit="s", tz="UTC"), False
            stamp = pd.Timestamp(str(raw))
        except (TypeError, ValueError):
            continue
        if stamp is pd.NaT:
            continue
        return (stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")), False
    return None, True


def _settlement_price(market: "dict[str, Any]", result: str) -> Optional[int]:
    """The YES contract's settlement, in the same integer cents as prices.

    Read from the venue when it says; otherwise derived from the result, which
    is not a guess — a YES resolution pays the YES contract 100 cents and a NO
    resolution pays it 0, by the contract's definition. A void has none, and
    gets none: a refund is not a loss.
    """
    raw = _first(market, _SETTLEMENT_PRICE_KEYS)
    if raw is None:
        dollars = _first(market, _SETTLEMENT_DOLLAR_KEYS)
        if dollars is not None:
            try:
                return int(round(float(dollars) * 100))
            except (TypeError, ValueError):
                return None
    else:
        try:
            return int(round(float(raw)))
        except (TypeError, ValueError):
            return None
    if result == "yes":
        return 100
    if result == "no":
        return 0
    return None


def normalize_resolutions(
    markets: "list[dict[str, Any]]", receipt_epoch: float
) -> "list[dict[str, Any]]":
    """Settled-market payloads -> one row each: how the market ended.

    This is the only channel that records an OUTCOME. Books and trades say
    what the market believed; H8 (calibration edges) and H12 (binary-market
    making) are both scored against what actually happened, so a D3 tribute
    cannot be judged without these rows (D-151).

    Two-timestamp handling matches the rest of the polled venue:
    ``event_ts`` is the venue's settlement instant when it gives one and
    ``known_ts`` is our poll — so a feature computing on ``known_ts`` sees the
    outcome no earlier than we could have, which for a resolution is the
    difference between a backtest and a time machine. When the venue gives no
    timestamp the poll time is imputed and ``event_ts_imputed`` says so.

    A market whose result cannot be read is SKIPPED and COUNTED, never
    guessed at — the same rule the trade parser follows.
    """
    known_ts = _receipt_utc(receipt_epoch)
    rows: "list[dict[str, Any]]" = []
    for market in markets:
        if not isinstance(market, dict):
            _note_shape("resolution", type(market).__name__,
                        f"expected a market dict, got {type(market).__name__}")
            continue
        ticker = market.get("ticker")
        if not ticker:
            _note_shape("resolution", sorted(market), f"no ticker; observed keys={sorted(market)}")
            continue
        raw_result = _first(market, _RESULT_KEYS)
        result = str(raw_result).strip().lower() if raw_result is not None else ""
        if result in _VOID_RESULT_SPELLINGS:
            result = "void"
        if result not in S.KALSHI_RESULT_VALUES:
            _note_shape("resolution", sorted(market),
                        f"unreadable result {raw_result!r}; observed keys={sorted(market)} "
                        f"(expected one of {_RESULT_KEYS})")
            continue
        event_ts, imputed = _settled_ts(market)
        if event_ts is None:
            event_ts = known_ts
        elif event_ts > known_ts:
            # A settlement stamped in our future is the venue's clock, not
            # ours, and known_ts < event_ts is exactly what the lookahead
            # audit refuses. Clamp to the poll and mark it imputed rather than
            # writing a row the loader would reject.
            _note_shape("resolution-clock", str(ticker),
                        f"{ticker}: settlement {event_ts} is after our poll {known_ts}; "
                        "recording the poll instant and marking it imputed")
            event_ts, imputed = known_ts, True
        rows.append(
            {
                S.VENUE: VENUE_NAME,
                S.SYMBOL: str(ticker),
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: known_ts,
                S.EVENT_TS_IMPUTED: imputed,
                S.RESULT: result,
                S.SETTLEMENT_PRICE: _settlement_price(market, result),
            }
        )
    return rows


# --- candlesticks (D3 backfill, D-174) --------------------------------------

# The venue's bucket end, epoch seconds or ISO-8601.
_CANDLE_TS_KEYS = ("end_period_ts", "end_ts", "ts", "timestamp")
# Each price block is a dict of open/low/high/close (cents) — or, in the
# dollar-denominated shape the trade endpoint switched to (D-051), the same
# under a ``_dollars`` key. Both are accepted; the close is what is kept.
_CANDLE_BLOCKS = {
    S.YES_BID_CLOSE: (("yes_bid", False), ("yes_bid_dollars", True)),
    S.YES_ASK_CLOSE: (("yes_ask", False), ("yes_ask_dollars", True)),
    S.PRICE_CLOSE: (("price", False), ("price_dollars", True)),
}
_CANDLE_COUNT_KEYS = {S.VOLUME: ("volume", "volume_fp"), S.OPEN_INTEREST: ("open_interest", "open_interest_fp")}


def _candle_ts(candle: "dict[str, Any]") -> Optional[pd.Timestamp]:
    for key in _CANDLE_TS_KEYS:
        raw = candle.get(key)
        if raw in (None, "", 0):
            continue
        try:
            if isinstance(raw, (int, float)):
                return pd.Timestamp(float(raw), unit="s", tz="UTC")
            stamp = pd.Timestamp(str(raw))
        except (TypeError, ValueError):
            continue
        if stamp is pd.NaT:
            continue
        return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return None


def _candle_close(candle: "dict[str, Any]", column: str) -> Optional[int]:
    """The bucket's close for one price block, in cents; None when absent/empty."""
    for key, dollars in _CANDLE_BLOCKS[column]:
        block = candle.get(key)
        if block is None:
            continue
        raw = block.get("close") if isinstance(block, dict) else block
        if raw in (None, ""):
            continue
        cents = _as_cents(raw, dollars=dollars)
        if cents is None:
            continue
        value = int(round(cents))
        if _MIN_PRICE <= value <= _MAX_PRICE:
            return value
        # 0 and 100 are how the venue spells "no bid" / "no ask" in a bucket;
        # the schema keeps them null so "no quote" never reads as a price.
        return None
    return None


def _candle_count(candle: "dict[str, Any]", column: str) -> Optional[int]:
    raw = _first(candle, _CANDLE_COUNT_KEYS[column])
    if raw is None:
        return None
    try:
        value = int(round(float(raw)))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def normalize_candles(
    market_ticker: str, candles: "list[dict[str, Any]]", receipt_epoch: float
) -> "list[dict[str, Any]]":
    """Candlestick payloads -> one row per bucket, on the VENUE's clock.

    This channel is backfilled from the venue's history (D-174), never
    streamed, so ``known_ts`` cannot honestly be "when our poll retrieved
    it" — a backfill retrieves months of buckets in one afternoon, and a
    ``known_ts`` of that afternoon would make every bucket unknowable to a
    point-in-time read at any time before it. The earliest anyone could have
    known a bucket is its end on the venue's clock, so ``event_ts`` and
    ``known_ts`` are both that instant and ``event_ts_imputed`` is False.
    The cost of that choice is stated where it bites: this channel carries no
    polling latency, so a study on it sees quotes a live poller would have
    seen up to a cadence later — the reason the channel is research-only and
    fills from it need RULES §3's D3 rule amended, not assumed.

    A bucket with no timestamp is SKIPPED and COUNTED; a bucket with no bid,
    ask or trade carries nulls there. ``receipt_epoch`` is kept in the
    signature for symmetry with the other normalizers and for the diagnostic
    latch; it does not enter any row.
    """
    del receipt_epoch  # the venue clock is the clock here — see the docstring
    rows: "list[dict[str, Any]]" = []
    for candle in candles:
        if not isinstance(candle, dict):
            _note_shape("candle", type(candle).__name__, f"expected a dict, got {type(candle).__name__}")
            continue
        ts = _candle_ts(candle)
        if ts is None:
            _note_shape("candle", sorted(candle), f"no bucket timestamp; observed keys={sorted(candle)}")
            continue
        rows.append(
            {
                S.VENUE: VENUE_NAME,
                S.SYMBOL: str(market_ticker),
                S.EVENT_TS: ts,
                S.KNOWN_TS: ts,
                S.EVENT_TS_IMPUTED: False,
                S.YES_BID_CLOSE: _candle_close(candle, S.YES_BID_CLOSE),
                S.YES_ASK_CLOSE: _candle_close(candle, S.YES_ASK_CLOSE),
                S.PRICE_CLOSE: _candle_close(candle, S.PRICE_CLOSE),
                S.VOLUME: _candle_count(candle, S.VOLUME),
                S.OPEN_INTEREST: _candle_count(candle, S.OPEN_INTEREST),
            }
        )
    return rows
