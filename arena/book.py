"""L2 depth reconstruction from the recorded book channel (SPEC §6, Track X).

``MidPriceTracker`` (``arena.pricing``) keeps only the touch — enough to mark
a position, not enough to answer "how much size was sitting in front of MY
order at that price?". That question is what the queue-position fill model
(``arena.fills.QueueFillModel``) is built on, and answering it needs the
whole level, not just the best one.

**Tick semantics.** The recorded book channel carries per-``known_ts`` level
snapshots, not a strictly incremental delta feed (the same fact
``arena.pricing`` documents and handles by resetting its touch per group).
This tracker follows the identical convention: rows sharing a ``known_ts``
for one asset form one *tick*, and a tick replaces the previous tick's
levels wholesale. A tick is therefore the atomic unit of book information —
you do not know a tick until every row of it has been delivered.

That has one consequence worth stating plainly, because it is the thing a
reader will otherwise mistake for a bug: **the committed book lags the
stream by at most one open tick.** ``size_at``/``best_bid``/``best_ask``
report the last *complete* tick, never a half-assembled one. Since the event
stream is globally sorted by ``known_ts`` (``arena.events``), the arrival of
any event at a later ``known_ts`` proves the open tick is finished, so the
lag closes on the very next timestamp. The direction of the lag matters:
information is recognised *late*, never early, so nothing here can leak a
future book state backwards. That is the two-timestamp rule (CLAUDE.md,
SPEC §5/§6) holding at the depth layer.

Closing a tick emits a ``BookUpdate``: which assets committed, and every
level whose size changed. A size *decrease* at a level is the raw material
for the cancellation half of the queue model — but this module deliberately
does not try to split a decrease into "traded" versus "cancelled". It cannot:
it has no idea which trades the consumer cares about. It reports the
decrease; ``arena.fills`` nets it against the volume it watched trade at
that level and applies the configured cancellation assumption.

Known divergence from ``costs.book``, measured (2026-08-12, Track arena-honesty)
--------------------------------------------------------------------------------
**The "per-known_ts level snapshots" claim above is true of the SYNTHETIC
generator and false of the real recorder, and this module currently follows
the synthetic reading.** ``tools.synth_market_data.generate_book`` emits the
whole ladder under one ``known_ts`` per tick, so replacing wholesale is
right there. The recorded ``book_l2`` frames in ``fixtures/real/`` are a
delta feed: 90,249 BTC-USD rows across ~74,000 distinct timestamps, i.e.
roughly ONE level update per timestamp. Under tick-replace semantics each of
those single rows wipes the rest of the book, so the reconstruction is
almost never two-sided.

Measured on the committed BTC-USD fixture: of 90,249 book events, **130**
leave a two-sided committed book, and the end state is one bid level and no
asks. Consequently every taker fill in an Arena run over that fixture is
reported ``one_sided`` by ``arena.taker`` — 0 of 632 walkable — and
``QueueFillModel`` sizes its queue against a book that is not there.

``costs.book.book_state`` implements the recorder's documented contract
instead (``cornucopia.recorder.schemas.BOOK_SCHEMA``: ``is_snapshot`` rows
replace the book, later rows are deltas, ``size == 0`` removes) and gets a
real ladder out of the same frames. On the same fixture it recovers a book
at 27 of 632 BTC-USD fill instants — of which 22 reconstruct CROSSED, the
separate D-114 depth-cap defect — so fixing the reader would raise walk
coverage from 0/632 to 5/632, not to anything usable. That is why this was
recorded rather than changed here: the fix belongs with the recorder fix it
would otherwise be mistaken for, it changes every fill-model result built on
the synthetic generator, and ``tests/arena/test_book_reconstruction_divergence.py``
pins the divergence so it cannot be forgotten or silently "fixed" twice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S

from arena.events import MarketEvent

BID = "bid"
ASK = "ask"
_SIDES = (BID, ASK)

# Book and trade prices arrive as floats parsed from decimal venue strings.
# Keying levels on the raw float would make 100.10 and 100.10000000000001
# different price levels; rounding to 10 decimals is far finer than any
# venue tick and collapses that noise. Not a tolerance for *comparison* —
# see ``arena.fills`` for that — just a stable dictionary key.
_PRICE_KEY_DECIMALS = 10


def price_key(price: float) -> float:
    """Canonical dictionary key for a price level."""
    return round(float(price), _PRICE_KEY_DECIMALS)


@dataclass(frozen=True)
class LevelChange:
    """One price level's size changing when a book tick committed."""

    asset: str
    side: str  # BID or ASK
    price: float
    old_size: float
    new_size: float
    known_ts: pd.Timestamp

    @property
    def decrease(self) -> float:
        """Size that left this level, >= 0 (0 if the level grew)."""
        return max(0.0, self.old_size - self.new_size)


