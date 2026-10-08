"""Backfill Kalshi's own history — settled outcomes, trades, 1-minute candles (D-174).

The poller records what the venue shows *now*: a book snapshot every cycle and
the trades since the last one. The venue also serves its past — every settled
market under a series, every trade a market ever printed, and candlesticks
summarising the top of book minute by minute. For the 15-minute crypto series
that is months of markets against the day or two our own tape holds, and it is
what lets T-0008's calibration question be asked on a real sample without
waiting for the tape to grow.

Three things this module is careful about, because each one is a way to lie:

* **Its own store and registry.** Rows land in ``kalshi_*_hist`` /
  ``kalshi_candles`` under ``BACKFILL_SCHEMAS`` in ``data/arctic-backfill``,
  never in the recorder's live channels: backfilled rows are on the VENUE's
  clock (below), and QC would otherwise report a channel that is never
  streamed as permanently silent (D-161).
* **The venue's clock, stated.** ``known_ts`` on a backfilled row is the
  venue's own timestamp — the bucket end, the trade's ``created_time``, the
  settlement instant — because a backfill run this afternoon that stamped
  every row with this afternoon would make the history unknowable to any
  point-in-time read before it. The cost is that these rows carry no polling
  latency; a study on them sees the venue's state up to a cadence before a
  live poller would have. That is why the channels are research-only and why
  fills from them wait on a RULES §3 amendment rather than being assumed.
* **A ledger, so history is fetched once.** ArcticDB appends; running the
  same window twice would double every row silently. Every run is recorded in
  ``backfill-ledger.jsonl`` and a window overlapping a recorded one is
  REFUSED unless ``--force``.

Per-market isolation as in the poller: a market whose history cannot be read
is counted as FAILED and named, the others continue, and the exit code says
whether anything failed. Read-only by construction — the client knows GET.

Two more lessons from backfill attempt four (D-200), a run that landed
KXBTC15M but counted 2,682 of its 2,848 markets FAILED on DNS failures and
TLS handshake/read timeouts, with KXETH15M/KXSOL15M never even starting:

* **A DNS hiccup or a dropped TLS handshake is retried**, with exponential
  backoff + jitter, bounded at a few attempts (``_is_transient`` /
  ``_retry_transient``). A real HTTP answer — a 404, a 4xx that is not 429 —
  is the venue's actual verdict and is never retried.
* **A run can be resumed — and resolutions and history are resumed
  SEPARATELY**, never re-fetched or re-written where the store already has
  them (ArcticDB only appends). The naive version of this — "skip any market
  already in ``kalshi_resolutions_hist``" — would have been wrong: outcomes
  are written for EVERY market before any per-market history (below), so
  every one of the 2,682 markets whose history failed still has a written
  resolution, and skipping on that alone would skip fetching their history
  forever. What actually says a market's history is complete is
  ``kalshi_candles``, the last thing this loop writes per market; a market
  with trades but no candles (also possible, mid-market failure) gets only
  its missing candles fetched, never a re-fetched, duplicated trades page.
  This lets a run killed partway (a runner's time limit, a persistent
  outage) pick back up without ``--force`` and without doubling anything.
  One series' hard failure, or an already-completed series in a chunked
  re-run, no longer aborts the series still owed.
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import socket
import ssl
import sys
import time
import urllib.error
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pandas as pd

from ..recorder import schemas as S
from . import normalize as N
from .backfill_schemas import (
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
    CHANNEL_KALSHI_TRADES_HIST,
)
from .client import is_rate_limited

log = logging.getLogger("kalshi.backfill")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARCTIC_URI = f"lmdb://{REPO_ROOT / 'data' / 'arctic-backfill'}"
DEFAULT_LEDGER_PATH = REPO_ROOT / "data" / "arctic-backfill" / "backfill-ledger.jsonl"
#: The series whose history is worth a backfill today: the 15-minute crypto
#: markets (D-162) settle ~96 times a day each, so a month is thousands of
#: outcomes. The economic series settle a few times a year.
DEFAULT_SERIES: "tuple[str, ...]" = ("KXBTC15M", "KXETH15M", "KXSOL15M")

_OPEN_KEYS = ("open_time", "open_ts")
_CLOSE_KEYS = ("close_time", "close_ts", "expiration_time")
#: Slack around a market's [open, close] so a print on the boundary is not missed.
_EDGE_SECONDS = 60


class BackfillOverlap(RuntimeError):
    """This window overlaps one the ledger says was already fetched."""


#: Network-level failures worth retrying because the SAME request stands a
#: real chance next time: the transport never got an answer at all. An
#: ``HTTPError`` is a ``URLError`` too, but it means the venue DID answer, so
#: it is judged on its status code (below), never swept in by class alone.
_TRANSIENT_TRANSPORT_ERRORS: "tuple[type, ...]" = (
    TimeoutError,  # covers socket.timeout, which is this class since Python 3.10
    ConnectionError,  # reset / refused / aborted
    socket.gaierror,  # DNS resolution failure
    ssl.SSLError,  # TLS handshake/record errors
    HTTPException,  # http.client-level transport faults
)


def _is_transient(exc: BaseException) -> bool:
    """True for a network hiccup worth retrying, false for the venue's actual answer.

    This is backfill attempt four's fix: the Mac's run counted 2,682 markets
    FAILED on DNS failures and TLS handshake/read timeouts, none of which
    ``KalshiClient`` retries (its own retry is scoped to 429/5xx, D-... — see
    ``is_rate_limited``) — the transport never reached the venue, so the same
    call is worth trying again. An ``HTTPError`` means a response DID come
    back: a 404 or other 4xx is the venue's real verdict, and a parse/schema
    error is a bug in what we asked for or in what it sent, so neither is
    retried — repeating either just spends the attempt budget on something
    a retry can never fix.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return is_rate_limited(exc)
    if isinstance(exc, urllib.error.URLError):
        return True
    if isinstance(exc, _TRANSIENT_TRANSPORT_ERRORS):
        return True
    # A fake transport (tests, or a future client) may raise a plain
    # exception carrying an HTTP-shaped `.code` or message; judge it the same
    # way the client itself judges rate limiting.
    return is_rate_limited(exc)


