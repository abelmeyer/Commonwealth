"""Unit tests for the batching buffer (size + age flush, validate-on-drain)."""
from __future__ import annotations

import pandas as pd

from cornucopia.recorder import normalize as N
from cornucopia.recorder import schemas as S
from cornucopia.recorder.buffer import ChannelBuffer
from tests.fakes import RECEIPT_EPOCH, make_trade


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


def _rows(n):
    out = []
    for i in range(n):
        out.extend(N.normalize_trade(make_trade(tid=i), RECEIPT_EPOCH))
    return out


def test_flush_on_row_count():
    clock = Clock()
    buf = ChannelBuffer("BYBIT", S.CHANNEL_TRADES, max_rows=3, max_seconds=1000, now_fn=clock)
    buf.add(_rows(2))
    assert not buf.should_flush()
    buf.add(_rows(1))
    assert buf.should_flush()


def test_flush_on_age():
    clock = Clock(100.0)
    buf = ChannelBuffer("BYBIT", S.CHANNEL_TRADES, max_rows=1000, max_seconds=5, now_fn=clock)
    buf.add(_rows(1))
    assert not buf.should_flush()
    clock.t = 106.0  # 6s elapsed > 5s
    assert buf.should_flush()


def test_drain_returns_validated_df_and_resets():
    clock = Clock()
    buf = ChannelBuffer("BYBIT", S.CHANNEL_TRADES, max_rows=10, max_seconds=5, now_fn=clock)
    buf.add(_rows(4))
    df = buf.drain()
    assert isinstance(df, pd.DataFrame) and len(df) == 4
    assert len(buf) == 0
    assert buf.drain() is None  # empty after reset
