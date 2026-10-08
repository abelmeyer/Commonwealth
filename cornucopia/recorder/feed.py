"""cryptofeed engine wiring for the D1 crypto-perp recorder.

Message path (per callback): normalize -> buffer -> observe for gap tracking ->
flush to ArcticDB when a batch threshold trips. ArcticDB writes are blocking, so
they run in a thread executor and never stall the asyncio event loop. Two
background tasks run alongside the feeds: a periodic flush (bounds write latency)
and a gap monitor (real-time staleness alerts to Slack).

``cryptofeed`` / ``arcticdb`` are imported lazily inside :meth:`RecorderEngine.run`
so this module — and the unit-tested message path in ``_handle`` — imports on a
machine without the heavy native deps. Run this on the home node; it blocks.
"""
from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from . import normalize as N
from . import schemas as S
from .alerts import SlackAlerter
from .bookdiff import BookDiffer
from .buffer import ChannelBuffer
from .config import RecorderConfig
from .gap import GapDetector
from .lock import SingleInstanceLock

log = logging.getLogger("recorder.feed")


def _log_write_result(future) -> None:
    """Retrieve every write future's outcome — a dropped batch must be LOUD.

    Before D-047 write futures were fire-and-forget: an ArcticDB append
    failure surfaced only as asyncio's "Future exception was never retrieved"
    long after the batch was gone.
    """
    if future.cancelled():
        return
    exc = future.exception()
    if exc is not None:
        log.error("Arctic write FAILED — batch dropped: %s", exc)

# cryptofeed channel define -> (our channel constant, stateless normalizer).
# l2_book's normalizer is None on purpose: the book cannot be normalized one
# message at a time (D-114), so the engine supplies its own stateful
# BookDiffer.normalize. Consumers that only need the channel names (e.g.
# cornucopia.qc.report) read element [0] and are unaffected.
_CHANNEL_MAP = {
    "l2_book": (S.CHANNEL_BOOK, None),
    "trades": (S.CHANNEL_TRADES, N.normalize_trade),
    "funding": (S.CHANNEL_FUNDING, N.normalize_funding),
    "open_interest": (S.CHANNEL_OPEN_INTEREST, N.normalize_open_interest),
}


def venue_failure_hint(exc: Exception) -> str:
    """Turn a venue setup exception into an actionable one-line diagnosis.

    cryptofeed surfaces venue problems as raw HTTPError tracebacks, which read as
    a recorder bug when they are usually an access problem. The 451 case matters
    most here: several major venues refuse US-resident IPs outright, and the
    stack trace alone does not say so.
    """
    text = str(exc)
    if "451" in text:
        return (
            "HTTP 451 (Unavailable For Legal Reasons): this venue geo-blocks your IP. "
            "Record it from a VPS in a permitted jurisdiction, or remove the venue from "
            "config/d1_universe.yaml. See DECISIONS D-032."
        )
    if "403" in text:
        return "HTTP 403: venue refused the request (IP, headers, or account restriction)."
    if "429" in text:
        return "HTTP 429: rate-limited by the venue; retry later."
    if "Name or service not known" in text or "Temporary failure in name resolution" in text:
        return "DNS resolution failed: check this machine's network/DNS."
    if "UnsupportedDataFeed" in type(exc).__name__ or "not supported" in text:
        return (
            "this venue does not publish one of the configured channels. Spot venues emit "
            "l2_book/trades but never funding or open_interest — those exist only on perp "
            "venues. Drop the unsupported channel for this venue in config/d1_universe.yaml."
        )
    return "venue setup failed; see the traceback above."


def check_book_depth_supported(venue: str, exchange_cls: Any, max_depth: Optional[int]) -> None:
    """Refuse a ``book_max_depth`` the venue does not actually offer (D-114).

    cryptofeed does not reject a depth a venue cannot serve — it rounds the
    *subscription* up to the nearest supported value and then truncates its own
    book down to the number you asked for, silently deleting the levels in
    between. That gap is exactly how the shipped recorder ended up holding a
    top-3 model of a top-10 stream and losing every removal for the ranks it had
    already thrown away. A depth outside ``valid_depths`` is therefore a config
    mistake with data-corrupting consequences, and it is surfaced immediately —
    the same treatment an unsupported venue name gets — rather than degraded
    past. Venues (and test doubles) that publish no ``valid_depths`` are not
    checked; there is nothing to check against.
    """
    if max_depth is None:
        return
    valid = getattr(exchange_cls, "valid_depths", None)
    if not valid or max_depth in valid:
        return
    raise ValueError(
        f"book_max_depth={max_depth} is not one of {venue}'s supported book depths "
        f"{sorted(valid)}. cryptofeed would subscribe at the next supported depth and "
        f"truncate its own book to {max_depth}, dropping levels the venue still "
        "considers live with no removal event — the D-114 defect. Unset "
        "RECORDER_BOOK_MAX_DEPTH (full depth, recommended) and use "
        "RECORDER_BOOK_RECORD_DEPTH to bound storage instead."
    )