def _retry_transient(
    fn: Callable[[], Any],
    *,
    what: str,
    sleep: Callable[[float], None],
    max_attempts: int,
    base_delay: float,
    jitter: Callable[[], float],
) -> Any:
    """Call ``fn()``, retrying a TRANSIENT failure with exponential backoff + jitter.

    Bounded at ``max_attempts`` tries total (so ``max_attempts - 1`` retries).
    A non-transient error, or the budget being spent, is raised immediately —
    the caller's own per-market/per-series isolation decides what happens to
    it from there. ``sleep`` is injectable so tests never really wait.
    """
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classified by _is_transient
            if attempt + 1 >= max_attempts or not _is_transient(exc):
                raise
            delay = base_delay * (2 ** attempt) + jitter()
            attempt += 1
            log.warning(
                "backfill %s: transient %s: %s — retry %d/%d in %.1fs",
                what, type(exc).__name__, exc, attempt, max_attempts - 1, delay,
            )
            sleep(delay)


def _epoch(market: "dict[str, Any]", keys: Sequence[str]) -> Optional[int]:
    for key in keys:
        raw = market.get(key)
        if raw in (None, "", 0):
            continue
        try:
            if isinstance(raw, (int, float)):
                return int(raw)
            stamp = pd.Timestamp(str(raw))
        except (TypeError, ValueError):
            continue
        if stamp is pd.NaT:
            continue
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
        return int(stamp.timestamp())
    return None


