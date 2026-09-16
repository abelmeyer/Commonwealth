"""Canonical pandera schemas for recorded market data (SPEC §5).

Every recorded table carries the two-timestamp pair:

* ``event_ts`` — the exchange/source time of the event.
* ``known_ts`` — the time we could first have known it (feed receipt time).

**All downstream features must compute on ``known_ts``, never ``event_ts`` alone.**
The recorder faithfully stores both; when a venue omits an exchange timestamp we
impute ``event_ts = known_ts`` and set ``event_ts_imputed = True`` so the loss of
information is explicit and auditable rather than silent.

These schemas are the contract enforced by the lookahead audit suite
(``tests/lookahead/test_schema_contracts.py``, audit #4 in SPEC §5) and by the
nightly QC job. Any ``cornucopia/`` change that breaks them must fail CI.
"""
from __future__ import annotations

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

# --- shared column names (single source of truth; imported by normalize.py) ---
VENUE = "venue"
SYMBOL = "symbol"
EVENT_TS = "event_ts"
KNOWN_TS = "known_ts"
EVENT_TS_IMPUTED = "event_ts_imputed"

# book / trade specifics
SIDE = "side"
PRICE = "price"
SIZE = "size"
IS_SNAPSHOT = "is_snapshot"
TRADE_ID = "trade_id"

# funding specifics
FUNDING_RATE = "funding_rate"
MARK_PRICE = "mark_price"
NEXT_FUNDING_TS = "next_funding_ts"

# open interest specifics
OPEN_INTEREST = "open_interest"

# resolution specifics (D3)
RESULT = "result"
SETTLEMENT_PRICE = "settlement_price"

# candle specifics (D3 backfill, D-174): the venue's 1-minute top-of-book
# summary, in YES cents like every other Kalshi price.
YES_BID_CLOSE = "yes_bid_close"
YES_ASK_CLOSE = "yes_ask_close"
PRICE_CLOSE = "price_close"
VOLUME = "volume"

CHANNEL_BOOK = "book_l2"
CHANNEL_TRADES = "trades"
CHANNEL_FUNDING = "funding"
CHANNEL_OPEN_INTEREST = "open_interest"

# D3 (Kalshi) channels. Snapshot-based REST polling, not deltas — see
# cornucopia/kalshi/. Prices are integer cents on the YES contract's [1, 99]
# range; sides are the venue's own yes/no, recorded raw (any bid/ask or
# implied-probability transform is a feature, not a recording concern).
CHANNEL_KALSHI_BOOK = "kalshi_book"
CHANNEL_KALSHI_TRADES = "kalshi_trades"
# How a market ENDED — the outcome every D3 hypothesis is scored against
# (H8 calibration edges, H12 binary-market making). Books and trades say what
# the market believed; only this says what happened, and without it a D3
# tribute cannot be judged at all (D-151).
CHANNEL_KALSHI_RESOLUTIONS = "kalshi_resolutions"
KALSHI_SIDE_VALUES = ["yes", "no"]
# The venue's own settlement results. "void" covers a market cancelled or
# refunded rather than resolved; it is recorded, never dropped, because a
# voided market is a real event a strategy had a position through.
KALSHI_RESULT_VALUES = ["yes", "no", "void"]

_UTC_TS = "datetime64[ns, UTC]"

# Common columns shared by every recorded table. known_ts is the honest clock.
_COMMON = {
    VENUE: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
    SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
    EVENT_TS: pa.Column(_UTC_TS, nullable=False),
    KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
    EVENT_TS_IMPUTED: pa.Column(bool, nullable=False),
}


def _schema(extra: dict) -> "pa.DataFrameSchema":
    cols = dict(_COMMON)
    cols.update(extra)
    # strict=True: a column the normalizer did not intend is a contract breach.
    # coerce=True: enforce declared dtypes (e.g. tz-aware UTC) on write.
    return pa.DataFrameSchema(cols, strict=True, coerce=True, ordered=False)


BOOK_SCHEMA = _schema(
    {
        SIDE: pa.Column(str, pa.Check.isin(["bid", "ask"]), nullable=False),
        PRICE: pa.Column(float, pa.Check.gt(0), nullable=False),
        # size == 0 is a valid level-removal delta; negative is impossible.
        SIZE: pa.Column(float, pa.Check.ge(0), nullable=False),
        IS_SNAPSHOT: pa.Column(bool, nullable=False),
    }
)

TRADES_SCHEMA = _schema(
    {
        TRADE_ID: pa.Column(str, nullable=True),  # some venues omit a stable id
        SIDE: pa.Column(str, pa.Check.isin(["buy", "sell"]), nullable=False),
        PRICE: pa.Column(float, pa.Check.gt(0), nullable=False),
        SIZE: pa.Column(float, pa.Check.gt(0), nullable=False),
    }
)

FUNDING_SCHEMA = _schema(
    {
        FUNDING_RATE: pa.Column(float, nullable=False),
        MARK_PRICE: pa.Column(float, pa.Check.gt(0), nullable=True),
        NEXT_FUNDING_TS: pa.Column(_UTC_TS, nullable=True),
    }
)

