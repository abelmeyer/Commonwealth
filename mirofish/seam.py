"""The seam onto recorded Kalshi books: what the market said, at a point in time.

The market benchmark is the part of this harness a motivated reader will attack
first, because it is the part that decides whether "MiroFish beat the market"
means anything. So it is read from the recorded archive under the same
point-in-time discipline as any other feature (SPEC §5, the two-timestamp rule),
and it refuses rather than approximates.

**``known_ts``, never ``event_ts``.** A Kalshi book snapshot carries no exchange
timestamp — the poller sets ``event_ts = known_ts`` with ``event_ts_imputed =
True``, because the poll cadence *is* the book's clock
(``cornucopia/kalshi/normalize.py``). Selecting on ``known_ts <= asof`` is
therefore the only honest filter: it gives the most recent snapshot we could
actually have seen when the forecast was registered, latency included.

**Refusals, not defaults.** No snapshot, a stale snapshot, a one-sided book, a
crossed book, an empty book: each raises
:class:`~mirofish.errors.UnusableMarketQuote`. The tempting alternative — fall
back to the last known price, or to 0.5 — silently substitutes a benchmark
nobody could have traded, and every such substitution flatters the forecaster,
since a benchmark that is not the market's price is easier to beat than one
that is. If a contract has no usable book at registration time, the honest
outcome is that no forecast is registered for it.

**The mid, from both sides.** Kalshi quotes bids on each side of a binary
contract: the YES book is bids to buy YES at *p* cents, the NO book is bids to
buy NO at *q* cents. Since YES and NO settle to 100c together, a NO bid of *q*
is an offer to sell YES at ``100 - q``. So the YES market is
``[best_yes_bid, 100 - best_no_bid]`` and the benchmark probability is its
midpoint. The full quote is kept on the record, not just the mid: the spread is
what tells a later reader whether an apparent edge would have survived crossing
it.

The frame this module reads is the recorded ``kalshi_book`` table exactly as
``cornucopia.recorder.schemas.KALSHI_BOOK_SCHEMA`` defines it, and it is
validated against that schema by default. This package never polls Kalshi and
never touches ``cornucopia/kalshi/`` — it reads what the recorder already
wrote.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from cornucopia.recorder import schemas as S
from mirofish.contracts import MarketQuote
from mirofish.errors import UnusableMarketQuote
from mirofish.record import iso

#: How old a book snapshot may be and still price a forecast. The D3 poller
#: runs a 1-5 minute cadence, so 15 minutes is several missed cycles — old
#: enough to be a recording gap rather than ordinary latency. A quote from
#: before a gap is not the market's price at ``asof``; it is the market's price
#: at some earlier time we are pretending is now.
DEFAULT_MAX_STALENESS = timedelta(minutes=15)

#: A binary contract's two sides settle to this many cents together.
CONTRACT_CENTS = 100


def load_recorded_book(path: Union[str, Path]) -> pd.DataFrame:
    """Read a recorded ``kalshi_book`` parquet export and validate its schema.

    A frame that does not satisfy ``KALSHI_BOOK_SCHEMA`` raises
    ``pandera.errors.SchemaError`` here rather than producing a plausible wrong
    benchmark three functions later.
    """
    frame = pd.read_parquet(path)
    return S.validate(S.CHANNEL_KALSHI_BOOK, frame)


def quote_at(
    book: pd.DataFrame,
    event_ticker: str,
    asof: Union[str, datetime],
    max_staleness: Optional[timedelta] = DEFAULT_MAX_STALENESS,
    validate: bool = True,
) -> MarketQuote:
    """The market's YES quote for ``event_ticker`` as of ``asof``, or a refusal.

    ``asof`` must be timezone-aware (or an ISO-8601 string carrying an offset);
    a naive timestamp is refused by :func:`mirofish.record.iso` rather than
    assumed to be UTC.

    Only rows with ``known_ts <= asof`` are considered, and only the single
    most recent snapshot among them — mixing levels across two snapshots would
    build a book that never existed.
    """
    ticker = str(event_ticker).strip()
    asof_iso = iso(asof)
    asof_ts = pd.Timestamp(asof_iso)

    if validate:
        book = S.validate(S.CHANNEL_KALSHI_BOOK, book)

    if book.empty:
        raise UnusableMarketQuote(ticker, "the recorded book table is empty", asof_iso)

    rows = book[book[S.SYMBOL].astype(str).str.upper() == ticker.upper()]
    if rows.empty:
        raise UnusableMarketQuote(
            ticker, "no recorded book rows for this contract at any time", asof_iso
        )

    # THE point-in-time filter. known_ts is when we could first have seen the
    # snapshot; anything later is the future.
    visible = rows[rows[S.KNOWN_TS] <= asof_ts]
    if visible.empty:
        earliest = pd.Timestamp(rows[S.KNOWN_TS].min())
        raise UnusableMarketQuote(
            ticker,
            f"no book snapshot recorded at or before this time; the first is {earliest.isoformat()}",
            asof_iso,
        )

    snapshot_ts = pd.Timestamp(visible[S.KNOWN_TS].max())
    if max_staleness is not None and (asof_ts - snapshot_ts) > max_staleness:
        raise UnusableMarketQuote(
            ticker,
            f"the most recent snapshot is {snapshot_ts.isoformat()}, "
            f"{(asof_ts - snapshot_ts)} old — beyond the {max_staleness} staleness limit; "
            "this looks like a recording gap, not latency",
            asof_iso,
        )

    snapshot = visible[visible[S.KNOWN_TS] == snapshot_ts]
    yes_bid, yes_depth = _best_bid(snapshot, "yes")
    no_bid, no_depth = _best_bid(snapshot, "no")

    if yes_bid is None and no_bid is None:
        raise UnusableMarketQuote(
            ticker, f"the {snapshot_ts.isoformat()} snapshot has no resting size on either side",
            asof_iso,
        )
    if yes_bid is None or no_bid is None:
        empty_side = "yes" if yes_bid is None else "no"
        raise UnusableMarketQuote(
            ticker,
            f"the {snapshot_ts.isoformat()} snapshot is one-sided (no bids on the "
            f"{empty_side} side), so it implies no two-sided price to benchmark against",
            asof_iso,
        )

    yes_ask = CONTRACT_CENTS - no_bid
    if yes_ask <= yes_bid:
        raise UnusableMarketQuote(
            ticker,
            f"the {snapshot_ts.isoformat()} snapshot is crossed or locked "
            f"(yes bid {yes_bid}c, implied yes ask {yes_ask}c); no mid can be read from it",
            asof_iso,
        )

    return MarketQuote(
        yes_bid_cents=int(yes_bid),
        yes_ask_cents=int(yes_ask),
        quote_known_ts=iso(snapshot_ts.to_pydatetime()),
        depth_yes=int(yes_depth),
        depth_no=int(no_depth),
    )


def _best_bid(snapshot: pd.DataFrame, side: str) -> "tuple[Optional[int], int]":
    """Highest priced bid with resting size on ``side``, and the size there.

    Zero-size levels are ignored rather than treated as the top of book: the
    recorded schema permits ``size >= 0``, and a level with nothing on it is
    not a price anyone could have traded.
    """
    rows = snapshot[(snapshot[S.SIDE] == side) & (snapshot[S.SIZE] > 0)]
    if rows.empty:
        return None, 0
    best = int(rows[S.PRICE].max())
    depth = int(rows.loc[rows[S.PRICE] == best, S.SIZE].sum())
    return best, depth
