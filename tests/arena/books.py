"""Hand-built synthetic books and trades for the fill-model tests.

``tools.synth_market_data`` generates seeded random walks — right for
"does the loop hold up over 10 minutes of data", useless for "did this
order fill". A queue model is only tested by knowing the exact size at the
level, the exact volume that traded there, and therefore the exact fill —
computed by hand in the test, not read back out of the implementation.

So these builders take literal levels and literal trades and produce
schema-valid frames (``cornucopia.recorder.schemas``, validated, so the
fixtures cannot drift from the contract the real recorder writes).

Timeline convention: ``t(n)`` is n seconds after ``T0``, and every builder
takes plain ints, so a test reads as a script — book at t0, trade at t1,
book at t2 — and the expected fill can be worked out from the test body
alone.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S

VENUE = "SYNTH"
ASSET = "BTC-USDT-PERP"
T0 = pd.Timestamp("2026-01-01T00:00:00Z")


def t(seconds: float) -> pd.Timestamp:
    """A known_ts ``seconds`` after the fixture epoch."""
    return T0 + pd.Timedelta(seconds=seconds)


def book_frame(
    ticks: Sequence[Tuple[float, Sequence[Tuple[str, float, float]]]],
    *,
    asset: str = ASSET,
) -> pd.DataFrame:
    """Build a book frame from ``(seconds, [(side, price, size), ...])`` ticks.

    Every row of one tick shares its ``known_ts``, which is what makes it a
    tick as far as ``arena.book.BookTracker`` is concerned. ``event_ts`` is
    set equal to ``known_ts``: these fixtures are about the fill model, and
    a non-zero recording lag would only add a constant that no assertion
    here depends on.
    """
    rows = []
    for i, (seconds, levels) in enumerate(ticks):
        ts = t(seconds)
        for side, price, size in levels:
            rows.append(
                {
                    S.VENUE: VENUE,
                    S.SYMBOL: asset,
                    S.EVENT_TS: ts,
                    S.KNOWN_TS: ts,
                    S.EVENT_TS_IMPUTED: False,
                    S.SIDE: side,
                    S.PRICE: float(price),
                    S.SIZE: float(size),
                    S.IS_SNAPSHOT: i == 0,
                }
            )
    return S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))


def trade_frame(
    trades: Iterable[Tuple[float, str, float, float]],
    *,
    asset: str = ASSET,
) -> pd.DataFrame:
    """Build a trades frame from ``(seconds, taker_side, price, size)`` tuples."""
    rows = []
    for i, (seconds, side, price, size) in enumerate(trades):
        ts = t(seconds)
        rows.append(
            {
                S.VENUE: VENUE,
                S.SYMBOL: asset,
                S.EVENT_TS: ts,
                S.KNOWN_TS: ts,
                S.EVENT_TS_IMPUTED: False,
                S.TRADE_ID: f"synth-{i}",
                S.SIDE: side,
                S.PRICE: float(price),
                S.SIZE: float(size),
            }
        )
    return S.validate(S.CHANNEL_TRADES, pd.DataFrame(rows))


def flat_book(
    seconds: float,
    *,
    bid: float = 100.0,
    bid_size: float = 50.0,
    ask: float = 101.0,
    ask_size: float = 50.0,
) -> Tuple[float, Sequence[Tuple[str, float, float]]]:
    """One two-sided tick — the usual starting state for a fill test."""
    return (seconds, [("bid", bid, bid_size), ("ask", ask, ask_size)])


def stream(
    book_ticks: Optional[Sequence] = None,
    trades: Optional[Iterable] = None,
    *,
    asset: str = ASSET,
):
    """Assemble the event stream the Engine consumes, sorted by known_ts."""
    from arena.events import build_event_stream

    frames = {}
    if book_ticks:
        frames[S.CHANNEL_BOOK] = book_frame(book_ticks, asset=asset)
    if trades:
        frames[S.CHANNEL_TRADES] = trade_frame(trades, asset=asset)
    return build_event_stream(frames)


def submit_once(order_factory, *, after: Optional[pd.Timestamp] = None, n: int = 1):
    """A ``Strategy`` that submits ``n`` orders on the first event it is able to.

    ``order_factory(ctx)`` is called with the ``EventContext``; ``after``
    delays submission until the first event at or past that timestamp, which
    is how a test pins an order's decision time exactly (and therefore its
    arrival time under a latency model). ``n`` > 1 sends several orders on
    that same event — the only way to get two of our own orders resting
    before a given trade, since an order submitted in response to a trade
    arrives after it.
    """
    fired = {"done": False}

    def strategy(ctx):
        if fired["done"]:
            return []
        if after is not None and ctx.known_ts < after:
            return []
        if ctx.mid_prices.get(ASSET) is None:
            return []
        fired["done"] = True
        return [order_factory(ctx) for _ in range(n)]

    return strategy
