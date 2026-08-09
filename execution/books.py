"""Where a simulated fill comes from: recorded L2, or a synthetic ladder.

**One walk, two sources.** The recorded and the synthetic path both end in
``costs.taker.simulate_taker_fill`` — the same displayed-liquidity-only walk
the Arena and the cost stack use (SPEC §6, RULES §3). The synthetic helper here
does not simulate anything; it *builds a recorded-shaped frame* and hands it to
that walk. So a synthetic book cannot be more generous than a recorded one,
because there is no second implementation for it to be generous in. That is the
property this module exists to hold, and
``tests/execution/test_books.py::test_the_synthetic_path_is_the_recorded_walk``
is what would fail if it stopped holding.

**The cutoff is ``known_ts``, always.** Reconstruction filters on feed-receipt
time, never exchange time (the two-timestamp rule, SPEC §5, CLAUDE.md). A fill
simulated at ``asof`` can only consume liquidity that had already arrived.

**Limit prices are enforced by trimming, not by a second walk.** The ladder is
price-sorted best-first, so the levels a limit permits are exactly a prefix of
it. The source measures how much displayed size sits within the limit and asks
the shared walk for that much. The walk is untouched, and the limit cannot
accidentally become a *better* price than the book offered.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import ASK, BID, BUY, SELL, book_state
from costs.taker import simulate_taker_fill
from execution.errors import BookUnavailable

try:  # pragma: no cover - typing shim; py3.9 has Protocol in typing
    from typing import Protocol
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol  # type: ignore

SYNTHETIC_VENUE = "synthetic"


@dataclass(frozen=True)
class SimulatedFill:
    """The marketable portion of an order against one book, at one instant.

    ``unfilled_size`` is reported, never assumed away. Displayed depth that
    does not exist is not liquidity, and filling the remainder at the last
    price walked is the single most flattering thing a fill simulator can do
    (``costs.taker`` refuses it for the same reason).
    """

    instrument: str
    side: str
    requested_size: float
    filled_size: float
    unfilled_size: float
    vwap: "Optional[float]"
    mid: "Optional[float]"
    slippage_bps: "Optional[float]"
    levels_walked: int
    worst_price: "Optional[float]"
    asof: pd.Timestamp


class BookSource(Protocol):
    """Where an adapter gets its liquidity from.

    Two methods, both read-only, both allowed to raise: an implementation that
    cannot answer must say so (``BookUnavailable`` or anything else), because
    the adapter turns a raised exception into a recorded rejection, while a
    fabricated empty book would read as "the market had nothing", which is a
    different and much quieter claim.
    """

    def mid(self, instrument: str, asof: datetime) -> "Optional[float]":  # pragma: no cover - protocol
        ...

    def marketable_fill(
        self,
        instrument: str,
        side: str,
        size: float,
        asof: datetime,
        limit_price: "Optional[float]" = None,
    ) -> SimulatedFill:  # pragma: no cover - protocol
        ...


class RecordedBookSource:
    """A book source over recorded L2 frames, one per instrument.

    Frames are validated once at construction rather than on every call: an
    adapter walks the same frame for every order, and re-running the pandera
    schema per order would make the honest thing (validating) expensive enough
    to be switched off later. The contract still holds downstream because the
    frame that passed here is the frame that gets walked.
    """

    def __init__(
        self,
        frames: "Mapping[str, pd.DataFrame]",
        *,
        validate: bool = True,
    ) -> None:
        checked = {}
        for instrument, frame in frames.items():
            checked[instrument] = S.validate(S.CHANNEL_BOOK, frame) if validate else frame
        self._frames = checked

    @property
    def instruments(self) -> "Tuple[str, ...]":
        return tuple(sorted(self._frames))

    def _frame(self, instrument: str) -> pd.DataFrame:
        try:
            return self._frames[instrument]
        except KeyError:
            raise BookUnavailable(
                f"no recorded book for {instrument!r}; have {self.instruments}"
            ) from None

    def mid(self, instrument: str, asof: datetime) -> "Optional[float]":
        """Midpoint knowable at ``asof``; None while either side is empty.

        None is a real answer here (a one-sided book has no midpoint) and the
        adapter treats it as "this instrument cannot be marked", which denies
        rather than assuming a value.
        """
        state = book_state(self._frame(instrument), pd.Timestamp(asof), validate=False)
        return state.mid

    def marketable_fill(
        self,
        instrument: str,
        side: str,
        size: float,
        asof: datetime,
        limit_price: "Optional[float]" = None,
    ) -> SimulatedFill:
        if side not in (BUY, SELL):
            raise ValueError(f"side must be {BUY!r} or {SELL!r}, got {side!r}")
        if not size > 0:
            raise ValueError(f"size must be > 0, got {size!r}")

        frame = self._frame(instrument)
        cutoff = pd.Timestamp(asof)
        state = book_state(frame, cutoff, validate=False)
        ladder = state.asks if side == BUY else state.bids

        permitted = _size_within_limit(ladder, side, limit_price)
        takeable = min(float(size), permitted)

        if takeable <= 0:
            return SimulatedFill(
                instrument=instrument,
                side=side,
                requested_size=float(size),
                filled_size=0.0,
                unfilled_size=float(size),
                vwap=None,
                mid=state.mid,
                slippage_bps=None,
                levels_walked=0,
                worst_price=None,
                asof=state.asof,
            )

        walk = simulate_taker_fill(
            frame,
            side=side,
            size=takeable,
            decision_ts=cutoff,
            validate=False,
        )
        return SimulatedFill(
            instrument=instrument,
            side=side,
            requested_size=float(size),
            filled_size=walk.filled_size,
            # Measured against what was ASKED for, not against the trimmed
            # size: an order the limit price kept out of the book is unfilled,
            # and reporting it as fully filled at a smaller size would hide
            # exactly the liquidity shortfall the caller needs to see.
            unfilled_size=float(size) - walk.filled_size,
            vwap=walk.vwap,
            mid=walk.mid,
            slippage_bps=walk.slippage_bps,
            levels_walked=walk.levels_walked,
            worst_price=walk.worst_price,
            asof=walk.decision_ts,
        )


def _size_within_limit(
    ladder: pd.DataFrame, side: str, limit_price: "Optional[float]"
) -> float:
    """Displayed size the limit price permits us to take.

    The ladder is best-first, so the permitted levels are a prefix: for a buy,
    every ask at or below the limit; for a sell, every bid at or above it. With
    no limit, everything displayed is permitted.
    """
    if not len(ladder):
        return 0.0
    if limit_price is None:
        return float(ladder[S.SIZE].sum())
    if side == BUY:
        allowed = ladder[ladder[S.PRICE] <= float(limit_price)]
    else:
        allowed = ladder[ladder[S.PRICE] >= float(limit_price)]
    return float(allowed[S.SIZE].sum())


def synthetic_book_frame(
    instrument: str,
    *,
    bids: "Sequence[Tuple[float, float]]",
    asks: "Sequence[Tuple[float, float]]",
    known_ts: datetime,
    venue: str = SYNTHETIC_VENUE,
    event_ts: "Optional[datetime]" = None,
) -> pd.DataFrame:
    """Build a ``BOOK_SCHEMA``-valid snapshot frame from ``(price, size)`` levels.

    This is a *data* helper, not a second simulator: the frame it returns goes
    through the same reconstruction and the same walk as recorded Kraken data.
    A test written against a synthetic book is therefore testing the production
    path, which is the only kind of synthetic test worth having.

    ``event_ts`` defaults to ``known_ts`` and is marked imputed, exactly as the
    recorder does for a venue that omits an exchange timestamp — the loss of
    information stays explicit rather than being invented.
    """
    rows = []
    imputed = event_ts is None
    ets = known_ts if event_ts is None else event_ts
    for side, levels in ((BID, bids), (ASK, asks)):
        for price, size in levels:
            rows.append(
                {
                    S.VENUE: venue,
                    S.SYMBOL: instrument,
                    S.EVENT_TS: pd.Timestamp(ets),
                    S.KNOWN_TS: pd.Timestamp(known_ts),
                    S.EVENT_TS_IMPUTED: imputed,
                    S.SIDE: side,
                    S.PRICE: float(price),
                    S.SIZE: float(size),
                    S.IS_SNAPSHOT: True,
                }
            )
    frame = pd.DataFrame(rows, columns=list(_BOOK_COLUMNS))
    for column in (S.EVENT_TS, S.KNOWN_TS):
        frame[column] = pd.to_datetime(frame[column], utc=True)
    frame[S.PRICE] = frame[S.PRICE].astype(float)
    frame[S.SIZE] = frame[S.SIZE].astype(float)
    frame[S.EVENT_TS_IMPUTED] = frame[S.EVENT_TS_IMPUTED].astype(bool)
    frame[S.IS_SNAPSHOT] = frame[S.IS_SNAPSHOT].astype(bool)
    return S.validate(S.CHANNEL_BOOK, frame)


_BOOK_COLUMNS = (
    S.VENUE,
    S.SYMBOL,
    S.EVENT_TS,
    S.KNOWN_TS,
    S.EVENT_TS_IMPUTED,
    S.SIDE,
    S.PRICE,
    S.SIZE,
    S.IS_SNAPSHOT,
)


def synthetic_book_source(
    books: "Mapping[str, Mapping[str, Iterable]]",
    *,
    known_ts: datetime,
    venue: str = SYNTHETIC_VENUE,
) -> RecordedBookSource:
    """Convenience: ``{instrument: {"bids": [...], "asks": [...]}}`` -> a source.

    Deliberately returns a :class:`RecordedBookSource`. There is no
    ``SyntheticBookSource`` class, because a second class is a second place for
    the two paths to diverge.
    """
    frames = {}
    for instrument, sides in books.items():
        frames[instrument] = synthetic_book_frame(
            instrument,
            bids=list(sides.get("bids", ())),
            asks=list(sides.get("asks", ())),
            known_ts=known_ts,
            venue=venue,
        )
    return RecordedBookSource(frames, validate=False)
