"""Point-in-time L2 book reconstruction from recorded delta frames.

The shared foundation of the cost stack: taker walks, maker queue joins, and
markout mids all need "the book as it was knowable at time *t*". That phrase
is load-bearing — reconstruction filters on ``known_ts <= asof`` (feed receipt
time), never ``event_ts``, so a simulated fill can never see book updates that
had not yet arrived. This is the two-timestamp rule (SPEC §5) applied to
execution simulation.

Reconstruction semantics (matching the recorder's contract in
``cornucopia.recorder.schemas.BOOK_SCHEMA``):

* rows with ``is_snapshot=True`` replace the entire book; the reconstruction
  restarts at the most recent visible snapshot batch,
* later rows are deltas: for each ``(side, price)`` the latest visible size
  wins, and ``size == 0`` removes the level,
* ties in ``known_ts`` are resolved in row order (stable sort), matching the
  order the feed delivered them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from cornucopia.recorder import schemas as S

BID = "bid"
ASK = "ask"
BUY = "buy"
SELL = "sell"


def require_utc_timestamp(ts: pd.Timestamp, name: str) -> pd.Timestamp:
    """Reject naive timestamps loudly — silent tz assumptions are how lookahead
    bugs are born. All recorded frames are tz-aware UTC; cutoffs must be too."""
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware UTC, got naive {ts!r}")
    return ts.tz_convert("UTC")


def require_single_instrument(df: pd.DataFrame, name: str) -> None:
    """The cost functions model one instrument at a time; a frame mixing
    symbols or venues would silently blend books. Fail instead."""
    if df.empty:
        return
    pairs = df[[S.VENUE, S.SYMBOL]].drop_duplicates()
    if len(pairs) > 1:
        raise ValueError(
            f"{name} must contain a single (venue, symbol); got "
            f"{[tuple(r) for r in pairs.itertuples(index=False)]}"
        )


@dataclass(frozen=True)
class BookState:
    """The visible L2 book as-of a ``known_ts`` cutoff.

    ``bids`` is sorted best-first (price descending), ``asks`` best-first
    (price ascending); both have columns ``price`` and ``size`` and contain
    only live levels (size > 0).
    """

    bids: pd.DataFrame
    asks: pd.DataFrame
    asof: pd.Timestamp

    @property
    def best_bid(self) -> Optional[float]:
        return float(self.bids[S.PRICE].iloc[0]) if len(self.bids) else None

    @property
    def best_ask(self) -> Optional[float]:
        return float(self.asks[S.PRICE].iloc[0]) if len(self.asks) else None

    @property
    def mid(self) -> Optional[float]:
        """Midpoint of best bid/ask; None while either side is empty."""
        bb, ba = self.best_bid, self.best_ask
        if bb is None or ba is None:
            return None
        return (bb + ba) / 2.0

    @property
    def spread_bps(self) -> Optional[float]:
        bb, ba = self.best_bid, self.best_ask
        mid = self.mid
        if bb is None or ba is None or mid is None or mid <= 0:
            return None
        return (ba - bb) / mid * 1e4

    def depth_at(self, side: str, price: float) -> float:
        """Displayed size resting at exactly ``price`` on ``side`` (0.0 if the
        level does not exist). Price equality is exact: recorded prices sit on
        the venue tick grid, and callers quote on the same grid."""
        frame = self.bids if side == BID else self.asks
        match = frame[frame[S.PRICE] == price]
        return float(match[S.SIZE].iloc[0]) if len(match) else 0.0


def book_state(book_df: pd.DataFrame, asof: pd.Timestamp, *, validate: bool = True) -> BookState:
    """Reconstruct the book as it was knowable at ``asof`` (a ``known_ts`` cutoff).

    Args:
        book_df: recorded L2 frame conforming to ``BOOK_SCHEMA`` (one instrument).
        asof: tz-aware UTC cutoff; only rows with ``known_ts <= asof`` are visible.
        validate: run the pandera schema on entry (default). Callers doing many
            reconstructions over one already-validated frame may pass False;
            the schema contract still holds because the frame came from
            ``cornucopia.recorder.schemas.validate`` upstream.
    """
    if validate:
        book_df = S.validate(S.CHANNEL_BOOK, book_df)
    require_single_instrument(book_df, "book_df")
    asof = require_utc_timestamp(asof, "asof")

    visible = book_df[book_df[S.KNOWN_TS] <= asof]
    if visible.empty:
        empty = pd.DataFrame({S.PRICE: pd.Series(dtype=float), S.SIZE: pd.Series(dtype=float)})
        return BookState(bids=empty, asks=empty.copy(), asof=asof)

    snapshots = visible[visible[S.IS_SNAPSHOT]]
    if not snapshots.empty:
        # A snapshot replaces the book: restart from the latest visible
        # snapshot batch; levels only known from before it are gone.
        t_snap = snapshots[S.KNOWN_TS].max()
        visible = visible[visible[S.KNOWN_TS] >= t_snap]

    ordered = visible.sort_values(S.KNOWN_TS, kind="stable")
    last = ordered.groupby([S.SIDE, S.PRICE], as_index=False, sort=False).last()
    live = last[last[S.SIZE] > 0]

    bids = (
        live[live[S.SIDE] == BID][[S.PRICE, S.SIZE]]
        .sort_values(S.PRICE, ascending=False)
        .reset_index(drop=True)
    )
    asks = (
        live[live[S.SIDE] == ASK][[S.PRICE, S.SIZE]]
        .sort_values(S.PRICE, ascending=True)
        .reset_index(drop=True)
    )
    return BookState(bids=bids, asks=asks, asof=asof)


def mid_asof(book_df: pd.DataFrame, asof: pd.Timestamp, *, validate: bool = True) -> Optional[float]:
    """Midpoint knowable at ``asof``; None if either side of the book is empty."""
    return book_state(book_df, asof, validate=validate).mid
