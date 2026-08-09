"""pandera schema for D2 daily equity bars (SPEC §4/§5).

Standalone, like ``cornucopia.edgar.schemas`` — deliberately NOT registered in
``cornucopia.recorder.schemas.SCHEMAS`` (that registry is the D1/D3 recorder's
channel contract, integrator-owned). Exported for whoever wires D2 bars into
the storage layer next.

The two-timestamp rule, applied to a daily bar:

* ``event_ts`` = the session's closing-bell timestamp (``NYSECalendar.
  session_close_utc``) — a full-day OHLC bar is only TRUE as of the close;
  using the session's midnight or open would claim knowledge of the day's
  high/low/close before they existed.
* ``known_ts`` = when a data vendor actually published the bar, which lags
  the close by some vendor-specific delay. ``known_ts >= event_ts`` always;
  the delay itself is a GUESS (``districts.d2.datasource.PUBLICATION_LAG``)
  until D-007 lands a real vendor with a documented latency.
"""
from __future__ import annotations

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

SYMBOL = "symbol"
VENUE = "venue"
EVENT_TS = "event_ts"
KNOWN_TS = "known_ts"
OPEN = "open"
HIGH = "high"
LOW = "low"
CLOSE = "close"
VOLUME = "volume"

CHANNEL_D2_BARS = "d2_daily_bars"

_UTC_TS = "datetime64[ns, UTC]"

D2_BARS_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        VENUE: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        OPEN: pa.Column(float, pa.Check.gt(0), nullable=False),
        HIGH: pa.Column(float, pa.Check.gt(0), nullable=False),
        LOW: pa.Column(float, pa.Check.gt(0), nullable=False),
        CLOSE: pa.Column(float, pa.Check.gt(0), nullable=False),
        VOLUME: pa.Column(float, pa.Check.ge(0), nullable=False),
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

SCHEMAS = {CHANNEL_D2_BARS: D2_BARS_SCHEMA}


def validate(channel: str, df):
    """Validate a dataframe of D2 daily bars against its schema.

    Mirrors ``cornucopia.edgar.schemas.validate`` / ``cornucopia.recorder.
    schemas.validate`` for consistency across the Cornucopia's channels.
    """
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)
