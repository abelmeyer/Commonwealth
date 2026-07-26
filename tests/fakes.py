"""Lightweight duck-typed stand-ins for cryptofeed callback objects.

The normalizer reads attributes via ``getattr``, so these SimpleNamespace fakes
exercise the real code path without importing cryptofeed. Epochs are float
seconds (cryptofeed convention).
"""
from __future__ import annotations

from types import SimpleNamespace

EVENT_EPOCH = 1_700_000_000.0
RECEIPT_EPOCH = 1_700_000_000.5  # 0.5s later — a plausible feed latency


def make_book(*, delta=None, bids=None, asks=None, ts=EVENT_EPOCH,
              exchange="BINANCE_FUTURES", symbol="BTC-USDT-PERP"):
    inner = SimpleNamespace(bids=bids or {}, asks=asks or {})
    return SimpleNamespace(exchange=exchange, symbol=symbol, timestamp=ts, delta=delta, book=inner)


def make_trade(*, side="BUY", amount=1.5, price=100.0, tid="42", ts=EVENT_EPOCH,
               exchange="BYBIT", symbol="ETH-USDT-PERP"):
    return SimpleNamespace(exchange=exchange, symbol=symbol, side=side, amount=amount,
                           price=price, id=tid, timestamp=ts)


def make_funding(*, rate=0.0001, mark_price=100.0, next_funding_time=EVENT_EPOCH + 28_800,
                 ts=EVENT_EPOCH, exchange="BINANCE_FUTURES", symbol="BTC-USDT-PERP"):
    return SimpleNamespace(exchange=exchange, symbol=symbol, rate=rate, mark_price=mark_price,
                           next_funding_time=next_funding_time, timestamp=ts)


def make_open_interest(*, open_interest=12_345.0, ts=EVENT_EPOCH,
                       exchange="BYBIT", symbol="SOL-USDT-PERP"):
    return SimpleNamespace(exchange=exchange, symbol=symbol, open_interest=open_interest, timestamp=ts)
