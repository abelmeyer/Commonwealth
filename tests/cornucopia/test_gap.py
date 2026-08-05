"""Unit tests for the feed gap / staleness detector."""
from __future__ import annotations

from cornucopia.recorder import schemas as S
from cornucopia.recorder.gap import GapDetector


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


def _detector(clock):
    return GapDetector(now_fn=clock, book_trade_tolerance=30.0, slow_tolerance=3600.0)


def test_fresh_feed_is_not_stale():
    clock = Clock(0.0)
    d = _detector(clock)
    d.observe("BYBIT", S.CHANNEL_TRADES, "BTC-USDT-PERP")
    clock.t = 10.0
    assert d.stale_feeds() == []


def test_book_feed_goes_stale_past_tolerance():
    clock = Clock(0.0)
    d = _detector(clock)
    d.observe("BYBIT", S.CHANNEL_BOOK, "BTC-USDT-PERP")
    clock.t = 45.0  # > 30s book/trade tolerance
    stale = d.stale_feeds()
    assert len(stale) == 1
    assert stale[0].key.channel == S.CHANNEL_BOOK
    assert stale[0].age_seconds == 45.0


def test_slow_channel_uses_wider_tolerance():
    clock = Clock(0.0)
    d = _detector(clock)
    d.observe("BINANCE_FUTURES", S.CHANNEL_FUNDING, "BTC-USDT-PERP")
    clock.t = 100.0  # well past book tolerance but funding is a slow channel
    assert d.stale_feeds() == []
    clock.t = 4000.0  # now past the 3600s slow tolerance
    assert len(d.stale_feeds()) == 1


def test_trades_use_their_own_wider_tolerance_when_set():
    """A quiet market must not look like a dead feed (D-060).

    The first live VPS night alerted ~40 times on ETH/SOL trades silent 30-85s
    while the book channel never gapped — the feed was healthy and the alert was
    measuring market quiet. With a trades bound set, that silence is tolerated;
    the book's own 30s bound is untouched, so a real outage still fires fast.
    """
    clock = Clock(0.0)
    d = GapDetector(
        now_fn=clock,
        book_trade_tolerance=30.0,
        trade_tolerance=300.0,
        slow_tolerance=3600.0,
    )
    d.observe("KRAKEN", S.CHANNEL_TRADES, "ETH-USD")
    d.observe("KRAKEN", S.CHANNEL_BOOK, "ETH-USD")
    clock.t = 85.0  # the worst silence actually observed live
    stale = d.stale_feeds()
    assert [s.key.channel for s in stale] == [S.CHANNEL_BOOK]
    clock.t = 400.0  # now genuinely past the trades bound too
    assert {s.key.channel for s in d.stale_feeds()} == {S.CHANNEL_BOOK, S.CHANNEL_TRADES}


def test_trade_tolerance_defaults_to_book_bound():
    """Unset trade_tolerance preserves pre-D-060 behaviour."""
    clock = Clock(0.0)
    d = _detector(clock)
    d.observe("KRAKEN", S.CHANNEL_TRADES, "ETH-USD")
    clock.t = 45.0
    assert len(d.stale_feeds()) == 1


def test_message_counts():
    clock = Clock(0.0)
    d = _detector(clock)
    for _ in range(3):
        d.observe("BYBIT", S.CHANNEL_TRADES, "ETH-USDT-PERP")
    (count,) = d.message_counts().values()
    assert count == 3
