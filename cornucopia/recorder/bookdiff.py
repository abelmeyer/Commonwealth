"""L2 book recording that is reconstructable by construction (fixes D-114).

WHAT WENT WRONG (the defect this module exists to remove)
---------------------------------------------------------
The shipped recorder wrote ``book.delta`` — the venue's own incremental update —
verbatim, and trusted it to be a complete description of the book. For a
depth-capped cryptofeed feed that trust is misplaced, and the failure is silent.

Traced through ``cryptofeed`` (v2.4 line, ``exchanges/kraken.py::_book``) with
``RECORDER_BOOK_MAX_DEPTH=3`` on the VPS since 2026-08-06:

1. ``Kraken.subscribe`` rounds the requested depth UP to the nearest value the
   venue actually offers (``valid_depths = [10, 25, 100, 500, 1000]``), so a
   request for 3 subscribes to the venue's **top-10** stream.
2. Every non-zero update the venue sends is appended to ``delta`` *and then*
   written into an ``order_book.OrderBook`` constructed with ``max_depth=3,
   truncate=True``. That C extension physically deletes everything past rank 3
   on each ``__setitem__`` (``sorteddict.c::truncate_to_depth``) and tells
   nobody. So the recorder wrote adds for prices its own book model had already
   thrown away — measured on ``fixtures/real/``: **44.7% of BTC-USD delta adds,
   33.1% of ETH-USD, 49.3% of SOL-USD** land beyond the top-3 window.
3. Removals are guarded: ``if price in self._l2_book[pair].book[side]``. A price
   truncation already evicted is not in the book, so the venue's size-0 message
   is dropped from ``delta`` and never recorded. Measured: of 7,744 recorded
   size-0 rows on BTC-USD, exactly **2** correspond to a beyond-window add;
   ETH-USD and SOL-USD, **0**.

Result: a price-keyed last-write-wins reader (``costs.book.book_state``, which
is correct) accumulates every price that ever entered the stream beyond the
window and never leaves it. Reproduced on the committed fixture: 25 minutes
after a snapshot BTC-USD holds **1,596 bids / 1,448 asks and a −40.24 bps
spread**. That is the +4.7 bps fill-simulator optimism of
``tests/fillsim_validation/REPORT.md``.

THE FIX
-------
Stop trusting the venue's delta. The recorder keeps the last state it *itself
wrote* per (venue, symbol) and emits the difference against the book it is
handed. Every level that leaves the recorded window gets an explicit size-0 row,
because the recorder computes the departure rather than waiting to be told about
it. The recorded stream is then, by construction, a complete last-write-wins
description of the top-N book:

    fold(rows emitted through callback k) == top_N(book at callback k)

for every k, which is proved by induction in
``tests/cornucopia/test_bookdiff.py`` (base case: the first callback emits a
full snapshot; step: the emitted rows are exactly the changes between
consecutive states) and checked end-to-end against the real reader.

This also makes depth capping SAFE for the first time. Capping is only lossy
when the capper stays silent about its evictions; a differ is never silent.
``record_depth`` is therefore the storage dial, and it no longer trades away
correctness — only how much of the book you can see.

Two secondary guarantees:

* **Periodic full snapshots** (``snapshot_seconds``, default 60 s of feed time)
  bound how far a reader must scan back, and bound the damage of a dropped write
  batch to one interval. The shipped store has snapshots only on reconnect —
  the committed fixture contains **two** snapshot instants in 52 hours.
* **No row when nothing changed.** A callback whose top-N view is unchanged
  writes nothing, which is where the storage saved by dropping beyond-window
  adds comes from.

THE TWO-TIMESTAMP RULE
----------------------
Unchanged and inviolable. Every row — including a removal the recorder
synthesised — carries ``known_ts`` = this callback's ``receipt_timestamp`` (when
*we* could know it) and ``event_ts`` = the venue's timestamp on this callback,
imputed to ``known_ts`` with ``event_ts_imputed=True`` when the venue omits it.
A synthesised removal is deliberately NOT backdated to when the level "really"
left: we learned it now, so it is knowable now. Backdating it would be lookahead.
The periodic-snapshot cadence is measured on ``receipt_timestamp`` too — the
feed's own clock — never on wall time, so replaying a stream is deterministic.

No schema change. ``BOOK_SCHEMA`` already carries everything this writes.
"""
from __future__ import annotations

import heapq
from typing import Any, Mapping, Optional

from . import schemas as S
from .normalize import base_row

BID = "bid"
ASK = "ask"
#: (our side label, the attribute cryptofeed's OrderBook exposes it under)
SIDES = ((BID, "bids"), (ASK, "asks"))

DEFAULT_RECORD_DEPTH = 10
DEFAULT_SNAPSHOT_SECONDS = 60.0


def top_levels(mapping: Any, side: str, depth: Optional[int]) -> dict[float, float]:
    """The best ``depth`` live levels of one side, as ``{price: size}``.

    Sizes of zero are dropped: the recorder's state is a model of *live* levels,
    so "absent" and "size zero" must not be two different things — that
    distinction is exactly what a reader cannot recover.

    ``depth=None`` records every level handed to us.
    """
    items: dict[float, float] = {}
    for price, size in dict(mapping or {}).items():
        size_f = float(size)
        if size_f > 0:
            items[float(price)] = size_f
    if depth is None or len(items) <= depth:
        return items
    best = heapq.nlargest(depth, items) if side == BID else heapq.nsmallest(depth, items)
    return {price: items[price] for price in best}


