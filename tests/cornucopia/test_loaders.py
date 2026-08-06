"""Tests for cornucopia/loaders: stores, PITLoader, PITUniverse (SPEC §5, Track F).

Everything runs against MemoryStore fed by tools/synth_market_data.py — no
arcticdb, no live data (D-031). ArcticStore is a thin delegation wrapper over
the QC ArcticReader and gets a delegation test against a fake reader.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import (  # noqa: E402
    ArcticStore,
    Listing,
    MemoryStore,
    PITLoader,
    PITUniverse,
    PITViolation,
    find_leaks,
)
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

UTC = "UTC"
T0 = pd.Timestamp("2026-01-01T00:00:00Z")


def _store_with_trades(**kwargs) -> tuple[MemoryStore, pd.DataFrame]:
    df = M.generate_trades(seed=11, **kwargs)
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, df)
    return store, df


# --- MemoryStore ------------------------------------------------------------

def test_memory_store_roundtrip_window_is_inclusive_on_known_ts():
    store, df = _store_with_trades(periods=100)
    start = df[S.KNOWN_TS].iloc[10]
    end = df[S.KNOWN_TS].iloc[20]
    out = store.read(S.CHANNEL_TRADES, M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, start, end)
    assert out is not None
    assert out[S.KNOWN_TS].min() == start  # both bounds inclusive
    assert out[S.KNOWN_TS].max() == end
    assert len(out) == 11


def test_memory_store_separates_feeds_and_lists_them():
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(periods=10, seed=1, symbol="BTC-USD"))
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(periods=10, seed=2, symbol="ETH-USD"))
    assert store.list_feeds(S.CHANNEL_TRADES) == [
        (M.DEFAULT_VENUE, "BTC-USD"),
        (M.DEFAULT_VENUE, "ETH-USD"),
    ]
    assert store.list_feeds(S.CHANNEL_BOOK) == []
    out = store.read(S.CHANNEL_TRADES, M.DEFAULT_VENUE, "BTC-USD",
                     T0 - pd.Timedelta(days=1), T0 + pd.Timedelta(days=1))
    assert (out[S.SYMBOL] == "BTC-USD").all()


def test_memory_store_unknown_feed_reads_none():
    store, _ = _store_with_trades(periods=5)
    assert store.read(S.CHANNEL_TRADES, "NOPE", "BTC-USD", T0, T0 + pd.Timedelta(hours=1)) is None


def test_memory_store_rejects_schema_breach():
    store = MemoryStore()
    df = M.generate_trades(periods=5, seed=1)
    df["stowaway_column"] = 1.0
    with pytest.raises(Exception):
        store.ingest(S.CHANNEL_TRADES, df)


def test_memory_store_ingest_accumulates_and_sorts():
    early = M.generate_trades(periods=10, seed=1, start=T0)
    late = M.generate_trades(periods=10, seed=2, start=T0 + pd.Timedelta(minutes=5))
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, late)  # deliberately out of order
    store.ingest(S.CHANNEL_TRADES, early)
    out = store.read(S.CHANNEL_TRADES, M.DEFAULT_VENUE, M.DEFAULT_SYMBOL,
                     T0 - pd.Timedelta(days=1), T0 + pd.Timedelta(days=1))
    assert len(out) == 20
    assert out[S.KNOWN_TS].is_monotonic_increasing


# --- PITLoader --------------------------------------------------------------

def test_load_trades_windows_on_known_ts_sorted_and_schema_valid():
    store, df = _store_with_trades(periods=100)
    loader = PITLoader(store)
    start = df[S.KNOWN_TS].iloc[0]
    end = df[S.KNOWN_TS].iloc[49]
    out = loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, start, end)
    assert len(out) == 50
    assert out[S.KNOWN_TS].is_monotonic_increasing
    assert ((out[S.KNOWN_TS] >= start) & (out[S.KNOWN_TS] <= end)).all()
    S.validate(S.CHANNEL_TRADES, out)  # loader output honors the contract


def test_every_channel_wrapper_loads_its_channel():
    store = MemoryStore()
    store.ingest(S.CHANNEL_BOOK, M.generate_book(periods=20, seed=1))
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(periods=20, seed=1))
    store.ingest(S.CHANNEL_FUNDING, M.generate_funding(periods=5, seed=1))
    store.ingest(S.CHANNEL_OPEN_INTEREST, M.generate_open_interest(periods=20, seed=1))
    loader = PITLoader(store)
    wide = (T0 - pd.Timedelta(days=1), T0 + pd.Timedelta(days=40))
    assert not loader.load_book(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *wide).empty
    assert not loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *wide).empty
    assert not loader.load_funding(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *wide).empty
    assert not loader.load_open_interest(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *wide).empty


def test_missing_feed_loads_empty_frame_with_schema_columns():
    loader = PITLoader(MemoryStore())
    out = loader.load_trades("kraken", "BTC-USD", T0, T0 + pd.Timedelta(hours=1))
    assert out.empty
    assert list(out.columns) == list(S.SCHEMAS[S.CHANNEL_TRADES].columns)


def test_naive_window_bounds_are_refused():
    store, _ = _store_with_trades(periods=5)
    loader = PITLoader(store)
    with pytest.raises(ValueError, match="tz-aware"):
        loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL,
                           pd.Timestamp("2026-01-01"), T0 + pd.Timedelta(hours=1))


def test_inverted_window_is_refused():
    store, _ = _store_with_trades(periods=5)
    loader = PITLoader(store)
    with pytest.raises(ValueError, match="precedes"):
        loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, T0 + pd.Timedelta(hours=1), T0)


def test_unknown_channel_is_refused():
    with pytest.raises(KeyError):
        PITLoader(MemoryStore()).load("no_such_channel", "v", "s", T0, T0)


# --- two-timestamp leak guard ----------------------------------------------

def _leaky_store() -> MemoryStore:
    df = M.generate_trades(periods=200, seed=5, planted_leak=True, leak_frac=0.1)
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, df)
    return store


WIDE = (T0 - pd.Timedelta(days=1), T0 + pd.Timedelta(days=1))


def test_planted_leak_is_refused_by_default():
    loader = PITLoader(_leaky_store())
    with pytest.raises(PITViolation, match="two-timestamp"):
        loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *WIDE)


def test_planted_leak_warn_and_ignore_modes():
    with pytest.warns(UserWarning, match="two-timestamp"):
        out = PITLoader(_leaky_store(), on_leak="warn").load_trades(
            M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *WIDE)
    assert not out.empty
    out = PITLoader(_leaky_store(), on_leak="ignore").load_trades(
        M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *WIDE)
    assert not out.empty


def test_clean_data_passes_the_guard():
    store, df = _store_with_trades(periods=50)
    out = PITLoader(store).load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, *WIDE)
    assert len(out) == len(df)


def test_find_leaks_counts_planted_rows_exactly():
    df = M.generate_trades(periods=200, seed=5, planted_leak=True, leak_frac=0.1)
    assert len(find_leaks(df)) == 20  # leak_frac * periods, planted without replacement
    assert find_leaks(M.generate_trades(periods=200, seed=5)).empty


def test_leak_tolerance_absorbs_documented_clock_skew():
    df = M.generate_trades(periods=200, seed=5, planted_leak=True, leak_frac=0.1)
    # planted leaks put known_ts 1s before event_ts; a 2s allowance masks them,
    # a 0.5s allowance does not.
    assert find_leaks(df, tolerance=pd.Timedelta(seconds=2)).empty
    assert len(find_leaks(df, tolerance=pd.Timedelta(milliseconds=500))) == 20


def test_invalid_on_leak_mode_is_refused():
    with pytest.raises(ValueError, match="on_leak"):
        PITLoader(MemoryStore(), on_leak="explode")


# --- ArcticStore delegation -------------------------------------------------

def test_arctic_store_delegates_to_qc_reader(monkeypatch):
    """ArcticStore is pure delegation; verify wiring without arcticdb."""
    calls = {}

    class FakeReader:
        def list_feeds(self, channel):
            calls["list"] = channel
            return [("kraken", "BTC-USD")]

        def read_window(self, channel, venue, symbol, start, end):
            calls["read"] = (channel, venue, symbol, start, end)
            return pd.DataFrame()

    import cornucopia.qc.arctic_reader as AR
    monkeypatch.setattr(AR, "ArcticReader", lambda uri: FakeReader())
    store = ArcticStore("lmdb://ignored")
    assert store.list_feeds(S.CHANNEL_TRADES) == [("kraken", "BTC-USD")]
    store.read(S.CHANNEL_TRADES, "kraken", "BTC-USD", T0, T0)
    assert calls["list"] == S.CHANNEL_TRADES
    assert calls["read"] == (S.CHANNEL_TRADES, "kraken", "BTC-USD", T0, T0)


# --- PITUniverse ------------------------------------------------------------

_LISTINGS = [
    Listing("kraken", "BTC-USD", pd.Timestamp("2020-01-01", tz=UTC)),
    Listing("kraken", "ETH-USD", pd.Timestamp("2020-06-01", tz=UTC)),
    Listing("kraken", "LUNA-USD", pd.Timestamp("2021-01-01", tz=UTC),
            pd.Timestamp("2022-05-13", tz=UTC)),   # delisted since
    Listing("kraken", "NEWCOIN-USD", pd.Timestamp("2026-01-01", tz=UTC)),  # listed late
]


def test_universe_asof_includes_since_delisted_and_excludes_unborn():
    uni = PITUniverse(_LISTINGS)
    asof = pd.Timestamp("2021-06-01", tz=UTC)
    assert uni.universe(asof) == ["BTC-USD", "ETH-USD", "LUNA-USD"]
    # today: the delisted name is gone, the late listing is present
    today = pd.Timestamp("2026-08-01", tz=UTC)
    assert uni.universe(today) == ["BTC-USD", "ETH-USD", "NEWCOIN-USD"]


def test_universe_interval_boundaries():
    uni = PITUniverse(_LISTINGS)
    listed = pd.Timestamp("2021-01-01", tz=UTC)     # listing moment: included
    delisted = pd.Timestamp("2022-05-13", tz=UTC)   # delisting moment: excluded
    assert "LUNA-USD" in uni.universe(listed)
    assert "LUNA-USD" not in uni.universe(delisted)
    assert "LUNA-USD" in uni.universe(delisted - pd.Timedelta(seconds=1))


def test_universe_venue_filter_and_naive_asof_refused():
    uni = PITUniverse(_LISTINGS)
    asof = pd.Timestamp("2021-06-01", tz=UTC)
    assert uni.universe(asof, venue="binance") == []
    with pytest.raises(ValueError, match="tz-aware"):
        uni.universe(pd.Timestamp("2021-06-01"))


def test_universe_relisting_intervals():
    uni = PITUniverse([
        Listing("kraken", "X-USD", pd.Timestamp("2020-01-01", tz=UTC),
                pd.Timestamp("2021-01-01", tz=UTC)),
        Listing("kraken", "X-USD", pd.Timestamp("2023-01-01", tz=UTC)),
    ])
    assert uni.universe(pd.Timestamp("2020-06-01", tz=UTC)) == ["X-USD"]
    assert uni.universe(pd.Timestamp("2022-01-01", tz=UTC)) == []
    assert uni.universe(pd.Timestamp("2024-01-01", tz=UTC)) == ["X-USD"]


def test_universe_rejects_inverted_interval_and_naive_listing():
    with pytest.raises(ValueError, match="after"):
        PITUniverse([Listing("kraken", "X-USD",
                             pd.Timestamp("2021-01-01", tz=UTC),
                             pd.Timestamp("2020-01-01", tz=UTC))])
    with pytest.raises(ValueError, match="tz-aware"):
        PITUniverse([Listing("kraken", "X-USD", pd.Timestamp("2021-01-01"))])


def test_universe_from_records():
    uni = PITUniverse.from_records([
        {"venue": "kraken", "symbol": "BTC-USD", "listed_ts": "2020-01-01T00:00:00Z"},
        {"venue": "kraken", "symbol": "LUNA-USD", "listed_ts": "2021-01-01T00:00:00Z",
         "delisted_ts": "2022-05-13T00:00:00Z"},
    ])
    assert uni.universe(pd.Timestamp("2021-06-01", tz=UTC)) == ["BTC-USD", "LUNA-USD"]


def test_universe_from_store_marks_stale_feed_retired():
    store = MemoryStore()
    # BTC trades the whole window; DEADCOIN stops after 25s.
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(
        periods=400, seed=1, symbol="BTC-USD", start=T0, freq="250ms"))
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(
        periods=100, seed=2, symbol="DEADCOIN-USD", start=T0, freq="250ms"))
    uni = PITUniverse.from_store(store, stale_after=pd.Timedelta(seconds=30))
    dead = {l.symbol: l for l in uni.listings}["DEADCOIN-USD"]
    assert dead.delisted_ts is not None
    # retirement is dated when we could first have CONCLUDED it (last_seen +
    # stale_after), not at last_seen itself (hindsight).
    last_seen = T0 + pd.Timedelta(milliseconds=250 * 99 + 50)
    assert dead.delisted_ts == last_seen + pd.Timedelta(seconds=30)
    # historical asof: both present; late asof: survivor only
    assert uni.universe(T0 + pd.Timedelta(seconds=10)) == ["BTC-USD", "DEADCOIN-USD"]
    assert uni.universe(T0 + pd.Timedelta(seconds=99)) == ["BTC-USD"]


def test_universe_from_store_empty_store():
    assert PITUniverse.from_store(MemoryStore(), stale_after=pd.Timedelta("1h")).listings == ()
