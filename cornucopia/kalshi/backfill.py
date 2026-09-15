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
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

import pandas as pd

from ..recorder import schemas as S
from . import normalize as N
from .backfill_schemas import (
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
    CHANNEL_KALSHI_TRADES_HIST,
)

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
    failed_markets: int = 0
    failures: List[str] = field(default_factory=list)

    def line(self) -> str:
        return (
            f"backfill {self.series}: markets={self.markets} resolutions={self.resolutions} "
            f"trades={self.trades} candles={self.candles} FAILED_markets={self.failed_markets}"
        )

    def as_record(self) -> Dict[str, Any]:
        return {
            "markets": self.markets, "resolutions": self.resolutions, "trades": self.trades,
            "candles": self.candles, "failed_markets": self.failed_markets,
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


class KalshiBackfiller:
    """Fetch one series' settled history and write it to the backfill store."""

    def __init__(
        self,
        client: Any,
        writer: Any,
        *,
        clock: Callable[[], float] = time.time,
        ledger: Optional[BackfillLedger] = None,
    ) -> None:
        self.client = client
        self.writer = writer  # duck-typed ArcticWriter over BACKFILL_SCHEMAS; injectable
        self.clock = clock
        self.ledger = ledger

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
        if self.ledger is not None and not force:
            prior = self.ledger.overlap(series, start_ts, end_ts)
            if prior is not None:
                raise BackfillOverlap(
                    f"{series}: window {start_ts}..{end_ts} overlaps a fetched window "
                    f"{prior['start_ts']}..{prior['end_ts']} (ran {prior.get('ran_at')}); "
                    "ArcticDB appends, so this would double those rows. Pass --force only "
                    "if that store was deleted."
                )
        receipt = self.clock()

        markets = [
            m for m in self.client.settled_markets(series, min_close_ts=int(start_ts))
            if isinstance(m, dict)
        ]
        # min_close_ts bounds the low end at the venue; the high end is ours.
        markets = [m for m in markets if (_epoch(m, _CLOSE_KEYS) or 0) <= end_ts]
        stats.markets = len(markets)

        # Outcomes first, for every market, before any per-market history: the
        # channel a D3 tribute is judged on must not depend on a trades page.
        stats.resolutions = self._write(
            CHANNEL_KALSHI_RESOLUTIONS_HIST, venue_clock(N.normalize_resolutions(markets, receipt))
        )

        for market in markets:
            ticker = str(market.get("ticker") or "")
            if not ticker:
                continue  # already counted as unreadable by the normalizer
            lo = (_epoch(market, _OPEN_KEYS) or int(start_ts)) - _EDGE_SECONDS
            hi = (_epoch(market, _CLOSE_KEYS) or int(end_ts)) + _EDGE_SECONDS
            try:
                trades = self.client.trades(ticker, min_ts=lo, max_ts=hi)
                # Pages can overlap; one row per trade_id. Id-less trades pass
                # through so the normalizer drops and COUNTS them, as live.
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

                candles = self.client.candlesticks(series, ticker, lo, hi, period_minutes)
                stats.candles += self._write(
                    CHANNEL_KALSHI_CANDLES, N.normalize_candles(ticker, candles, receipt)
                )
            except Exception as exc:  # noqa: BLE001 - isolate one market, count it
                stats.failed_markets += 1
                stats.failures.append(f"{ticker}: {type(exc).__name__}: {exc}")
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


def main(argv: Optional[Sequence[str]] = None, *, client: Any = None, writer: Any = None) -> int:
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

    backfiller = KalshiBackfiller(client, writer, ledger=BackfillLedger(Path(args.ledger)))
    print(f"backfill window {pd.Timestamp(start_ts, unit='s', tz='UTC')} .. "
          f"{pd.Timestamp(end_ts, unit='s', tz='UTC')} ({args.days:g} days) period={args.period_minutes}m")
    failed = 0
    for series in series_list:
        try:
            stats = backfiller.backfill_series(
                series, start_ts, end_ts, period_minutes=args.period_minutes, force=args.force
            )
        except BackfillOverlap as exc:
            print(f"REFUSED {exc}")
            return 64
        print(stats.line())
        for failure in stats.failures[:10]:
            print(f"  failed: {failure}")
        failed += stats.failed_markets
    print(f"backfill done: series={len(series_list)} FAILED_markets={failed}")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    sys.exit(main())
