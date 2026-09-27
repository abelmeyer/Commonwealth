"""D3 Kalshi poller: books + trades for tracked series, 1-5 min cadence (SPEC §5).

Cycle shape: for each series in config/d3_universe.yaml, discover its open
markets, then snapshot each market's book and pull its trades since the last
cycle. Every market is fault-isolated (one bad market must not cost the rest of
the cycle — the D-032 lesson applied to D3) and every series is too, so a
renamed/retired series ticker degrades the run instead of killing it.

Trade dedup: trades are pulled with ``min_ts = last cycle start - overlap`` and
deduplicated by ``trade_id`` against the ids seen in the previous window, so
cycle boundaries neither drop nor double-count trades.

Resolutions (D-151) are polled per series at the end of a cycle: which markets
have SETTLED and how. That is the only channel carrying an outcome, and both
D3 hypotheses are scored against outcomes, so without it a D3 tribute cannot
be judged. A resolution is written once per ticker per process — re-polling a
settled market returns the same answer, and a second row would double-count a
single event.

Books of the 15-minute series (config ``book_at_lead``) are recorded only at
T minus the entry lead — D-187, ``lead_book.py`` has the rule and why. Their
trades and resolutions, and every other series' books, are untouched.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Optional

from ..recorder.alerts import SlackAlerter
from ..recorder import schemas as S
from . import lead_book as L
from . import normalize as N
from .client import KalshiClient
from .config import KalshiPollerConfig

log = logging.getLogger("kalshi.poller")

# Trades are re-fetched this many seconds behind the previous cycle start so a
# trade landing exactly on the boundary is seen by at least one cycle.
_TRADE_OVERLAP_SECONDS = 60


class CycleStats:
    """What one polling cycle actually did — returned for logging / --once."""

    def __init__(self) -> None:
        self.markets_polled = 0
        self.book_rows = 0
        self.trade_rows = 0
        self.resolution_rows = 0
        self.dropped_no_trade_id = 0
        # Trades the normalizer could not read (unknown venue field shape).
        # Counted, never silent — see cornucopia/kalshi/normalize.py.
        self.dropped_unparseable = 0
        # D-187 lead-book accounting (15-minute series only).
        self.lead_books = 0            # snapshots recorded in the T-minus-lead window
        self.lead_books_missed = 0     # windows that passed with no snapshot
        self.lead_books_late = 0       # fetched in the window, returned after D: discarded
        self.lead_books_no_close = 0   # close instant unreadable: no book recorded
        self.failures: "list[tuple[str, Exception]]" = []

    @property
    def ok(self) -> bool:
        return self.markets_polled > 0 and not self.failures

    def summary(self) -> str:
        return (
            f"markets={self.markets_polled} book_rows={self.book_rows} "
            f"trade_rows={self.trade_rows} resolutions={self.resolution_rows} "
            f"dropped_no_id={self.dropped_no_trade_id} "
            f"dropped_unparseable={self.dropped_unparseable} "
            f"lead_books={self.lead_books} lead_missed={self.lead_books_missed} "
            f"lead_late={self.lead_books_late} lead_no_close={self.lead_books_no_close} "
            f"failures={len(self.failures)}"
        )


class KalshiPoller:
    def __init__(
        self,
        config: KalshiPollerConfig,
        client: Optional[KalshiClient] = None,
        writer: Any = None,
        clock: Any = time,
    ) -> None:
        self.config = config
        self.client = client or KalshiClient(
            config.api_base,
            config.request_timeout,
            min_request_interval=config.min_request_interval,
            max_retries=config.max_retries,
            retry_backoff_seconds=config.retry_backoff_seconds,
        )
        self.writer = writer  # duck-typed ArcticWriter; injectable for tests
        self.clock = clock
        self.alerter = SlackAlerter(config.slack_webhook_url)
        self.universe = config.load_universe()
        self._last_cycle_start: Optional[float] = None
        self._seen_trade_ids: "set[str]" = set()
        # Tickers whose resolution this process has already written. A settled
        # market keeps answering the same way, so without this every cycle
        # would re-record the same outcome.
        self._seen_resolutions: "set[str]" = set()
        self._consecutive_failed_cycles = 0
        lead = self.universe.get("book_at_lead")
        self._no_close_logged: "set[str]" = set()
        self.lead_books: Optional[L.LeadBookTracker] = None
        if lead:
            if config.lead_book_slack_seconds >= config.poll_seconds:
                raise ValueError("lead_book_slack_seconds must be below poll_seconds (D-187)")
            self.lead_books = L.LeadBookTracker(
                series=frozenset(lead["series"]),
                lead_seconds=float(lead["lead_minutes"]) * 60.0,
                window_seconds=config.poll_seconds + config.lead_book_slack_seconds,
            )

    # -- one cycle ------------------------------------------------------------
    def run_cycle(self) -> CycleStats:
        cycle_start = float(self.clock.time())
        min_ts = None
        if self._last_cycle_start is not None:
            min_ts = int(self._last_cycle_start - _TRADE_OVERLAP_SECONDS)

        stats = CycleStats()
        fresh_ids: "set[str]" = set()
        for series in self.universe["series"]:
            try:
                markets = self.client.open_markets(series)
            except Exception as exc:  # noqa: BLE001 - isolate series
                stats.failures.append((series, exc))
                log.error("series %s: market discovery failed: %s", series, exc)
                continue
            for market in markets:
                ticker = market.get("ticker")
                if not ticker:
                    continue
                try:
                    self._poll_market(str(ticker), min_ts, stats, fresh_ids,
                                      lead=self._lead_close(series, market, stats))
                except Exception as exc:  # noqa: BLE001 - isolate markets
                    stats.failures.append((str(ticker), exc))
                    log.error("market %s: poll failed: %s", ticker, exc)
            # Settled markets last: an open-market failure must not cost the
            # outcomes, and an outcome failure must not cost the books.
            try:
                self._poll_resolutions(series, cycle_start, stats)
            except Exception as exc:  # noqa: BLE001 - isolate series
                stats.failures.append((f"{series}:resolutions", exc))
                log.error("series %s: resolution poll failed: %s", series, exc)

        # Ids seen this window are the dedup set for the next overlapping pull.
        self._seen_trade_ids = fresh_ids
        self._last_cycle_start = cycle_start
        if self.lead_books is not None:
            self.lead_books.prune(cycle_start)
        self._track_cycle_health(stats)
        log.info("cycle done: %s", stats.summary())
        return stats

    def _lead_close(self, series: str, market: "dict[str, Any]", stats: CycleStats) -> Any:
        """``None`` → record the book every cycle; a Timestamp → the D-187 rule
        applies with that close; ``False`` → lead-book series, close unreadable."""
        if self.lead_books is None or not self.lead_books.applies_to(series):
            return None
        close = L.close_instant(market)
        if close is None:
            stats.lead_books_no_close += 1
            ticker = str(market.get("ticker") or "")
            if ticker in self._no_close_logged:
                return False
            self._no_close_logged.add(ticker)
            log.warning("market %s: close time unreadable; no book recorded (D-187)", market.get("ticker"))
            return False
        return close

    def _poll_market(self, ticker: str, min_ts: Optional[int], stats: CycleStats, fresh_ids: "set[str]",
                     lead: Any = None) -> None:
        """Snapshot one market's book (subject to D-187), then its trades.

        The book is written BEFORE trades are touched: the two legs fail
        independently at the venue, and a trades problem must never discard a
        good book snapshot (it did on 2026-08-04 — a trade-field mismatch
        raised past the book write and cost every market's book, D-049).
        """
        if lead is None:
            receipt = float(self.clock.time())
            book_rows = N.normalize_book(ticker, self.client.orderbook(ticker), receipt)
            self._write(S.CHANNEL_KALSHI_BOOK, book_rows)
            stats.book_rows += len(book_rows)
        elif self._book_due(ticker, lead, stats):
            book = self.client.orderbook(ticker)
            # D-187 stamps on the RECEIPT, after the fetch, so "at or before D"
            # holds for the instant the book was actually in hand.
            receipt = float(self.clock.time())
            if self.lead_books.after_fetch(ticker, lead, receipt):
                book_rows = N.normalize_book(ticker, book, receipt)
                self._write(S.CHANNEL_KALSHI_BOOK, book_rows)
                stats.book_rows += len(book_rows)
                stats.lead_books += 1
            else:
                stats.lead_books_late += 1
                self._note_missed(ticker, stats)
        stats.markets_polled += 1

        raw_trades = self.client.trades(ticker, min_ts=min_ts)
        receipt = float(self.clock.time())
        with_id = [t for t in raw_trades if t.get("trade_id")]
        stats.dropped_no_trade_id += len(raw_trades) - len(with_id)
        unseen = [t for t in with_id if str(t["trade_id"]) not in self._seen_trade_ids]
        trade_rows = N.normalize_trades(ticker, unseen, receipt)
        stats.dropped_unparseable += len(unseen) - len(trade_rows)
        fresh_ids.update(str(t["trade_id"]) for t in with_id)

        self._write(S.CHANNEL_KALSHI_TRADES, trade_rows)
        stats.trade_rows += len(trade_rows)

    def _book_due(self, ticker: str, lead: Any, stats: CycleStats) -> bool:
        if lead is False:
            return False
        where = self.lead_books.before_fetch(ticker, lead, float(self.clock.time()))
        if where == L.LATE:
            self._note_missed(ticker, stats)
        return where == L.RECORD

    def _note_missed(self, ticker: str, stats: CycleStats) -> None:
        if self.lead_books.newly_missed(ticker):
            stats.lead_books_missed += 1
            log.warning("market %s: no book at or before T-%gmin was recorded (D-187)",
                        ticker, self.lead_books.lead_seconds / 60.0)

    def _poll_resolutions(self, series: str, cycle_start: float, stats: CycleStats) -> None:
        """Record how markets in this series ended, once each.

        The window asked for is bounded: from the previous cycle (minus the
        same overlap trades use) on a running poller, or ``resolution_lookback_seconds``
        on the first cycle after a restart — this poller has been stopped for
        weeks at a time, and a resolution missed while it was down is an
        outcome no later poll would ever mention.
        """
        if self._last_cycle_start is not None:
            min_close_ts = int(self._last_cycle_start - _TRADE_OVERLAP_SECONDS)
        else:
            min_close_ts = int(cycle_start - self.config.resolution_lookback_seconds)
        settled = self.client.settled_markets(series, min_close_ts=min_close_ts)
        receipt = float(self.clock.time())
        unseen = [
            m for m in settled
            if isinstance(m, dict) and str(m.get("ticker") or "") not in self._seen_resolutions
        ]
        rows = N.normalize_resolutions(unseen, receipt)
        self._write(S.CHANNEL_KALSHI_RESOLUTIONS, rows)
        stats.resolution_rows += len(rows)
        # Only tickers we actually recorded are marked seen: a payload the
        # normalizer could not read must be tried again next cycle, not
        # silently retired.
        self._seen_resolutions.update(str(row[S.SYMBOL]) for row in rows)

    def _write(self, channel: str, rows: "list[dict[str, Any]]") -> None:
        if rows and self.writer is not None:
            import pandas as pd

            self.writer.write(channel, pd.DataFrame(rows))

    def _track_cycle_health(self, stats: CycleStats) -> None:
        if stats.ok:
            if self._consecutive_failed_cycles >= self.config.alert_after_failed_cycles:
                self.alerter.send("Kalshi poller recovered",
                                  f"node={self.config.node_id} {stats.summary()}", severity="info")
            self._consecutive_failed_cycles = 0
            return
        self._consecutive_failed_cycles += 1
        if self._consecutive_failed_cycles == self.config.alert_after_failed_cycles:
            self.alerter.send(
                "Kalshi poller failing",
                f"node={self.config.node_id} {self._consecutive_failed_cycles} consecutive "
                f"bad cycles; last: {stats.summary()}",
                severity="warn",
            )

    # -- entrypoint -----------------------------------------------------------
    def run(self) -> None:  # pragma: no cover - infinite loop + live network
        from ..tape.select import build_writer

        if self.writer is None:
            self.writer = build_writer(self.config.arctic_uri, runtime=True)
        self.alerter.send("Kalshi poller started", f"node={self.config.node_id}", severity="info")
        while True:
            started = self.clock.time()
            self.run_cycle()
            elapsed = self.clock.time() - started
            self.clock.sleep(max(0.0, self.config.poll_seconds - elapsed))