def ensure_event_loop() -> "asyncio.AbstractEventLoop":
    """Return the current event loop, creating and installing one if absent.

    cryptofeed installs uvloop's event-loop policy, and uvloop (unlike stock
    asyncio on 3.9) refuses to implicitly create a loop in a fresh MainThread —
    ``get_event_loop()`` raises ``RuntimeError: There is no current event loop``
    the moment ``FeedHandler.run(start_loop=False)`` asks for it. Seen live on
    the first Kraken run (2026-08-03). Creating the loop explicitly before
    handing control to cryptofeed works under both policies.
    """
    try:
        return asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop


def exchange_class_map() -> dict:
    """cryptofeed exchange class per supported universe venue name.

    The single source of truth for which venue names ``config/d1_universe.yaml``
    may reference — the recorder and ``tools/check_venue_access.py`` both read
    this map, so a venue added here is immediately checkable and recordable.
    Registering a venue does NOT record it; the universe file decides that.

    Kraken is registered because it is the one venue lawfully open to the
    operator (D-034/D-036: WA since Jul 2025, NC unrestricted) AND reachable
    from a US home node, so it can be both recorded and traded — no gap between
    the backtest venue and the live venue. ``kraken`` is spot: l2_book/trades
    only, no funding/open_interest. ``kraken_futures`` is the international
    perp venue and geo-blocks US IPs — usable from a permitted-jurisdiction
    VPS only, as are ``binance_futures`` and ``bybit`` (signal taps, never
    fill venues for a US person).

    Imports lazily: cryptofeed is a heavy native dep the unit-test environment
    does not install.
    """
    from cryptofeed.exchanges import BinanceFutures, Bybit, Kraken, KrakenFutures

    return {
        "binance_futures": BinanceFutures,
        "bybit": Bybit,
        "kraken": Kraken,
        "kraken_futures": KrakenFutures,
    }