def venue_clock(rows: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    """Move ``known_ts`` onto the venue's clock for backfilled rows.

    The live normalizers stamp ``known_ts`` with our poll, which is right for
    a poll. For history the earliest anyone could have known a trade or an
    outcome is the venue's own timestamp, so ``known_ts = event_ts`` wherever
    the venue gave one. A row whose ``event_ts`` was IMPUTED keeps the
    receipt stamp: we do not know when it happened, and inventing a venue
    time would hide exactly that.
    """
    for row in rows:
        if not row.get(S.EVENT_TS_IMPUTED, False):
            row[S.KNOWN_TS] = row[S.EVENT_TS]
    return rows


@dataclass
class SeriesStats:
    series: str
    start_ts: int = 0
    end_ts: int = 0
    markets: int = 0
    resolutions: int = 0
    trades: int = 0
    candles: int = 0
    #: Markets excluded from the resolutions WRITE because the store already
    #: has one (resume, D-200) — never a duplicate row. This does NOT imply
    #: the market's history is done: attempt three wrote every market's
    #: resolution before any per-market history, so a market can be resolved
    #: and still be missing trades/candles entirely.
    skipped_resolution_already_written: int = 0
    #: Markets excluded from the per-market trades/candles FETCH because the
    #: store already has candles for them — candles is the last thing this
    #: loop writes per market, so its presence means the market's history,
    #: not just its outcome, is complete.
    skipped_history_already_written: int = 0
    failed_markets: int = 0
    failures: List[str] = field(default_factory=list)
    #: failure exception class name -> count, so a report reads "3 URLError,
    #: 1 ValueError" instead of scanning ``failures`` by eye.
    failure_classes: Dict[str, int] = field(default_factory=dict)

    @property
    def fetched(self) -> int:
        """Markets whose history was attempted (and succeeded) this run."""
        return self.markets - self.skipped_history_already_written - self.failed_markets

    def line(self) -> str:
        return (
            f"backfill {self.series}: markets={self.markets} resolutions={self.resolutions} "
            f"trades={self.trades} candles={self.candles} FAILED_markets={self.failed_markets} "
            f"skipped_resolution_already_written={self.skipped_resolution_already_written} "
            f"skipped_history_already_written={self.skipped_history_already_written} fetched={self.fetched} "
            f"failure_classes={self.failure_classes}"
        )

    def as_record(self) -> Dict[str, Any]:
        return {
            "markets": self.markets, "resolutions": self.resolutions, "trades": self.trades,
            "candles": self.candles, "failed_markets": self.failed_markets,
            "skipped_resolution_already_written": self.skipped_resolution_already_written,
            "skipped_history_already_written": self.skipped_history_already_written,
            "fetched": self.fetched,
            "failure_classes": dict(self.failure_classes),
            "failures": list(self.failures[:20]),
        }


class BackfillLedger:
    """Append-only record of fetched windows; the guard against fetching twice."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def entries(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def overlap(self, series: str, start_ts: int, end_ts: int) -> Optional[Dict[str, Any]]:
        for entry in self.entries():
            if entry.get("series") != series:
                continue
            if int(entry["start_ts"]) <= end_ts and start_ts <= int(entry["end_ts"]):
                return entry
        return None

    def record(self, series: str, start_ts: int, end_ts: int, stats: SeriesStats, ran_at: float) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"series": series, "start_ts": int(start_ts), "end_ts": int(end_ts),
                 "ran_at": pd.Timestamp(ran_at, unit="s", tz="UTC").isoformat(), **stats.as_record()}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")


class _ArcticFeedListing:
    """Read-only ``list_feeds(channel)`` over an already-open ``arcticdb.Arctic``.

    The backfill's resume (D-200) needs only "which feeds does this channel
    already hold". Answering it through the writer's instance keeps one
    ``Arctic`` per URI per process (D-208). Same symbol decoding as
    ``qc.arctic_reader.ArcticReader.list_feeds``: ``ArcticWriter`` joins
    ``f"{venue}.{symbol}"`` and venue names carry no dot.
    """

    def __init__(self, arctic: Any) -> None:
        self._arctic = arctic

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]:
        if not self._arctic.has_library(channel):
            return []
        feeds = []
        for arctic_symbol in self._arctic[channel].list_symbols():
            venue, _, symbol = arctic_symbol.partition(".")
            feeds.append((venue, symbol))
        return feeds


class KalshiBackfiller:
    """Fetch one series' settled history and write it to the backfill store."""

    def __init__(
        self,
        client: Any,
        writer: Any,
        *,
        clock: Callable[[], float] = time.time,
        ledger: Optional[BackfillLedger] = None,
        store: Any = None,
        max_retry_attempts: int = 5,
        retry_base_delay: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = lambda: random.uniform(0.0, 1.0),
    ) -> None:
        self.client = client
        self.writer = writer  # duck-typed ArcticWriter over BACKFILL_SCHEMAS; injectable
        self.clock = clock
        self.ledger = ledger
        # duck-typed read-only store (loaders.store.ArcticStore / MemoryStore):
        # exposes list_feeds(channel) -> [(venue, symbol), ...]. None disables
        # resume (every market is fetched, exactly the pre-resume behavior).
        self.store = store
        self.max_retry_attempts = max(1, int(max_retry_attempts))
        self.retry_base_delay = max(0.0, float(retry_base_delay))
        # Injectable so tests never really sleep and never depend on real jitter.
        self._sleep = sleep
        self._jitter = jitter

    def _retry(self, fn: Callable[[], Any], what: str) -> Any:
        return _retry_transient(
            fn, what=what, sleep=self._sleep, max_attempts=self.max_retry_attempts,
            base_delay=self.retry_base_delay, jitter=self._jitter,
        )

    def _written_tickers(self, channel: str) -> "set[str]":
        """Market tickers the store already holds a row for, in ONE channel.

        Read once per series, at the start of ``backfill_series`` — a symbol
        listing (``list_feeds``), not a data read. Tickers are unique across
        all of Kalshi, so this is never filtered by series; it simply says
        which markets, anywhere, already have a row in this channel.

        Deliberately called once per channel rather than once overall: a
        market's resolution and its history are written at different points
        (outcomes for EVERY market, then per-market trades/candles), so
        "already resolved" and "history already complete" are different
        questions with different answers, and D-200 exists because
        conflating them would have skipped fetching exactly the markets
        whose history a prior attempt never landed.
        """
        if self.store is None:
            return set()
        return {symbol for (_venue, symbol) in self.store.list_feeds(channel)}

    def _write(self, channel: str, rows: "list[dict[str, Any]]") -> int:
        if not rows:
            return 0
        return int(self.writer.write(channel, pd.DataFrame(rows)))

    def backfill_series(
        self,
        series: str,
        start_ts: int,
        end_ts: int,
        *,
        period_minutes: int = 1,
        force: bool = False,
    ) -> SeriesStats:
        stats = SeriesStats(series, start_ts=int(start_ts), end_ts=int(end_ts))
        # With a store to resume from, every market is skipped or completed
        # individually (candles written = history done; trades written = only
        # candles owed; resolution written = not re-written), so re-running an
        # overlapping window cannot double a row and is exactly how the markets
        # a prior run FAILED get retried (D-208). The window-level refusal is
        # kept for a run without resume, where it is the only guard.
        if self.ledger is not None and not force and self.store is None:
            prior = self.ledger.overlap(series, start_ts, end_ts)
            if prior is not None:
                raise BackfillOverlap(
                    f"{series}: window {start_ts}..{end_ts} overlaps a fetched window "
                    f"{prior['start_ts']}..{prior['end_ts']} (ran {prior.get('ran_at')}); "
                    "ArcticDB appends, so this would double those rows. Pass --force only "
                    "if that store was deleted."
                )
        receipt = self.clock()

        # Resume (D-200): read once per channel, per series, before fetching
        # anything. Two SEPARATE questions — conflating them (treating "has
        # a resolution" as "history is done") would have skipped exactly the
        # markets attempt three's outage left half-written: outcomes are
        # written for every market before any per-market history (see the
        # comment below), so a market with a resolution and NOTHING else is
        # the normal, expected state for a market whose history is still
        # owed, not a market that is done.
        already_resolved = self._written_tickers(CHANNEL_KALSHI_RESOLUTIONS_HIST)
        already_traded = self._written_tickers(CHANNEL_KALSHI_TRADES_HIST)
        # Candles is the LAST thing this loop writes for a market (below), so
        # its presence is the one honest "this market's history is complete"
        # marker: it can only be there if trades succeeded first.
        already_candled = self._written_tickers(CHANNEL_KALSHI_CANDLES)

        markets = self._retry(
            lambda: self.client.settled_markets(series, min_close_ts=int(start_ts)),
            what=f"{series}: settled_markets",
        )
        markets = [m for m in markets if isinstance(m, dict)]
        # min_close_ts bounds the low end at the venue; the high end is ours.
        markets = [m for m in markets if (_epoch(m, _CLOSE_KEYS) or 0) <= end_ts]
        stats.markets = len(markets)

        # Outcomes first, for every market not already resolved, before any
        # per-market history: the channel a D3 tribute is judged on must not
        # depend on a trades page. A market already in kalshi_resolutions_hist
        # is excluded here ONLY — never re-written — but stays fully eligible
        # for the trades/candles loop below.
        fresh_resolution_markets = []
        for market in markets:
            ticker = str(market.get("ticker") or "")
            if ticker and ticker in already_resolved:
                stats.skipped_resolution_already_written += 1
            else:
                fresh_resolution_markets.append(market)
        stats.resolutions = self._write(
            CHANNEL_KALSHI_RESOLUTIONS_HIST, venue_clock(N.normalize_resolutions(fresh_resolution_markets, receipt))
        )

        for market in markets:
            ticker = str(market.get("ticker") or "")
            if not ticker:
                continue  # already counted as unreadable by the normalizer
            if ticker in already_candled:
                # Both trades and candles already landed for this market on
                # a prior run: nothing left to fetch, and fetching again
                # would duplicate both.
                stats.skipped_history_already_written += 1
                continue
            lo = (_epoch(market, _OPEN_KEYS) or int(start_ts)) - _EDGE_SECONDS
            hi = (_epoch(market, _CLOSE_KEYS) or int(end_ts)) + _EDGE_SECONDS
            try:
                if ticker in already_traded:
                    # Trades landed on a prior run but candles did not (the
                    # attempt-three state): do not re-fetch or re-write trades,
                    # only what is still missing.
                    pass
                else:
                    trades = self._retry(
                        lambda: self.client.trades(ticker, min_ts=lo, max_ts=hi),
                        what=f"{series} {ticker}: trades",
                    )
                    # Pages can overlap; one row per trade_id. Id-less trades
                    # pass through so the normalizer drops and COUNTS them,
                    # as live.
                    unique: Dict[str, Any] = {}
                    idless: List[Any] = []
                    for t in trades:
                        tid = t.get("trade_id") if isinstance(t, dict) else None
                        if tid:
                            unique.setdefault(str(tid), t)
                        else:
                            idless.append(t)
                    trade_rows = venue_clock(N.normalize_trades(ticker, list(unique.values()) + idless, receipt))
                    stats.trades += self._write(CHANNEL_KALSHI_TRADES_HIST, trade_rows)

                candles = self._retry(
                    lambda: self.client.candlesticks(series, ticker, lo, hi, period_minutes),
                    what=f"{series} {ticker}: candlesticks",
                )
                stats.candles += self._write(
                    CHANNEL_KALSHI_CANDLES, N.normalize_candles(ticker, candles, receipt)
                )
            except Exception as exc:  # noqa: BLE001 - isolate one market, count it
                stats.failed_markets += 1
                stats.failures.append(f"{ticker}: {type(exc).__name__}: {exc}")
                stats.failure_classes[type(exc).__name__] = stats.failure_classes.get(type(exc).__name__, 0) + 1
                log.warning("backfill %s %s FAILED: %s", series, ticker, exc)

        if self.ledger is not None:
            self.ledger.record(series, start_ts, end_ts, stats, receipt)
        return stats


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--series", default=",".join(DEFAULT_SERIES),
                        help="comma-separated series tickers (default: the three 15-minute crypto series)")
    parser.add_argument("--days", type=float, default=30.0, help="window length ending at --end")
    parser.add_argument("--end", default=None, help="UTC end of the window (ISO-8601); default now")
    parser.add_argument("--period-minutes", type=int, default=1, choices=(1, 60, 1440))
    parser.add_argument("--arctic-uri", default=DEFAULT_ARCTIC_URI,
                        help="the BACKFILL store, never the recorder's (default data/arctic-backfill)")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER_PATH))
    parser.add_argument("--force", action="store_true",
                        help="fetch a window the ledger says was fetched (only after deleting the store)")
    return parser


