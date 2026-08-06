"""build_event_stream: merges channels sorted strictly by known_ts (SPEC §5/§6)."""
import pandas as pd

from cornucopia.recorder import schemas as S

from arena.events import MarketEvent, build_event_stream
from tools.synth_market_data import generate_book, generate_trades

T0 = pd.Timestamp("2026-01-01T00:00:00Z")


def _book_row(known_ts, event_ts, price=100.0):
    return pd.DataFrame(
        {
            S.VENUE: ["SYNTH"],
            S.SYMBOL: ["BTC"],
            S.EVENT_TS: [event_ts],
            S.KNOWN_TS: [known_ts],
            S.EVENT_TS_IMPUTED: [False],
            S.SIDE: ["bid"],
            S.PRICE: [price],
            S.SIZE: [1.0],
            S.IS_SNAPSHOT: [False],
        }
    )


def test_merges_across_channels_sorted_by_known_ts():
    book = generate_book(periods=10, seed=1)
    trades = generate_trades(periods=10, seed=1)
    events = build_event_stream({S.CHANNEL_BOOK: book, S.CHANNEL_TRADES: trades})
    assert len(events) == len(book) + len(trades)
    known_ts_seq = [e.known_ts for e in events]
    assert known_ts_seq == sorted(known_ts_seq)


def test_known_ts_order_can_diverge_from_event_ts_order():
    """A slower channel's earlier event_ts must NOT jump ahead of a faster
    channel's later-but-known-sooner event — this is the whole point of the
    two-timestamp rule: delivery order is known_ts order, never event_ts order.
    """
    # "book" event happens first (event_ts=T0) but has high latency (known at T0+5s).
    slow = _book_row(known_ts=T0 + pd.Timedelta(seconds=5), event_ts=T0, price=100.0)
    # "trades" event happens second (event_ts=T0+1s) but has low latency (known at T0+2s).
    fast_df = pd.DataFrame(
        {
            S.VENUE: ["SYNTH"],
            S.SYMBOL: ["BTC"],
            S.EVENT_TS: [T0 + pd.Timedelta(seconds=1)],
            S.KNOWN_TS: [T0 + pd.Timedelta(seconds=2)],
            S.EVENT_TS_IMPUTED: [False],
            S.TRADE_ID: ["t1"],
            S.SIDE: ["buy"],
            S.PRICE: [200.0],
            S.SIZE: [1.0],
        }
    )

    events = build_event_stream({S.CHANNEL_BOOK: slow, S.CHANNEL_TRADES: fast_df})

    # Sorting by event_ts would put the book event first; known_ts must reverse that.
    assert [e.channel for e in events] == [S.CHANNEL_TRADES, S.CHANNEL_BOOK]
    assert events[0].known_ts < events[1].known_ts


def test_market_event_field_access():
    df = _book_row(known_ts=T0, event_ts=T0, price=42.0)
    [event] = build_event_stream({S.CHANNEL_BOOK: df})
    assert event["price"] == 42.0
    assert event.get("price") == 42.0
    assert event.get("nonexistent", "default") == "default"
    assert isinstance(event, MarketEvent)
