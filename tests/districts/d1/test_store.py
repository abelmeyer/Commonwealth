"""D1CacheStore: unclamped research reads, and the RULES §1 D1 holdout clamp
via `for_tribute` — mirroring cornucopia.loaders.pit.PITLoader's pattern
exactly (this track's read-only reference), reusing holdout.crystallize
rather than reimplementing the D1 rule.
"""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("pyarrow", reason="pyarrow is districts/d1's parquet engine — requirements-d1.txt")

from holdout import HoldoutReachError, MANIFEST_KEY, crystallize

from districts.d1 import schemas as S
from districts.d1.cache import ResearchCache
from districts.d1.store import D1CacheStore

UTC = "UTC"


def _bars(times, symbol="BTC-USD"):
    rows = []
    for t in times:
        event_ts = pd.Timestamp(t, tz=UTC)
        rows.append(
            {
                S.VENUE: "kraken", S.SYMBOL: symbol,
                S.EVENT_TS: event_ts, S.KNOWN_TS: event_ts + pd.Timedelta(seconds=5),
                S.OPEN: 100.0, S.HIGH: 101.0, S.LOW: 99.0, S.CLOSE: 100.5,
                S.VOLUME: 1.0, S.TRADE_COUNT: 3,
            }
        )
    return S.validate(S.CHANNEL_D1_SPOT_BARS, pd.DataFrame(rows))


def _cache(tmp_path):
    cache = ResearchCache(source="kraken", root=tmp_path)
    cache.write(
        S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
        _bars(["2023-01-01T00:01:00", "2023-06-01T00:01:00", "2024-01-01T00:01:00"]),
    )
    return cache


def test_unclamped_read_is_allowed(tmp_path):
    """Legitimate research use: pit.py's own doctrine — "a guard that forced
    them to invent a boundary would teach people to invent boundaries"."""
    store = D1CacheStore(_cache(tmp_path))
    out = store.read(
        S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
        pd.Timestamp("2020-01-01", tz=UTC), pd.Timestamp("2025-01-01", tz=UTC),
    )
    assert len(out) == 3


def test_list_feeds_names_the_written_feed(tmp_path):
    store = D1CacheStore(_cache(tmp_path))
    assert store.list_feeds(S.CHANNEL_D1_SPOT_BARS) == [("kraken", "BTC-USD")]


def test_list_feeds_empty_for_unknown_channel(tmp_path):
    store = D1CacheStore(_cache(tmp_path))
    assert store.list_feeds("not_a_channel") == []


def test_for_tribute_refuses_a_manifest_with_no_crystallized_snapshot(tmp_path):
    store_cache = _cache(tmp_path)
    with pytest.raises(HoldoutReachError):
        D1CacheStore.for_tribute(store_cache, {})


def test_for_tribute_forward_boundary_refuses_a_window_past_registration(tmp_path):
    """RULES §1 D1: "all market data recorded after a tribute's registration
    timestamp is that tribute's holdout"."""
    registered_at = pd.Timestamp("2023-06-01T00:00:00", tz=UTC)
    boundary = crystallize("D1", registered_at)
    frontmatter = {MANIFEST_KEY: boundary.to_snapshot()}
    store = D1CacheStore.for_tribute(_cache(tmp_path), frontmatter)

    with pytest.raises(HoldoutReachError):
        store.read(
            S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
            pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2024-01-01", tz=UTC),  # crosses registration
        )


def test_for_tribute_allows_a_window_entirely_before_registration(tmp_path):
    registered_at = pd.Timestamp("2023-06-01T00:00:00", tz=UTC)
    boundary = crystallize("D1", registered_at)
    frontmatter = {MANIFEST_KEY: boundary.to_snapshot()}
    store = D1CacheStore.for_tribute(_cache(tmp_path), frontmatter)

    out = store.read(
        S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
        pd.Timestamp("2022-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC),
    )
    assert len(out) == 1


def test_for_tribute_historical_clause_locks_the_most_recent_20_percent(tmp_path):
    """RULES §1 D1 historical clause: "for any pre-recording historical window
    used, the most recent 20% of that window is additionally locked ...
    crystallized at the tribute's registration timestamp"."""
    registered_at = pd.Timestamp("2024-06-01T00:00:00", tz=UTC)
    historical_window = (pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2024-01-01", tz=UTC))
    boundary = crystallize("D1", registered_at, historical_window=historical_window)
    frontmatter = {MANIFEST_KEY: boundary.to_snapshot()}
    store = D1CacheStore.for_tribute(_cache(tmp_path), frontmatter)

    # The historical window's locked most-recent 20% is roughly Oct 2023 ->
    # Jan 2024 (20% of the 365-day span); the cache holds bars at 2023-01-01
    # and 2023-06-01, both well before that locked slice, so a window that
    # reaches only as far as 2023-06-02 must be ALLOWED and see both.
    out = store.read(
        S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
        pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-06-02", tz=UTC),
    )
    assert len(out) == 2

    # A window reaching into the locked most-recent 20% must be refused, even
    # though it is still entirely BEFORE the registration timestamp.
    with pytest.raises(HoldoutReachError):
        store.read(
            S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
            pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-12-01", tz=UTC),
        )