@dataclass(frozen=True)
class BookUpdate:
    """What committing zero or more book ticks produced.

    ``committed_assets`` is reported separately from ``changes`` on purpose:
    a tick that commits with every level unchanged emits no ``LevelChange``,
    yet a consumer netting traded volume against book decreases still needs
    to know its accounting window just closed.
    """

    committed_assets: Tuple[str, ...] = ()
    changes: Tuple[LevelChange, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.committed_assets or self.changes)


EMPTY_UPDATE = BookUpdate()


@dataclass
class _Tick:
    """Levels being accumulated for one asset at one known_ts."""

    known_ts: pd.Timestamp
    levels: Dict[str, Dict[float, float]] = field(
        default_factory=lambda: {BID: {}, ASK: {}}
    )


class BookTracker:
    """Per-asset L2 depth, rebuilt from the book channel one tick at a time."""

    def __init__(self) -> None:
        self._levels: Dict[str, Dict[str, Dict[float, float]]] = {}
        self._open: Dict[str, _Tick] = {}

    # --- reads (always the last COMPLETE tick) ------------------------------

    def size_at(
        self, asset: str, side: str, price: float, *, include_open: bool = False
    ) -> float:
        """Visible size resting at ``price`` on ``side``; 0.0 if no such level.

        This is other participants' size only — the Arena's own orders are
        never written back into the recorded feed, so an order joining this
        level joins *behind* exactly this much size.

        ``include_open`` prefers the still-open tick's quote for this exact
        price when it has one. That is not a peek at incomplete information:
        every row of the open tick has already been delivered and carries a
        ``known_ts`` no later than now, so its quote for one specific price
        is as legitimately known as the committed book's. The default stays
        False because a *partial* tick is a bad picture of the book as a
        whole (half its levels may be missing), and best_bid/best_ask/levels
        would be wrong if built from one. Asking about a single price is the
        case where the distinction does not apply — and it is the case a
        queue model needs, since an order submitted in the middle of a tick
        would otherwise size its queue from the tick before last.
        """
        key = price_key(price)
        if include_open:
            tick = self._open.get(asset)
            if tick is not None and key in tick.levels.get(side, {}):
                return tick.levels[side][key]
        book = self._levels.get(asset)
        if book is None:
            return 0.0
        return book.get(side, {}).get(key, 0.0)

    def best_bid(self, asset: str) -> Optional[float]:
        return self._best(asset, BID, max)

    def best_ask(self, asset: str) -> Optional[float]:
        return self._best(asset, ASK, min)

    def levels(self, asset: str, side: str) -> Dict[float, float]:
        """A defensive copy of one side of one asset's committed book."""
        return dict(self._levels.get(asset, {}).get(side, {}))

    def _best(self, asset: str, side: str, pick) -> Optional[float]:
        levels = self._levels.get(asset, {}).get(side, {})
        return pick(levels) if levels else None

    # --- writes ------------------------------------------------------------

    def observe(self, event: MarketEvent) -> BookUpdate:
        """Feed one event; returns whatever ticks that event proved complete.

        Every event closes any tick stamped strictly before it, whatever
        channel or asset the event belongs to — the stream is globally
        known_ts-ordered, so a later timestamp is proof that no further rows
        of an earlier tick are coming. A trade print therefore commits the
        book tick that preceded it, which is exactly what a queue model
        needs: the book state it joins is the freshest complete one.
        """
        update = self._close_before(event.known_ts)
        if event.channel == S.CHANNEL_BOOK:
            self._accumulate(event)
        return update

    def flush(self) -> BookUpdate:
        """Commit every still-open tick — call once at end of stream."""
        return self._commit_assets(sorted(self._open))

    def _close_before(self, known_ts: pd.Timestamp) -> BookUpdate:
        stale = sorted(a for a, tick in self._open.items() if tick.known_ts < known_ts)
        return self._commit_assets(stale) if stale else EMPTY_UPDATE

    def _commit_assets(self, assets: Iterable[str]) -> BookUpdate:
        committed: list[str] = []
        changes: list[LevelChange] = []
        for asset in assets:
            tick = self._open.pop(asset)
            changes.extend(self._commit(asset, tick))
            committed.append(asset)
        if not committed:
            return EMPTY_UPDATE
        return BookUpdate(committed_assets=tuple(committed), changes=tuple(changes))

    def _commit(self, asset: str, tick: _Tick) -> list[LevelChange]:
        old = self._levels.get(asset, {BID: {}, ASK: {}})
        # A level quoted at size 0 is a removal (BOOK_SCHEMA allows size == 0
        # explicitly); it must not survive into the committed book, but it
        # must still show up below as a decrease against its old size.
        new = {side: {p: s for p, s in tick.levels[side].items() if s > 0} for side in _SIDES}

        changes: list[LevelChange] = []
        for side in _SIDES:
            for price in sorted(set(old[side]) | set(new[side])):
                old_size = old[side].get(price, 0.0)
                new_size = new[side].get(price, 0.0)
                if old_size != new_size:
                    changes.append(
                        LevelChange(
                            asset=asset,
                            side=side,
                            price=price,
                            old_size=old_size,
                            new_size=new_size,
                            known_ts=tick.known_ts,
                        )
                    )
        self._levels[asset] = new
        return changes

    def view(self) -> "BookView":
        """A read-only handle on this tracker, for the strategy callback."""
        return BookView(self)

    def _accumulate(self, event: MarketEvent) -> None:
        asset = event.symbol
        tick = self._open.get(asset)
        if tick is None or tick.known_ts != event.known_ts:
            # _close_before already committed anything older, so a mismatch
            # here can only be the first tick for this asset.
            tick = _Tick(known_ts=event.known_ts)
            self._open[asset] = tick

        side = event.get(S.SIDE)
        price = event.get(S.PRICE)
        size = event.get(S.SIZE)
        if side not in _SIDES or price is None or size is None:
            return
        tick.levels[side][price_key(price)] = float(size)