def main(
    argv: Optional[Sequence[str]] = None, *, client: Any = None, writer: Any = None, store: Any = None,
) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    end_ts = int(pd.Timestamp(args.end).tz_convert("UTC").timestamp()) if args.end and pd.Timestamp(args.end).tzinfo \
        else int(pd.Timestamp(args.end, tz="UTC").timestamp()) if args.end else int(time.time())
    start_ts = int(end_ts - args.days * 86400)
    series_list = [s.strip() for s in args.series.split(",") if s.strip()]

    if client is None:
        from .client import KalshiClient
        from .config import KalshiPollerConfig

        cfg = KalshiPollerConfig()
        client = KalshiClient(
            cfg.api_base, cfg.request_timeout,
            min_request_interval=cfg.min_request_interval,
            max_retries=cfg.max_retries,
            retry_backoff_seconds=cfg.retry_backoff_seconds,
        )
    if writer is None:
        if args.arctic_uri.replace("lmdb://", "", 1).rstrip("/").endswith("/data/arctic"):
            print("REFUSED: --arctic-uri points at the recorder's live store; the backfill has its own")
            return 64
        from ..recorder.storage import ArcticWriter

        writer = ArcticWriter(args.arctic_uri, schemas=BACKFILL_SCHEMAS)
        if store is None:
            # Resume (D-200) reads through the WRITER's own Arctic instance
            # (D-208): LMDB does not support opening the same path twice in
            # one process, which a second arcticdb.Arctic(uri) — e.g. an
            # ArcticStore beside the writer — would do. A real run always
            # gets resume; it needs no flag and no extra setup.
            store = _ArcticFeedListing(writer._arctic)

    backfiller = KalshiBackfiller(client, writer, ledger=BackfillLedger(Path(args.ledger)), store=store)
    print(f"backfill window {pd.Timestamp(start_ts, unit='s', tz='UTC')} .. "
          f"{pd.Timestamp(end_ts, unit='s', tz='UTC')} ({args.days:g} days) period={args.period_minutes}m")
    failed = 0
    refused_series: List[str] = []
    for series in series_list:
        try:
            stats = backfiller.backfill_series(
                series, start_ts, end_ts, period_minutes=args.period_minutes, force=args.force
            )
        except BackfillOverlap as exc:
            # A window the ledger already has recorded means this series is
            # done, not that the whole run is: a chunked, multi-series
            # backfill must not let one already-completed series abort the
            # series still owed (D-200). --force semantics are unchanged —
            # this only decides whether ONE series' refusal stops the rest.
            print(f"REFUSED {exc}")
            refused_series.append(series)
            continue
        except Exception as exc:  # noqa: BLE001 - one series' hard failure must not abort the others
            # backfill attempt four: KXETH15M/KXSOL15M never started because
            # KXBTC15M's uncaught failure killed the whole process. Per-series
            # isolation mirrors the per-market isolation already documented above.
            print(f"backfill {series}: FAILED to start: {type(exc).__name__}: {exc}")
            log.error("backfill %s: series-level failure: %s", series, exc)
            failed += 1
            continue
        print(stats.line())
        for failure in stats.failures[:10]:
            print(f"  failed: {failure}")
        failed += stats.failed_markets
    tail = f" REFUSED_series={len(refused_series)}" if refused_series else ""
    print(f"backfill done: series={len(series_list)} FAILED_markets={failed}{tail}")
    # 64 only when NOTHING ran (every requested series refused); a partial
    # refusal is reported on the summary line and does not mask the result
    # of the series that did run (D-208).
    if series_list and len(refused_series) == len(series_list):
        return 64
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    sys.exit(main())
