"""Lookahead audit over the tape read path (D-193): what PITLoader reads since the
recorder left ArcticDB.

The point-in-time guarantees never lived in the store — PITLoader checks the
holdout boundary before the store is touched, re-filters ``known_ts`` to the
window, re-validates the schema and refuses ``known_ts < event_ts`` — so these
tests prove the new store cannot route around any of that, on every surface a
row can come from: a sealed hourly part, a compacted day, and an open spool.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from cornucopia.loaders.pit import PITLoader, PITViolation
from cornucopia.loaders.store import MemoryStore, TapeStore
from cornucopia.recorder import schemas as S
from cornucopia.tape import compact as C
from cornucopia.tape.writer import TapeWriter
from holdout import HoldoutReachError, crystallize

UTC = dt.timezone.utc


def _ts(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz="UTC")


def _trades(start: pd.Timestamp, minutes: int, lag_ms: int = 5) -> pd.DataFrame:
    known = [start + pd.Timedelta(minutes=i) for i in range(minutes)]
    return pd.DataFrame({
        "venue": "KRAKEN", "symbol": "BTC-USD",
        "event_ts": [k - pd.Timedelta(milliseconds=lag_ms) for k in known],
        "known_ts": known,
        "event_ts_imputed": False,
        "trade_id": [f"t{i}" for i in range(minutes)],
        "side": "buy", "price": 100.0 + np.arange(minutes), "size": 1.0,
    })


class _Clock:
    def __init__(self, when: pd.Timestamp) -> None:
        self.t = when.timestamp()

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def tape(tmp_path):
    """Three states at once: a compacted day (08-31), sealed parts (09-01 10:00-11:59)
    and an open spool (09-01 12:00-12:29) — plus the same rows in a MemoryStore."""
    clock = _Clock(_ts("2026-08-31 00:00"))
    w = TapeWriter(tmp_path, now_fn=clock)
    frames = []
    for hour_start, n in (("2026-08-31 22:00", 120), ("2026-09-01 10:00", 120), ("2026-09-01 12:00", 30)):
        start = _ts(hour_start)
        for chunk in range(0, n, 60):
            df = _trades(start + pd.Timedelta(minutes=chunk), min(60, n - chunk))
            clock.t = (start + pd.Timedelta(minutes=chunk + 59, seconds=30)).timestamp()
            w.write("trades", df)
            frames.append(df)
        if hour_start.startswith("2026-08-31"):
            clock.t = _ts("2026-09-01 02:00").timestamp()
            w.roll()
            C.compact_closed(tmp_path, _ts("2026-09-01 02:00").to_pydatetime())
    clock.t = _ts("2026-09-01 12:30").timestamp()
    w.roll()  # seals hours 10 and 11; hour 12 stays in the open spool
    memory = MemoryStore()
    memory.ingest("trades", pd.concat(frames, ignore_index=True))
    return TapeStore(tmp_path), memory


def test_the_fixture_really_covers_all_three_surfaces(tape, tmp_path):
    names = sorted(p.name for p in tmp_path.rglob("*.parquet"))
    assert any(n.startswith("live-c-") for n in names)
    assert any(n.startswith("live-20260901T10") for n in names)
    assert list((tmp_path / "_spool" / "trades").glob("*.arrows"))


@pytest.mark.parametrize("asof", [
    "2026-08-31 23:59:00", "2026-09-01 00:00:00", "2026-09-01 10:30:00",
    "2026-09-01 11:59:00.000000001", "2026-09-01 12:10:00", "2026-09-01 12:29:00",
])
def test_nothing_known_after_the_asof_is_ever_returned(tape, asof):
    store, _ = tape
    asof = _ts(asof)
    df = PITLoader(store).load_trades("KRAKEN", "BTC-USD", _ts("2026-08-01"), asof)
    assert not df.empty
    assert (df[S.KNOWN_TS] <= asof).all()
    # the store itself windows too, for a caller that forgot the loader
    raw = store.read("trades", "KRAKEN", "BTC-USD", _ts("2026-08-01"), asof)
    assert (raw[S.KNOWN_TS] <= asof).all()


@pytest.mark.parametrize("window", [
    ("2026-08-31 22:30", "2026-09-01 10:30"),
    ("2026-09-01 11:00", "2026-09-01 12:15"),
    ("2026-08-31 00:00", "2026-09-02 00:00"),
    ("2026-09-01 12:29", "2026-09-01 12:29"),
])
def test_the_tape_serves_exactly_what_the_reference_store_serves(tape, window):
    store, memory = tape
    start, end = (_ts(w) for w in window)
    got = PITLoader(store).load_trades("KRAKEN", "BTC-USD", start, end)
    want = PITLoader(memory).load_trades("KRAKEN", "BTC-USD", start, end)
    pd.testing.assert_frame_equal(got, want)


def test_a_planted_leak_written_through_the_tape_is_refused(tmp_path):
    clock = _Clock(_ts("2026-09-01 10:30"))
    w = TapeWriter(tmp_path, now_fn=clock)
    leak = _trades(_ts("2026-09-01 10:00"), 10)
    leak.loc[4, "event_ts"] = leak.loc[4, "known_ts"] + pd.Timedelta(seconds=1)  # "known" before it happened
    w.write("trades", leak)
    loader = PITLoader(TapeStore(tmp_path))
    with pytest.raises(PITViolation):
        loader.load_trades("KRAKEN", "BTC-USD", _ts("2026-09-01 09:00"), _ts("2026-09-01 11:00"))
    clock.t = _ts("2026-09-01 11:30").timestamp()
    w.roll()  # the same leak, now sealed in a part: still refused
    with pytest.raises(PITViolation):
        loader.load_trades("KRAKEN", "BTC-USD", _ts("2026-09-01 09:00"), _ts("2026-09-01 11:00"))


class _SpyTape(TapeStore):
    def __init__(self, root):
        super().__init__(root)
        self.reads = 0

    def read(self, *args, **kwargs):
        self.reads += 1
        return super().read(*args, **kwargs)


def test_the_holdout_guard_fires_before_the_tape_is_read(tape, tmp_path):
    registered = _ts("2026-09-01 11:00")
    store = _SpyTape(tmp_path)
    loader = PITLoader(store, holdout=crystallize("D1", registered))
    with pytest.raises(HoldoutReachError):
        loader.load_trades("KRAKEN", "BTC-USD", _ts("2026-08-31"), _ts("2026-09-01 12:00"))
    assert store.reads == 0
    df = loader.load_trades("KRAKEN", "BTC-USD", _ts("2026-08-31"), registered)
    assert store.reads == 1 and (df[S.KNOWN_TS] <= registered).all()


def test_a_day_file_holds_only_its_own_known_ts_day(tape, tmp_path):
    import pyarrow.parquet as pq

    for path in tmp_path.rglob("*.parquet"):
        date = path.parent.name
        known = pq.read_table(path, columns=[S.KNOWN_TS]).to_pandas()[S.KNOWN_TS]
        assert (known.dt.strftime("%Y-%m-%d") == date).all(), path


def test_rows_are_served_in_known_ts_order_across_surfaces(tape):
    store, _ = tape
    df = PITLoader(store).load_trades("KRAKEN", "BTC-USD", _ts("2026-08-31"), _ts("2026-09-02"))
    assert df[S.KNOWN_TS].is_monotonic_increasing and len(df) == 270
