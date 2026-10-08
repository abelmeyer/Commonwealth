"""pandera schemas for District 1's research-cache tables (RULES §1 D1; SPEC §5).

Two channels are re-exported, not re-declared, from ``cornucopia.recorder.schemas``:
``trades`` and ``funding``. That is deliberate — the Round 20 charter's own
instruction is "columns matched to the recorder's trades schema where they
overlap so Arena code can read either", and the only way that is actually true
(rather than true until one schema drifts from the other) is to share the single
definition. ``d1_spot_bars_1m`` is new: nothing in the recorder streams a 1-minute
candle (it streams ticks; ``cornucopia/recorder/schemas.py`` has no bars channel),
so this is District 1's own contract, styled after ``districts.d2.schemas``.

Two-timestamp rule, applied to a 1-minute spot candle:

* ``event_ts`` — the bucket's CLOSE, not its start and not its open. The bucket
  boundary is ours (we choose the interval), so it is never imputed.
* ``known_ts`` — the close plus a stated, conservative latency for how long the
  venue's REST endpoint takes to actually serve the bucket (see
  ``districts.d1.kraken_source.CANDLE_LATENCY``) — a GUESS, per RULES §3's
  "conservative-only drift without an amendment" doctrine, the same posture
  ``districts.d2.datasource.PUBLICATION_LAG`` takes for a daily bar.
"""
from __future__ import annotations

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

from cornucopia.recorder import schemas as R

VENUE = R.VENUE
SYMBOL = R.SYMBOL
EVENT_TS = R.EVENT_TS
KNOWN_TS = R.KNOWN_TS
EVENT_TS_IMPUTED = R.EVENT_TS_IMPUTED

OPEN = "open"
HIGH = "high"
LOW = "low"
CLOSE = "close"
VOLUME = "volume"
TRADE_COUNT = "trade_count"

CHANNEL_D1_SPOT_BARS = "d1_spot_bars_1m"
#: Shared with the recorder's own live channels (see module docstring) — a
#: District 1 tribute reading through ``cornucopia.loaders.pit.PITLoader``
#: against the recorder's tape, or through ``districts.d1.store.D1CacheStore``
#: against this research cache, gets the identical column contract either way.
CHANNEL_D1_TRADES = R.CHANNEL_TRADES
CHANNEL_D1_FUNDING = R.CHANNEL_FUNDING

#: London Strategic Edge 1-second candles (Round 20 charter, W20; D-134,
#: D-191, D-209; docs/lse-site-map-2026-09-07.md). Deliberately mapped to the
#: SAME ``D1_SPOT_BARS_SCHEMA`` object as ``CHANNEL_D1_SPOT_BARS`` below — the
#: charter's own words are "columns aligned with W17's candle schema so Arena
#: code reads either", and the only way that stays true rather than drifting
#: is to share the one schema, not declare a second one that merely looks the
#: same today. A distinct CHANNEL key (not the Kraken one) because the venue
#: differs and the row count differs by three orders of magnitude — mixing
#: 1-second LSE rows into the 1-minute Kraken cache file would silently change
#: what "one row" means for anything already reading that channel.
CHANNEL_D1_LSE_BARS_1S = "d1_lse_bars_1s"
#: LSE's raw tick tape (docs/lse-site-map-2026-09-07.md line 38: "a tick is
#: symbol, price, bid, ask, volume, timestamp, name, replay — top of book, no
#: depth, no trade/quote flag, no venue field"). Not the recorder's own
#: ``trades`` schema: a print here has no side and no trade id, so forcing it
#: into ``TRADES_SCHEMA`` would either fabricate a side or loosen that
#: schema's own contract for every other channel that shares it.
CHANNEL_D1_LSE_TICKS = "d1_lse_ticks"

PRICE = "price"
BID = "bid"
ASK = "ask"
SIZE = "size"

_UTC_TS = "datetime64[ns, UTC]"

LSE_TICKS_SCHEMA = pa.DataFrameSchema(
    {
        VENUE: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        # LSE's own tape always carries a timestamp on the print (it is a
        # historical tick export, not a live feed with gaps to impute over),
        # so this is always False here — kept as a column, not dropped,
        # purely so a reader that already knows the recorder's shared
        # ``_COMMON`` columns needs no special case for this one channel.
        EVENT_TS_IMPUTED: pa.Column(bool, nullable=False),
        PRICE: pa.Column(float, pa.Check.gt(0), nullable=False),
        BID: pa.Column(float, pa.Check.gt(0), nullable=True),
        ASK: pa.Column(float, pa.Check.gt(0), nullable=True),
        SIZE: pa.Column(float, pa.Check.ge(0), nullable=False),
    },
    strict=True,
    coerce=True,
    ordered=False,
)

D1_SPOT_BARS_SCHEMA = pa.DataFrameSchema(
    {
        VENUE: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        OPEN: pa.Column(float, pa.Check.gt(0), nullable=False),
        HIGH: pa.Column(float, pa.Check.gt(0), nullable=False),
        LOW: pa.Column(float, pa.Check.gt(0), nullable=False),
        CLOSE: pa.Column(float, pa.Check.gt(0), nullable=False),
        # 0 is a legitimate bucket volume from Kraken's own OHLC feed (a
        # bucket the endpoint still emits with no trade in it); ge(0), not gt(0).
        VOLUME: pa.Column(float, pa.Check.ge(0), nullable=False),
        TRADE_COUNT: pa.Column(int, pa.Check.ge(0), nullable=False),
    },
    checks=[
        pa.Check(
            lambda df: (df[HIGH] >= df[[OPEN, CLOSE, LOW]].max(axis=1))
            & (df[LOW] <= df[[OPEN, CLOSE, HIGH]].min(axis=1)),
            error="high/low must bound open/close",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

SCHEMAS = {
    CHANNEL_D1_SPOT_BARS: D1_SPOT_BARS_SCHEMA,
    CHANNEL_D1_TRADES: R.TRADES_SCHEMA,
    CHANNEL_D1_FUNDING: R.FUNDING_SCHEMA,
    CHANNEL_D1_LSE_BARS_1S: D1_SPOT_BARS_SCHEMA,
    CHANNEL_D1_LSE_TICKS: LSE_TICKS_SCHEMA,
}


def validate(channel: str, df):
    """Validate a dataframe against one District 1 research-cache channel's schema."""
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)
