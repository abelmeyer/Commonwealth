"""cryptofeed engine wiring for the D1 crypto-perp recorder.

Message path (per callback): normalize -> buffer -> observe for gap tracking ->
flush to ArcticDB when a batch threshold trips. ArcticDB writes are blocking, so
they run in a thread executor and never stall the asyncio event loop. Two
background tasks run alongside the feeds: a periodic flush (bounds write latency)
and a gap monitor (real-time staleness alerts to Discord).

``cryptofeed`` / ``arcticdb`` are imported lazily inside :meth:`RecorderEngine.run`
so this module — and the unit-tested message path in ``_handle`` — imports on a
machine without the heavy native deps. Run this on the home node; it blocks.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from . import normalize as N
from . import schemas as S
from .alerts import DiscordAlerter
from .buffer import ChannelBuffer
from .config import RecorderConfig
from .gap import GapDetector

log = logging.getLogger("recorder.feed")

# cryptofeed channel define -> (our channel constant, normalizer)
_CHANNEL_MAP = {
    "l2_book": (S.CHANNEL_BOOK, N.normalize_book),
    "trades": (S.CHANNEL_TRADES, N.normalize_trade),
    "funding": (S.CHANNEL_FUNDING, N.normalize_funding),
    "open_interest": (S.CHANNEL_OPEN_INTEREST, N.normalize_open_interest),
}


class RecorderEngine:
    """Owns the buffers, gap detector, alerter and (at run time) the Arctic writer."""

    def __init__(self, config: RecorderConfig) -> None:
        self.config = config
        self.universe = config.load_universe()
        self.gap = GapDetector(
            now_fn=time.time,
            book_trade_tolerance=config.gap_book_trade_seconds,
            slow_tolerance=config.gap_slow_seconds,
        )
        self.alerter = DiscordAlerter(config.discord_webhook_url)
        self._buffers: dict[tuple[str, str], ChannelBuffer] = {}
        self._writer: Any = None  # set in run(); ArcticWriter
        self._loop: asyncio.AbstractEventLoop | None = None

    # -- message path (pure enough to unit-test with a fake writer) -----------
    def _buffer_for(self, venue: str, channel: str) -> ChannelBuffer:
        key = (venue, channel)
        buf = self._buffers.get(key)
        if buf is None:
            buf = ChannelBuffer(
                venue=venue,
                channel=channel,
                max_rows=self.config.flush_max_rows,
                max_seconds=self.config.flush_max_seconds,
                now_fn=time.time,
            )
            self._buffers[key] = buf
        return buf

    def _handle(self, channel: str, rows: list[dict[str, Any]]) -> None:
        """Route normalized rows into their buffer and track feed liveness."""
        if not rows:
            return
        venue = str(rows[0][S.VENUE])
        buf = self._buffer_for(venue, channel)
        buf.add(rows)
        for r in rows:
            self.gap.observe(venue, channel, str(r[S.SYMBOL]))
        if buf.should_flush():
            self._schedule_flush(buf)

    def _schedule_flush(self, buf: ChannelBuffer) -> None:
        df = buf.drain()
        if df is None or self._writer is None:
            return
        assert self._loop is not None
        # Blocking Arctic write off the event loop.
        self._loop.run_in_executor(None, self._writer.write, buf.channel, df)

    def _make_callback(self, channel_key: str):
        our_channel, normalizer = _CHANNEL_MAP[channel_key]

        async def _cb(obj, receipt_timestamp):
            try:
                rows = normalizer(obj, receipt_timestamp)
                self._handle(our_channel, rows)
            except Exception:  # never let one bad message kill the feed
                log.exception("failed handling %s message", our_channel)

        return _cb

    # -- background loops -----------------------------------------------------
    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self.config.flush_max_seconds)
            for buf in list(self._buffers.values()):
                if len(buf):
                    self._schedule_flush(buf)

    async def _gap_loop(self) -> None:
        while True:
            await asyncio.sleep(self.config.gap_book_trade_seconds)
            for stale in self.gap.stale_feeds():
                self.alerter.send(
                    title="Recorder feed gap",
                    message=(
                        f"{stale.key.venue} {stale.key.channel} {stale.key.symbol} "
                        f"silent {stale.age_seconds:.0f}s (> {stale.tolerance_seconds:.0f}s)"
                    ),
                    severity="warn",
                )

    # -- entrypoint -----------------------------------------------------------
    def run(self) -> None:  # pragma: no cover - requires live network + native deps
        from cryptofeed import FeedHandler
        from cryptofeed.defines import FUNDING, L2_BOOK, OPEN_INTEREST, TRADES
        from cryptofeed.exchanges import BinanceFutures, Bybit

        from .storage import ArcticWriter

        exchange_classes = {"binance_futures": BinanceFutures, "bybit": Bybit}
        define_by_key = {"l2_book": L2_BOOK, "trades": TRADES, "funding": FUNDING, "open_interest": OPEN_INTEREST}

        self._writer = ArcticWriter(self.config.arctic_uri)
        fh = FeedHandler()

        for venue_name, venue_cfg in self.universe["venues"].items():
            if venue_name not in exchange_classes:
                raise ValueError(f"unsupported venue {venue_name!r} in universe file")
            channel_keys = venue_cfg.get("channels", list(_CHANNEL_MAP))
            channels = [define_by_key[k] for k in channel_keys]
            callbacks = {define_by_key[k]: self._make_callback(k) for k in channel_keys}
            fh.add_feed(
                exchange_classes[venue_name](
                    symbols=venue_cfg["symbols"], channels=channels, callbacks=callbacks
                )
            )
            log.info("added %s: %s symbols, channels=%s", venue_name, len(venue_cfg["symbols"]), channel_keys)

        self.alerter.send("Recorder started", f"node={self.config.node_id}", severity="info")

        fh.run(start_loop=False)
        self._loop = asyncio.get_event_loop()
        self._loop.create_task(self._flush_loop())
        self._loop.create_task(self._gap_loop())
        try:
            self._loop.run_forever()
        finally:
            for buf in list(self._buffers.values()):
                df = buf.drain()
                if df is not None and self._writer is not None:
                    self._writer.write(buf.channel, df)
