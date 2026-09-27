"""Helpers for the tape tests: a controllable clock and canonical batches."""
from __future__ import annotations

import datetime as dt

import pandas as pd

UTC = dt.timezone.utc


class Clock:
    def __init__(self, when: dt.datetime) -> None:
        self.t = when.timestamp()

    def __call__(self) -> float:
        return self.t

    def advance(self, **kwargs) -> None:
        self.t += dt.timedelta(**kwargs).total_seconds()

    @property
    def now(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.t, tz=UTC)


def at(*args) -> dt.datetime:
    return dt.datetime(*args, tzinfo=UTC)


def trades(known, n=3, venue="KRAKEN", symbol="BTC-USD", step_ms=1, lag_ms=0, id_prefix="t"):
    """``n`` trades with known_ts from ``known`` in ``step_ms`` steps; event_ts ``lag_ms`` earlier."""
    k0 = pd.Timestamp(known)
    known_ts = [k0 + pd.Timedelta(milliseconds=i * step_ms) for i in range(n)]
    return pd.DataFrame({
        "venue": [venue] * n,
        "symbol": [symbol] * n,
        "event_ts": [k - pd.Timedelta(milliseconds=lag_ms) for k in known_ts],
        "known_ts": known_ts,
        "event_ts_imputed": [False] * n,
        "trade_id": [f"{id_prefix}{k0.value}-{i}" for i in range(n)],
        "side": ["buy", "sell"] * (n // 2) + ["buy"] * (n % 2),
        "price": [100.0 + i for i in range(n)],
        "size": [1.0] * n,
    })


def kalshi_book(known, ticker="KXTEST-26AUG-T3.0", n=2):
    k = pd.Timestamp(known)
    return pd.DataFrame({
        "venue": ["KALSHI"] * n,
        "symbol": [ticker] * n,
        "event_ts": [k] * n,
        "known_ts": [k] * n,
        "event_ts_imputed": [True] * n,
        "side": ["yes", "no"][:n] + ["yes"] * max(0, n - 2),
        "price": [43 + i for i in range(n)],
        "size": [10] * n,
        "is_snapshot": [True] * n,
    })
