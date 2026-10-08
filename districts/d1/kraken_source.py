"""Kraken spot history -> District 1's research cache (Round 20 charter, D-036).

Kraken is the venue District 1 already trades and records live from the home
node (D-035/D-036 close a venue question ``docs/D-006-venue-analysis.md`` had
left open when it was written for New York; D-034 re-opened it and D-036 is the
final ratification: "account venue = Kraken; recording = Kraken spot ... from
the home node"). This module pulls what the live recorder does not have --
history from BEFORE recording started -- which is exactly the "pre-recording
historical window" RULES §1's D1 clause is about; see ``districts.d1.store``
for how the crystallized holdout applies to it once a tribute names one.

Two-timestamp rule, applied to Kraken's two public feeds:

* **OHLC candle.** Kraken's own ``time`` field is the bucket's START; the
  schema's ``event_ts`` here is the bucket's CLOSE (``start + interval``),
  because a candle's OHLC values are only true once the bucket has finished --
  using the start would claim to know the close before it happened.
  ``known_ts`` adds ``CANDLE_LATENCY``, a stated conservative guess (RULES §3:
  "conservative-only drift without an amendment") for how long after a bucket
  closes the venue's REST endpoint actually serves it -- not zero, and not
  measured yet, the same posture ``districts.d2.datasource.PUBLICATION_LAG``
  takes for a daily bar until a real figure replaces it.
* **Trade.** ``event_ts`` is the venue's own trade timestamp -- Kraken trades
  always carry one, so ``event_ts_imputed`` is always ``False`` here.
  ``known_ts`` adds ``TRADE_LATENCY``, the same style of stated guess for REST
  fetch latency.

Kraken answers a rate limit or a bad request with HTTP 200 and a populated
``error`` array; the retry/backoff loop for that lives in
``kraken_client.KrakenClient``, not here.
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional, Sequence

import pandas as pd

from . import schemas as S
from .kraken_client import KrakenClient

log = logging.getLogger("districts.d1.kraken_source")

#: Kraken's canonical pair codes for the D1 universe (config/d1_universe.yaml).
#: An explicit map, not a derived transform: Kraken's asset codes (XBT for
#: BTC, historical X/Z prefixes on the *response* keys) are a naming quirk,
#: not a pattern worth encoding as a rule.
PAIR_CODES = {
    "BTC-USD": "XBTUSD",
    "ETH-USD": "ETHUSD",
    "SOL-USD": "SOLUSD",
}

#: GUESS, stated and conservative (RULES §3): the gap between a 1-minute
#: candle's close and the moment Kraken's public OHLC endpoint actually serves
#: it. Replace with a measured value if this is ever calibrated the way
#: Amendment 4 replaced the D1 cost guesses with measured spreads.
CANDLE_LATENCY = pd.Timedelta(seconds=5)

#: GUESS, conservative: REST fetch latency for a trade print already stamped
#: on the venue's own clock.
TRADE_LATENCY = pd.Timedelta(seconds=2)

#: Hard stop on pagination so a client/venue bug (a ``last`` cursor that keeps
#: changing but never reaches ``end``) cannot loop forever.
MAX_PAGES_PER_CALL = 5000

#: How far past the requested ``since`` the first OHLC bar may start before the
#: pull is refused. Kraken's OHLC endpoint serves only about the most recent 720
#: intervals whatever ``since`` says; a first page that starts much later than
#: asked means history was cut, not that the market was quiet.
OHLC_DEPTH_SLACK_INTERVALS = 60


class KrakenOHLCDepthExceeded(RuntimeError):
    """The requested bar window is older than Kraken's OHLC endpoint serves."""


def _pair_code(symbol: str) -> str:
    pair = PAIR_CODES.get(symbol)
    if pair is None:
        raise ValueError(f"no Kraken pair code for {symbol!r}; add it to kraken_source.PAIR_CODES")
    return pair


def bars_to_frame(
    venue: str, symbol: str, rows: "Sequence[Sequence[Any]]", interval_minutes: int
) -> pd.DataFrame:
    """Kraken's raw OHLC rows -> a schema-validated District 1 bars frame."""
    if not rows:
        return pd.DataFrame(columns=list(S.D1_SPOT_BARS_SCHEMA.columns))
    interval = pd.Timedelta(minutes=interval_minutes)
    records = []
    for row in rows:
        start = pd.Timestamp(int(row[0]), unit="s", tz="UTC")
        event_ts = start + interval
        records.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: event_ts + CANDLE_LATENCY,
                S.OPEN: float(row[1]),
                S.HIGH: float(row[2]),
                S.LOW: float(row[3]),
                S.CLOSE: float(row[4]),
                S.VOLUME: float(row[6]),
                S.TRADE_COUNT: int(row[7]) if len(row) > 7 and row[7] is not None else 0,
            }
        )
    df = pd.DataFrame.from_records(records)
    return S.validate(S.CHANNEL_D1_SPOT_BARS, df)


