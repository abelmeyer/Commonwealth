"""London Strategic Edge 1-second crypto candles (and, optionally, the raw
tick tape) -> District 1's research cache (Round 20 charter, W20; D-134,
D-191, D-209; docs/lse-site-map-2026-09-07.md).

**Why this exists, and what it is not.** The operator asked for
second-by-second crypto data (2026-09-29); the LSE key already serves
1-second candles and the raw tick tape for crypto back to 2017-08-17
(docs/lse-site-map-2026-09-07.md, "Second by second: what is true and what is
not"). Two hard caveats carry over from that document and from D-134's probe,
unchanged by anything in this file:

* **No venue field.** LSE's crypto catalog has ``source: ""`` (D-134); a
  print here is not attributed to Kraken, Coinbase, or anywhere else until
  C23 (this branch's other new tool, ``tools/lse_venue_check.py``) matches it
  against our own recorded Kraken trades. Every row this module writes
  therefore carries ``venue="lse"`` -- never ``"kraken"`` -- in its own
  ``ResearchCache(source="lse")`` tree, ``data/research-cache/lse/``,
  separate from ``districts.d1.kraken_source``'s ``.../kraken/``. Nothing
  here decides that LSE *is* Kraken's tape; C23 is the only thing that can,
  and per the site map's own words, "Nothing is stored [as Kraken-attributed]
  until MATCH" -- this cache is the *pre*-match evidence C23 reads, not a
  finding.
* **No order-book depth.** This is a price history, never a fill history --
  the Arena's L2 fill simulation (RULES §3) cannot read it and nothing here
  tries to feed it one.

Two-timestamp rule, for a 1-second candle exactly as
``districts.d1.kraken_source``'s docstring states it for Kraken's 1-minute
one:

* ``event_ts`` -- the bucket's CLOSE. The bucket boundary is ours (LSE
  serves the bucket; we choose which edge to trust as "the" close), so it is
  never imputed.
* ``known_ts`` -- the close plus :data:`LSE_CANDLE_LATENCY`, a stated,
  conservative GUESS (RULES §3: "conservative-only drift without an
  amendment") for how long LSE's REST endpoint takes to actually serve a
  bucket that just closed -- not zero, not measured, the same posture
  Kraken's own ``CANDLE_LATENCY`` and ``districts.d2.datasource.
  PUBLICATION_LAG`` take until a real figure replaces them.

**Locked holdout, refused at the source.** RULES §1's D1 forward boundary is
tribute-relative (a registered tribute's own timestamp), so nothing below can
know it without one -- the enforcement point for a *registered* read stays
``districts.d1.store.D1CacheStore.for_tribute``, exactly as it is for Kraken
(that module's own docstring). What this module refuses on its own, before
any network call, mirrors that same "checked BEFORE the read is touched"
posture one layer up: an optional ``holdout`` argument is checked first
(defense in depth for a caller that already has one), and every fetch
refuses a window that reaches into the future outright -- the one holdout
boundary every source shares, tribute or not, RULES-registered or purely
exploratory.

**What is genuinely unverified** (the vendor's site is blocked from this
container; docs/lse-site-map-2026-09-07.md's own "How this was checked"
section):

1. The exact SDK symbol spelling for crypto pairs (:data:`SYMBOL_CODES`
   below) is read off the site map's prose ("BTC/USD 4.1B ticks") and is a
   GUESS.
2. Whether ``client.candles(symbol, "1s", start=, end=)`` is the SDK's real
   keyword contract (``lse_client.LSEClient.candles``'s own docstring) is a
   GUESS -- the probe only ever called ``candles(sym, "1d", limit=5,
   order="desc")``.
3. Whether 1-second candles reach all the way back to 2017-08-17 or only a
   trailing window is the exact question docs/lse-site-map-2026-09-07.md
   leaves open ("the site's own backtester page says 'intraday resolutions
   from 1 minute'").

All three are exactly what the proposed smoke-test runner action (this
worker's final report, not a change in this branch) is for: one real call,
one BTC-USD day, against the home node's key.
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional, Sequence

import pandas as pd

from . import schemas as S
from .lse_client import LSEClient

log = logging.getLogger("districts.d1.lse_source")

#: District 1's canonical symbol -> LSE's own crypto symbol spelling.
#: UNVERIFIED (site blocked; see module docstring, point 1) -- the proposed
#: smoke test is the first real confirmation.
SYMBOL_CODES = {
    "BTC-USD": "BTC/USD",
    "ETH-USD": "ETH/USD",
    "SOL-USD": "SOL/USD",
}

#: GUESS, conservative (RULES §3): the gap between a 1-second candle's close
#: and the moment LSE's REST endpoint actually serves it. Wider than Kraken's
#: own 5s guess (``kraken_source.CANDLE_LATENCY``) because LSE is a
#: third-party aggregator re-serving a tape it does not itself generate, not
#: the venue -- there is at least one extra hop this guess must cover.
LSE_CANDLE_LATENCY = pd.Timedelta(seconds=10)

#: GUESS, conservative: REST fetch latency for a tick already stamped on
#: LSE's own tape clock (mirrors ``kraken_source.TRADE_LATENCY``'s posture).
LSE_TICK_LATENCY = pd.Timedelta(seconds=5)

#: New channels, the bars one sharing ``districts.d1.schemas.
#: D1_SPOT_BARS_SCHEMA`` verbatim (same columns, same dtypes) so Arena code
#: that reads one 1-minute-bars channel reads this 1-second one identically
#: -- see ``schemas.py``'s own comment on ``CHANNEL_D1_LSE_BARS_1S``.
CHANNEL_LSE_BARS_1S = S.CHANNEL_D1_LSE_BARS_1S
CHANNEL_LSE_TICKS = S.CHANNEL_D1_LSE_TICKS

#: Hard stop so a vendor bug (a page that never advances, or a caller passing
#: a start/end many years wide) cannot loop forever.
MAX_DAYS_PER_CALL = 4000


def _symbol_code(symbol: str) -> str:
    code = SYMBOL_CODES.get(symbol)
    if code is None:
        raise ValueError(f"no LSE symbol code for {symbol!r}; add it to lse_source.SYMBOL_CODES")
    return code


def _day_bounds(day: pd.Timestamp) -> "tuple[pd.Timestamp, pd.Timestamp]":
    start = day.normalize()
    return start, start + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)


def _refuse_future(end: pd.Timestamp) -> None:
    """The one holdout boundary every source shares: nobody may read the
    future. Checked before any network call -- "refused at the source", the
    same posture as the explicit ``holdout`` check below, for the one case
    that needs no tribute or manifest to know about.
    """
    now = pd.Timestamp.now(tz="UTC")
    if end > now:
        raise ValueError(f"refusing: end {end} is in the future (now={now})")


def bars_to_frame(venue: str, symbol: str, rows: "Sequence[Any]") -> pd.DataFrame:
    """LSE's raw 1-second candle rows -> a schema-validated bars frame.

    ASSUMED row shape (site blocked; see module docstring, unverified point
    2): a mapping with ``time``/``timestamp`` (the bucket's START, unix
    seconds or an ISO string) and ``open``/``high``/``low``/``close``/
    ``volume`` -- the same shape ``tools/lse_probe.py``'s own ``head()``
    helper prints for every other catalog/candles call this SDK already
    serves. A 1-second bucket's start and close differ by exactly one second.
    """
    if not rows:
        return pd.DataFrame(columns=list(S.D1_SPOT_BARS_SCHEMA.columns))
    records = []
    for row in rows:
        raw_ts = row.get("time", row.get("timestamp"))
        start = (
            pd.Timestamp(raw_ts, unit="s", tz="UTC")
            if isinstance(raw_ts, (int, float))
            else pd.Timestamp(raw_ts, tz="UTC")
        )
        event_ts = start + pd.Timedelta(seconds=1)
        records.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: event_ts + LSE_CANDLE_LATENCY,
                S.OPEN: float(row["open"]),
                S.HIGH: float(row["high"]),
                S.LOW: float(row["low"]),
                S.CLOSE: float(row["close"]),
                S.VOLUME: float(row.get("volume", 0.0) or 0.0),
                S.TRADE_COUNT: int(row.get("trade_count", 0) or 0),
            }
        )
    df = pd.DataFrame.from_records(records)
    return S.validate(CHANNEL_LSE_BARS_1S, df)


def ticks_to_frame(venue: str, symbol: str, rows: "Sequence[Any]") -> pd.DataFrame:
    """LSE's raw tick rows -> a schema-validated tick frame.

    Documented tick schema (docs/lse-site-map-2026-09-07.md, "Tick history"
    row): ``symbol, price, bid, ask, volume, timestamp, name, replay`` -- top
    of book, no depth, no side, no venue. ``name``/``replay`` are the SDK's
    own replay-session bookkeeping and carry nothing this schema keeps.
    """
    schema = S.SCHEMAS[CHANNEL_LSE_TICKS]
    if not rows:
        return pd.DataFrame(columns=list(schema.columns))
    records = []
    for row in rows:
        raw_ts = row.get("timestamp")
        event_ts = (
            pd.Timestamp(raw_ts, unit="s", tz="UTC")
            if isinstance(raw_ts, (int, float))
            else pd.Timestamp(raw_ts, tz="UTC")
        )
        records.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: event_ts + LSE_TICK_LATENCY,
                S.EVENT_TS_IMPUTED: False,
                S.PRICE: float(row["price"]),
                S.BID: float(row["bid"]) if row.get("bid") is not None else None,
                S.ASK: float(row["ask"]) if row.get("ask") is not None else None,
                S.SIZE: float(row.get("volume", 0.0) or 0.0),
            }
        )
    df = pd.DataFrame.from_records(records)
    return S.validate(CHANNEL_LSE_TICKS, df)


def fetch_bars_1s(
    client: LSEClient,
    venue: str,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    holdout: "Optional[Any]" = None,
    resume_since: "Optional[pd.Timestamp]" = None,
    progress: "Optional[Any]" = None,
) -> pd.DataFrame:
    """Every 1-second candle for ``symbol`` with ``event_ts`` in ``(start, end]``,
    fetched one UTC day at a time (charter: "paginated/chunked by day").

    ``holdout`` is an optional ``holdout.HoldoutBoundary`` -- checked before
    any network call if given (see module docstring, "Locked holdout, refused
    at the source"). ``resume_since`` continues a prior pull (pass the
    cache's own ``ResearchCache.resume_cursor``); the day it falls in is
    re-fetched and the write-side dedup on ``event_ts`` absorbs the overlap.
    """
    _refuse_future(end)
    if holdout is not None:
        holdout.check(start, end)
    code = _symbol_code(symbol)
    progress = progress or (lambda _msg: None)
    cursor = resume_since if resume_since is not None else start
    frames: "List[pd.DataFrame]" = []
    day = cursor.normalize()
    last_day = end.normalize()
    pages = 0
    while day <= last_day and pages < MAX_DAYS_PER_CALL:
        pages += 1
        day_start, day_end = _day_bounds(day)
        rows = client.candles(code, "1s", day_start.isoformat(), day_end.isoformat())
        progress(f"  {symbol} bars 1s: day {day.date()} rows={len(rows) if rows else 0}")
        if rows:
            frame = bars_to_frame(venue, symbol, rows)
            windowed = frame[(frame[S.EVENT_TS] > start) & (frame[S.EVENT_TS] <= end)]
            if not windowed.empty:
                frames.append(windowed)
        day += pd.Timedelta(days=1)
    if not frames:
        return pd.DataFrame(columns=list(S.D1_SPOT_BARS_SCHEMA.columns))
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=[S.EVENT_TS], keep="last")
    return out.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


def fetch_ticks(
    client: LSEClient,
    venue: str,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    holdout: "Optional[Any]" = None,
    resume_since: "Optional[pd.Timestamp]" = None,
    progress: "Optional[Any]" = None,
) -> pd.DataFrame:
    """The raw tick tape for ``symbol`` in ``(start, end]``, one day at a
    time, via ``client.history(symbol, ...)`` (docs/lse-site-map-2026-09-07.md,
    "the raw tick tape by Parquet export"). Optional -- most Arena/QC use is
    served by :func:`fetch_bars_1s`; this exists because the charter names
    the tick tape explicitly ("and optionally the tick tape").
    """
    _refuse_future(end)
    if holdout is not None:
        holdout.check(start, end)
    code = _symbol_code(symbol)
    progress = progress or (lambda _msg: None)
    cursor = resume_since if resume_since is not None else start
    frames: "List[pd.DataFrame]" = []
    day = cursor.normalize()
    last_day = end.normalize()
    pages = 0
    while day <= last_day and pages < MAX_DAYS_PER_CALL:
        pages += 1
        day_start, day_end = _day_bounds(day)
        rows = client.history(code, day_start.isoformat(), day_end.isoformat())
        progress(f"  {symbol} ticks: day {day.date()} rows={len(rows) if rows else 0}")
        if rows:
            frame = ticks_to_frame(venue, symbol, rows)
            windowed = frame[(frame[S.EVENT_TS] > start) & (frame[S.EVENT_TS] <= end)]
            if not windowed.empty:
                frames.append(windowed)
        day += pd.Timedelta(days=1)
    schema = S.SCHEMAS[CHANNEL_LSE_TICKS]
    if not frames:
        return pd.DataFrame(columns=list(schema.columns))
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=[S.EVENT_TS, S.PRICE], keep="last")
    return out.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


__all__ = [
    "CHANNEL_LSE_BARS_1S",
    "CHANNEL_LSE_TICKS",
    "LSE_CANDLE_LATENCY",
    "LSE_TICK_LATENCY",
    "MAX_DAYS_PER_CALL",
    "SYMBOL_CODES",
    "bars_to_frame",
    "fetch_bars_1s",
    "fetch_ticks",
    "ticks_to_frame",
]