def _sorted_prices(prices, side: str) -> list[float]:
    """Best-first: bids descending, asks ascending. Deterministic row order."""
    return sorted(prices, reverse=(side == BID))


class BookDiffer:
    """Turns cryptofeed L2 callbacks into a reconstructable delta stream.

    One instance per recorder process; state is keyed by ``(venue, symbol)`` so a
    single differ serves every feed. Stateful by necessity — a complete delta
    cannot be computed from one message in isolation, which is the whole lesson
    of D-114 — but the state is only ever "the last thing I wrote", so it is
    deterministic and replayable, and there is no clock in it but the feed's.

    Args:
        record_depth: how many levels per side to record. ``None`` records
            everything received. This is the storage dial; it costs fidelity
            (how deep a backtest can walk), never correctness.
        snapshot_seconds: emit a full snapshot when this many seconds of feed
            time have passed since the last one. ``None`` disables the cadence,
            leaving only the venue's own snapshots (reconnects) — which is the
            shipped behaviour and is not recommended.
    """

    def __init__(
        self,
        record_depth: Optional[int] = DEFAULT_RECORD_DEPTH,
        snapshot_seconds: Optional[float] = DEFAULT_SNAPSHOT_SECONDS,
    ) -> None:
        if record_depth is not None and record_depth < 1:
            raise ValueError(f"record_depth must be >= 1 or None, got {record_depth!r}")
        if snapshot_seconds is not None and snapshot_seconds <= 0:
            raise ValueError(f"snapshot_seconds must be > 0 or None, got {snapshot_seconds!r}")
        self.record_depth = record_depth
        self.snapshot_seconds = snapshot_seconds
        self._levels: dict[tuple[str, str], dict[str, dict[float, float]]] = {}
        self._last_snapshot: dict[tuple[str, str], float] = {}

    # -- the callback the recorder installs ----------------------------------
    def normalize(self, book: Any, receipt_timestamp: float) -> list[dict[str, Any]]:
        """Normalize one cryptofeed ``OrderBook`` callback into recorded rows.

        Returns a full snapshot batch (``is_snapshot=True``) when the venue sent
        a snapshot, when this is the first callback for the instrument, or when
        the snapshot cadence is due; otherwise the exact set of level changes
        since the previous callback, including explicit size-0 removals. Returns
        an empty list when the recorded view did not change.
        """
        venue = getattr(book, "exchange", None)
        symbol = getattr(book, "symbol", None)
        base = base_row(venue, symbol, getattr(book, "timestamp", None), receipt_timestamp)
        key = (str(venue), str(symbol))

        inner = getattr(book, "book", book)
        current = {
            side: top_levels(getattr(inner, attr, None), side, self.record_depth)
            for side, attr in SIDES
        }

        previous = self._levels.get(key)
        venue_snapshot = getattr(book, "delta", None) is None
        has_levels = bool(current[BID] or current[ASK])
        cadence_due = (
            self.snapshot_seconds is not None
            and float(receipt_timestamp) - self._last_snapshot.get(key, float("-inf"))
            >= self.snapshot_seconds
        )

        if venue_snapshot or previous is None or (cadence_due and has_levels):
            rows = self._snapshot_rows(base, current)
            if not rows:
                # A snapshot with no rows is invisible to a reader: it cannot
                # signal "restart here", so a reader would keep folding the
                # levels this reset was supposed to discard. Do not pretend it
                # happened — leave the instrument un-based so the next callback
                # takes the snapshot branch again.
                self._levels.pop(key, None)
                return []
            self._levels[key] = current
            self._last_snapshot[key] = float(receipt_timestamp)
            return rows

        rows = self._delta_rows(base, previous, current)
        self._levels[key] = current
        return rows

    # -- row construction -----------------------------------------------------
    @staticmethod
    def _row(base: Mapping[str, Any], side: str, price: float, size: float,
             is_snapshot: bool) -> dict[str, Any]:
        return {**base, S.SIDE: side, S.PRICE: float(price), S.SIZE: float(size),
                S.IS_SNAPSHOT: is_snapshot}

    def _snapshot_rows(self, base, levels) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for side, _attr in SIDES:
            for price in _sorted_prices(levels[side], side):
                rows.append(self._row(base, side, price, levels[side][price], True))
        return rows

    def _delta_rows(self, base, previous, current) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for side, _attr in SIDES:
            before, after = previous[side], current[side]
            # Removals first, then updates. Order is irrelevant to a
            # last-write-wins fold (no price appears twice in one batch); it is
            # fixed only so the emitted stream is deterministic and testable.
            for price in _sorted_prices(set(before) - set(after), side):
                rows.append(self._row(base, side, price, 0.0, False))
            for price in _sorted_prices(after, side):
                if before.get(price) != after[price]:
                    rows.append(self._row(base, side, price, after[price], False))
        return rows

    # -- introspection (tests, diagnostics) -----------------------------------
    def recorded_state(self, venue: str, symbol: str) -> dict[str, dict[float, float]]:
        """The last state written for an instrument. Empty before its first callback."""
        levels = self._levels.get((str(venue), str(symbol)))
        return {BID: {}, ASK: {}} if levels is None else {s: dict(v) for s, v in levels.items()}