class RecorderEngine:
    """Owns the buffers, gap detector, alerter and (at run time) the Arctic writer."""

    def __init__(self, config: RecorderConfig) -> None:
        self.config = config
        self.universe = config.load_universe()
        self.gap = GapDetector(
            now_fn=time.time,
            book_trade_tolerance=config.gap_book_trade_seconds,
            trade_tolerance=config.gap_trades_seconds,
            slow_tolerance=config.gap_slow_seconds,
        )
        self.alerter = SlackAlerter(config.slack_webhook_url)
        # ONE differ for the whole process; it keys its state by (venue, symbol).
        # This is what makes the recorded book stream reconstructable (D-114).
        self.book_differ = BookDiffer(
            record_depth=config.book_record_depth,
            snapshot_seconds=config.book_snapshot_seconds,
        )
        self._buffers: dict[tuple[str, str], ChannelBuffer] = {}
        self._writer: Any = None  # set in run(); ArcticWriter
        self._loop: asyncio.AbstractEventLoop | None = None
        # ONE writer thread, deliberately: ArcticDB validates chronological
        # order per symbol on append, and a multi-worker pool reorders
        # concurrent batches — batch N+1 lands first, batch N is rejected and
        # dropped (the 2026-08-04 E_ASSERTION_FAILURE incident, D-047). All
        # flushes are submitted from the event-loop thread in drain order, so
        # a single worker guarantees per-feed chronological appends.
        self._write_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="arctic-write")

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
        # Blocking Arctic write off the event loop, through the single writer
        # thread (see _write_pool), with the outcome always retrieved.
        future = self._loop.run_in_executor(self._write_pool, self._writer.write, buf.channel, df)
        future.add_done_callback(_log_write_result)

    def _make_callback(self, channel_key: str):
        our_channel, normalizer = _CHANNEL_MAP[channel_key]
        if normalizer is None:  # l2_book: stateful, see BookDiffer
            normalizer = self.book_differ.normalize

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

    # -- venue setup ----------------------------------------------------------
    def build_feeds(self, exchange_classes: dict, define_by_key: dict) -> tuple[list, list]:
        """Construct one cryptofeed feed per configured venue.

        Returns ``(feeds, failures)`` where each is a list of ``(venue, obj)``.

        A venue that cannot be constructed — geo-block, venue outage, bad symbol
        — is recorded as a failure and SKIPPED, never raised. One unreachable
        venue must not take down the venues that are working: the 72h zero-gap
        acceptance (SPEC §18) is evaluated per venue, so losing Binance is not a
        reason to also lose Bybit and record nothing at all.

        An unsupported venue name is still a hard error — that is a config
        mistake we want surfaced immediately, not a runtime condition.
        """
        feeds: list = []
        failures: list = []
        for venue_name, venue_cfg in self.universe["venues"].items():
            if venue_name not in exchange_classes:
                raise ValueError(f"unsupported venue {venue_name!r} in universe file")
            check_book_depth_supported(
                venue_name, exchange_classes[venue_name], self.config.book_max_depth
            )
            try:
                channel_keys = venue_cfg.get("channels", list(_CHANNEL_MAP))
                channels = [define_by_key[k] for k in channel_keys]
                callbacks = {define_by_key[k]: self._make_callback(k) for k in channel_keys}
                kwargs: dict[str, Any] = {
                    "symbols": venue_cfg["symbols"],
                    "channels": channels,
                    "callbacks": callbacks,
                }
                # Cap book depth when configured — the dominant driver of both
                # message rate and stored volume (see config.book_max_depth).
                if self.config.book_max_depth is not None:
                    kwargs["max_depth"] = self.config.book_max_depth
                feeds.append((venue_name, exchange_classes[venue_name](**kwargs)))
                log.info(
                    "added %s: %s symbols, channels=%s, feed max_depth=%s, "
                    "recording depth=%s, snapshot cadence=%ss",
                    venue_name, len(venue_cfg["symbols"]), channel_keys,
                    self.config.book_max_depth, self.config.book_record_depth,
                    self.config.book_snapshot_seconds,
                )
                if self.config.book_max_depth is not None:
                    log.warning(
                        "%s: book_max_depth=%s caps the book cryptofeed itself keeps. It is "
                        "not the storage dial (that is book_record_depth) and it costs "
                        "fidelity that no reader can recover — a level evicted by "
                        "cryptofeed's truncation is gone until the venue happens to update "
                        "it again. Unset it unless bandwidth forces the cap (D-114).",
                        venue_name, self.config.book_max_depth,
                    )
            except Exception as exc:  # noqa: BLE001 - deliberate: isolate venues
                failures.append((venue_name, exc))
                log.error("venue %s unavailable: %s — %s", venue_name, exc, venue_failure_hint(exc))
        return feeds, failures

    # -- entrypoint -----------------------------------------------------------
    def run(self) -> None:  # pragma: no cover - requires live network + native deps
        from cryptofeed import FeedHandler
        from cryptofeed.defines import FUNDING, L2_BOOK, OPEN_INTEREST, TRADES

        from ..tape.select import build_writer

        exchange_classes = exchange_class_map()
        define_by_key = {"l2_book": L2_BOOK, "trades": TRADES, "funding": FUNDING, "open_interest": OPEN_INTEREST}

        # Refuse to run alongside another recorder on the same store (D-047).
        lock = SingleInstanceLock(self.config.lock_path)
        lock.acquire()

        # The tape writer by default (D-193); RECORDER_STORE_BACKEND=arctic for the old store.
        self._writer = build_writer(self.config.arctic_uri, runtime=True)
        fh = FeedHandler()

        feeds, failures = self.build_feeds(exchange_classes, define_by_key)
        for _venue_name, feed in feeds:
            fh.add_feed(feed)

        if not feeds:
            detail = "; ".join(f"{v}: {venue_failure_hint(e)}" for v, e in failures)
            raise RuntimeError(
                "no venue could be reached, so nothing would be recorded. " + detail
            )

        if failures:
            names = ", ".join(v for v, _ in failures)
            log.warning("STARTING DEGRADED — recording %d/%d venues; unavailable: %s",
                        len(feeds), len(feeds) + len(failures), names)
            self.alerter.send(
                title="Recorder started DEGRADED",
                message=f"node={self.config.node_id} recording {[v for v, _ in feeds]}; unavailable: {names}",
                severity="warn",
            )
        else:
            self.alerter.send("Recorder started", f"node={self.config.node_id}", severity="info")

        self._loop = ensure_event_loop()
        fh.run(start_loop=False)
        self._loop.create_task(self._flush_loop())
        self._loop.create_task(self._gap_loop())
        try:
            self._loop.run_forever()
        finally:
            # Drain queued writer-thread batches BEFORE the final synchronous
            # flush, or the finale would race the queue into the same ordering
            # failure the single worker exists to prevent.
            self._write_pool.shutdown(wait=True)
            for buf in list(self._buffers.values()):
                df = buf.drain()
                if df is not None and self._writer is not None:
                    self._writer.write(buf.channel, df)
            close = getattr(self._writer, "close", None)
            if close is not None:  # the tape writer seals its open spools
                close()
            lock.release()
