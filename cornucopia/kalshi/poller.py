"""D3 Kalshi poller: books + trades for tracked series, 1-5 min cadence (SPEC §5).

Cycle shape: for each series in config/d3_universe.yaml, discover its open
markets, then snapshot each market's book and pull its trades since the last
cycle. Every market is fault-isolated (one bad market must not cost the rest of
the cycle — the D-032 lesson applied to D3) and every series is too, so a
renamed/retired series ticker degrades the run instead of killing it.

Trade dedup: trades are pulled with ``min_ts = last cycle start - overlap`` and
deduplicated by ``trade_id`` against the ids seen in the previous window, so
cycle boundaries neither drop nor double-count trades.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Optional

from ..recorder.alerts import SlackAlerter
from ..recorder import schemas as S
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
        self.dropped_no_trade_id = 0
        # Trades the normalizer could not read (unknown venue field shape).
        # Counted, never silent — see cornucopia/kalshi/normalize.py.
        self.dropped_unparseable = 0
        self.failures: "list[tuple[str, Exception]]" = []

    @property
    def ok(self) -> bool:
        return self.markets_polled > 0 and not self.failures

    def summary(self) -> str:
        return (
            f"markets={self.markets_polled} book_rows={self.book_rows} "
            f"trade_rows={self.trade_rows} dropped_no_id={self.dropped_no_trade_id} "
            f"dropped_unparseable={self.dropped_unparseable} failures={len(self.failures)}"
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
        self.client = client or KalshiClient(config.api_base, config.request_timeout)
        self.writer = writer  # duck-typed ArcticWriter; injectable for tests
        self.clock = clock
        self.alerter = SlackAlerter(config.slack_webhook_url)
        self.universe = config.load_universe()
        self._last_cycle_start: Optional[float] = None
        self._seen_trade_ids: "set[str]" = set()
        self._consecutive_failed_cycles = 0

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
                    self._poll_market(str(ticker), min_ts, stats, fresh_ids)
                except Exception as exc:  # noqa: BLE001 - isolate markets
                    stats.failures.append((str(ticker), exc))
                    log.error("market %s: poll failed: %s", ticker, exc)

        # Ids seen this window are the dedup set for the next overlapping pull.
        self._seen_trade_ids = fresh_ids
        self._last_cycle_start = cycle_start
        self._track_cycle_health(stats)
        log.info("cycle done: %s", stats.summary())
        return stats

    def _poll_market(self, ticker: str, min_ts: Optional[int], stats: CycleStats, fresh_ids: "set[str]") -> None:
        """Snapshot one market's book, then its trades.

        The book is written BEFORE trades are touched: the two legs fail
        independently at the venue, and a trades problem must never discard a
        good book snapshot (it did on 2026-08-04 — a trade-field mismatch
        raised past the book write and cost every market's book, D-049).
        """
        receipt = float(self.clock.time())
        book_rows = N.normalize_book(ticker, self.client.orderbook(ticker), receipt)
        self._write(S.CHANNEL_KALSHI_BOOK, book_rows)
        stats.markets_polled += 1
        stats.book_rows += len(book_rows)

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
        from ..recorder.storage import ArcticWriter

        if self.writer is None:
            self.writer = ArcticWriter(self.config.arctic_uri)
        self.alerter.send("Kalshi poller started", f"node={self.config.node_id}", severity="info")
        while True:
            started = self.clock.time()
            self.run_cycle()
            elapsed = self.clock.time() - started
            self.clock.sleep(max(0.0, self.config.poll_seconds - elapsed))