def trades_to_frame(venue: str, symbol: str, rows: "Sequence[Sequence[Any]]") -> pd.DataFrame:
    """Kraken's raw Trades rows -> a schema-validated District 1 trades frame."""
    trades_schema = S.SCHEMAS[S.CHANNEL_D1_TRADES]
    if not rows:
        return pd.DataFrame(columns=list(trades_schema.columns))
    records = []
    for row in rows:
        event_ts = pd.Timestamp(float(row[2]), unit="s", tz="UTC")
        side = "buy" if str(row[3]) == "b" else "sell"
        trade_id = str(row[6]) if len(row) > 6 and row[6] not in (None, "") else None
        records.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: event_ts + TRADE_LATENCY,
                S.EVENT_TS_IMPUTED: False,
                "trade_id": trade_id,
                "side": side,
                "price": float(row[0]),
                "size": float(row[1]),
            }
        )
    df = pd.DataFrame.from_records(records)
    return S.validate(S.CHANNEL_D1_TRADES, df)


def fetch_bars(
    client: KrakenClient,
    venue: str,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    interval_minutes: int = 1,
    resume_since: Optional[int] = None,
    progress: Optional[Any] = None,
) -> pd.DataFrame:
    """Every 1-minute bar for ``symbol`` with ``event_ts`` in ``(start, end]``.

    ``resume_since`` is a Kraken ``last`` cursor (unix seconds) -- pass the
    cache's own resume cursor (``ResearchCache.resume_cursor``) to continue a
    prior pull without re-walking history already on disk.
    """
    pair = _pair_code(symbol)
    since = resume_since if resume_since is not None else int(start.timestamp()) - 1
    frames: "List[pd.DataFrame]" = []
    last_seen: Optional[int] = None
    for page in range(MAX_PAGES_PER_CALL):
        rows, last = client.ohlc(pair, interval_minutes=interval_minutes, since=since)
        if progress is not None:
            progress(f"  {symbol} bars: page {page + 1} since={since} -> last={last} rows={len(rows)}")
        if not rows:
            break
        if page == 0:
            earliest = min(int(r[0]) for r in rows)
            if earliest > since + OHLC_DEPTH_SLACK_INTERVALS * interval_minutes * 60:
                # Caching these bars would move the resume cursor past the
                # gap for good, so refuse before anything is written.
                raise KrakenOHLCDepthExceeded(
                    f"{symbol}: asked for bars from {pd.Timestamp(since, unit='s', tz='UTC')} but Kraken's "
                    f"OHLC endpoint starts at {pd.Timestamp(earliest, unit='s', tz='UTC')} (it serves only "
                    "~720 recent intervals). Build older bars from the trades channel or Kraken's "
                    "downloadable OHLCVT archive."
                )
        frame = bars_to_frame(venue, symbol, rows, interval_minutes)
        windowed = frame[(frame[S.EVENT_TS] > start) & (frame[S.EVENT_TS] <= end)]
        if not windowed.empty:
            frames.append(windowed)
        if last is None or last == since or last == last_seen:
            break
        last_seen = last
        since = last
        if pd.Timestamp(int(last), unit="s", tz="UTC") >= end:
            break
    if not frames:
        return pd.DataFrame(columns=list(S.D1_SPOT_BARS_SCHEMA.columns))
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=[S.EVENT_TS], keep="last")
    return out.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


def fetch_trades(
    client: KrakenClient,
    venue: str,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    resume_since: Optional[str] = None,
    progress: Optional[Any] = None,
) -> pd.DataFrame:
    """Every trade for ``symbol`` with ``event_ts`` in ``(start, end]``.

    ``resume_since`` is a Kraken ``last`` cursor (nanosecond string) -- see
    :func:`fetch_bars` for the resumability contract this mirrors.
    """
    pair = _pair_code(symbol)
    since = resume_since if resume_since is not None else str(int(start.timestamp() * 1e9))
    frames: "List[pd.DataFrame]" = []
    last_seen: Optional[str] = None
    for page in range(MAX_PAGES_PER_CALL):
        rows, last = client.trades(pair, since=since)
        if progress is not None:
            progress(f"  {symbol} trades: page {page + 1} since={since} -> last={last} rows={len(rows)}")
        if not rows:
            break
        frame = trades_to_frame(venue, symbol, rows)
        windowed = frame[(frame[S.EVENT_TS] > start) & (frame[S.EVENT_TS] <= end)]
        if not windowed.empty:
            frames.append(windowed)
        if last is None or last == since or last == last_seen:
            break
        last_seen = last
        since = last
        if pd.Timestamp(int(last) / 1e9, unit="s", tz="UTC") >= end:
            break
    trades_schema = S.SCHEMAS[S.CHANNEL_D1_TRADES]
    if not frames:
        return pd.DataFrame(columns=list(trades_schema.columns))
    out = pd.concat(frames, ignore_index=True)
    dedup_cols = ["trade_id"] if out["trade_id"].notna().all() else [S.EVENT_TS, "side", "price", "size"]
    out = out.drop_duplicates(subset=dedup_cols, keep="last")
    return out.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


__all__ = ["CANDLE_LATENCY", "KrakenOHLCDepthExceeded", "PAIR_CODES", "TRADE_LATENCY", "bars_to_frame", "fetch_bars", "fetch_trades", "trades_to_frame"]