class BookView:
    """What a strategy is allowed to ask the book (SPEC §5/§6).

    A passive strategy has to know where the touch is — quoting a limit
    order without it is guessing, and a queue-position model you cannot
    place a well-formed order into is not usable. So the Engine hands the
    strategy this.

    It is a *view*, not the tracker: reads only, and only of the last
    complete tick. There is deliberately no ``observe``, no ``flush``, and
    no ``include_open`` here. The first two would let a strategy desequence
    the book it is reading; the third is a fill-model concern (an order
    sizing its own queue) and would hand the strategy a half-assembled tick
    to reason about.

    The two-timestamp rule holds for the same structural reason it holds for
    ``EventContext`` itself (D-069): every value reachable through this
    object was written by an event already delivered, and there is no field
    anywhere on it through which a later ``known_ts`` could be reached.
    """

    __slots__ = ("_tracker",)

    def __init__(self, tracker: BookTracker) -> None:
        self._tracker = tracker

    def best_bid(self, asset: str) -> Optional[float]:
        return self._tracker.best_bid(asset)

    def best_ask(self, asset: str) -> Optional[float]:
        return self._tracker.best_ask(asset)

    def size_at(self, asset: str, side: str, price: float) -> float:
        return self._tracker.size_at(asset, side, price)

    def levels(self, asset: str, side: str) -> Dict[float, float]:
        return self._tracker.levels(asset, side)

    def spread(self, asset: str) -> Optional[float]:
        bid, ask = self.best_bid(asset), self.best_ask(asset)
        return ask - bid if bid is not None and ask is not None else None