OPEN_INTEREST_SCHEMA = _schema(
    {
        OPEN_INTEREST: pa.Column(float, pa.Check.ge(0), nullable=False),
    }
)

KALSHI_BOOK_SCHEMA = _schema(
    {
        SIDE: pa.Column(str, pa.Check.isin(KALSHI_SIDE_VALUES), nullable=False),
        PRICE: pa.Column(int, [pa.Check.ge(1), pa.Check.le(99)], nullable=False),
        SIZE: pa.Column(int, pa.Check.ge(0), nullable=False),
        IS_SNAPSHOT: pa.Column(bool, nullable=False),
    }
)

KALSHI_TRADES_SCHEMA = _schema(
    {
        TRADE_ID: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SIDE: pa.Column(str, pa.Check.isin(KALSHI_SIDE_VALUES), nullable=False),  # taker side
        PRICE: pa.Column(int, [pa.Check.ge(1), pa.Check.le(99)], nullable=False),  # yes_price
        SIZE: pa.Column(int, pa.Check.ge(1), nullable=False),  # contracts
    }
)

KALSHI_RESOLUTIONS_SCHEMA = _schema(
    {
        RESULT: pa.Column(str, pa.Check.isin(KALSHI_RESULT_VALUES), nullable=False),
        # What the YES contract settled at, in the same integer cents as the
        # book and trade prices: 100 for a YES resolution, 0 for NO. Nullable
        # because a voided market has no settlement price, and inventing 0 for
        # one would make a refund indistinguishable from a loss.
        # float64, not int64 and not pandas' nullable `Int64` — and both halves
        # of that are load-bearing (D-165, then D-181).
        #
        # A plain `int` reads as int64, which with coerce=True cannot hold a
        # void market's null: validation failed, the poller's per-series
        # isolation dropped every resolution in that batch, and one voided
        # market would have blinded the channel every D3 tribute is judged on
        # (D-165). The fix was pandas' nullable `Int64` — which pandera accepts
        # and **ArcticDB cannot store at all**: its normalizer handles numpy
        # dtypes only and raises "Cannot interpret 'Int64Dtype()' as a data
        # type". Nothing caught it for two days because no resolution had ever
        # been written successfully (D-167 kept the count at zero), so the very
        # first real write — the 2026-09-16 backfill — was also the first test.
        # float64 is what "an integer-valued quantity that may be absent" looks
        # like in a numpy-only store: NaN is the absence, never 0, and every
        # value here is far inside float64's exact-integer range.
        SETTLEMENT_PRICE: pa.Column(float, [pa.Check.ge(0), pa.Check.le(100)], nullable=True),
    }
)

# Kalshi CANDLESTICKS — deliberately NOT in ``SCHEMAS`` below. The recorder
# registry is read by storage, QC and the nightly audit as the list of feeds
# that stream continuously (D-161), and candles are never streamed: they are
# BACKFILLED from the venue's history endpoint (``cornucopia/kalshi/backfill``,
# D-174) into their own registry and their own store. Prices are the CLOSE of
# each 1-minute bucket; a bucket with no bid, no ask or no trade carries a
# null there, never a 0 — "no quote" and "a quote at zero" are different
# facts. ``known_ts`` on this channel is the bucket's end on the VENUE's
# clock, the earliest anyone could have known it; the backfill module says
# why that is the honest choice for history and why it makes the channel
# research-only.
KALSHI_CANDLES_SCHEMA = _schema(
    {
        # float64 for the same reason as SETTLEMENT_PRICE above (D-181): every
        # one of these is absent in some bucket — no bid, no ask, no trade — and
        # the store holds numpy dtypes only. NaN is the absence.
        YES_BID_CLOSE: pa.Column(float, [pa.Check.ge(1), pa.Check.le(99)], nullable=True),
        YES_ASK_CLOSE: pa.Column(float, [pa.Check.ge(1), pa.Check.le(99)], nullable=True),
        PRICE_CLOSE: pa.Column(float, [pa.Check.ge(1), pa.Check.le(99)], nullable=True),
        VOLUME: pa.Column(float, pa.Check.ge(0), nullable=True),
        OPEN_INTEREST: pa.Column(float, pa.Check.ge(0), nullable=True),
    }
)

SCHEMAS = {
    CHANNEL_BOOK: BOOK_SCHEMA,
    CHANNEL_TRADES: TRADES_SCHEMA,
    CHANNEL_FUNDING: FUNDING_SCHEMA,
    CHANNEL_OPEN_INTEREST: OPEN_INTEREST_SCHEMA,
    CHANNEL_KALSHI_BOOK: KALSHI_BOOK_SCHEMA,
    CHANNEL_KALSHI_TRADES: KALSHI_TRADES_SCHEMA,
    CHANNEL_KALSHI_RESOLUTIONS: KALSHI_RESOLUTIONS_SCHEMA,
}


def validate(channel: str, df):
    """Validate a dataframe of records against its channel schema.

    Raises ``pandera.errors.SchemaError`` on any breach. Used by the storage
    layer before every write and by the lookahead / QC suites.
    """
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)
