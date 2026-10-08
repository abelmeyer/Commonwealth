"""The capped, resumable research cache (Round 20 charter): write/read,
resumability via the on-disk cursor, and the hard cap that refuses rather
than evicts.
"""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("pyarrow", reason="pyarrow is districts/d1's parquet engine — requirements-d1.txt")

from districts.d1 import schemas as S
from districts.d1.cache import CacheCapExceeded, ResearchCache, source_bytes

UTC = "UTC"


def _bars(times, venue="kraken", symbol="BTC-USD"):
    rows = []
    for t in times:
        event_ts = pd.Timestamp(t, tz=UTC)
        rows.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: event_ts + pd.Timedelta(seconds=5),
                S.OPEN: 100.0,
                S.HIGH: 101.0,
                S.LOW: 99.0,
                S.CLOSE: 100.5,
                S.VOLUME: 1.0,
                S.TRADE_COUNT: 3,
            }
        )
    df = pd.DataFrame(rows)
    return S.validate(S.CHANNEL_D1_SPOT_BARS, df)


def test_write_then_read_round_trips(tmp_path):
    cache = ResearchCache(source="kraken", root=tmp_path)
    frame = _bars(["2023-01-01T00:01:00", "2023-01-01T00:02:00"])
    path = cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", frame)
    assert path.is_file()
    back = cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")
    assert len(back) == 2


def test_resume_cursor_is_the_max_known_ts_already_cached(tmp_path):
    cache = ResearchCache(source="kraken", root=tmp_path)
    assert cache.resume_cursor(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", ts_column=S.EVENT_TS) is None
    frame = _bars(["2023-01-01T00:01:00", "2023-01-01T00:02:00"])
    cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", frame)
    cursor = cache.resume_cursor(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", ts_column=S.EVENT_TS)
    assert cursor == pd.Timestamp("2023-01-01T00:02:00", tz=UTC)


def test_writing_an_overlapping_page_deduplicates_on_event_ts(tmp_path):
    cache = ResearchCache(source="kraken", root=tmp_path)
    cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", _bars(["2023-01-01T00:01:00", "2023-01-01T00:02:00"]))
    # A resumed pull's first page legitimately repeats the last cached row.
    cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", _bars(["2023-01-01T00:02:00", "2023-01-01T00:03:00"]))
    back = cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")
    assert sorted(back[S.EVENT_TS].astype(str)) == [
        "2023-01-01 00:01:00+00:00",
        "2023-01-01 00:02:00+00:00",
        "2023-01-01 00:03:00+00:00",
    ]


def test_cap_refuses_and_writes_nothing(tmp_path):
    cache = ResearchCache(source="kraken", root=tmp_path, cap_bytes=1)  # impossibly small
    frame = _bars(["2023-01-01T00:01:00"])
    with pytest.raises(CacheCapExceeded):
        cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", frame)
    assert not cache.feed_path(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD").is_file()
    assert source_bytes("kraken", tmp_path) == 0


def test_cap_refusal_never_evicts_prior_data(tmp_path):
    """A cap breach on a SECOND write must not touch what the first write landed."""
    cache = ResearchCache(source="kraken", root=tmp_path, cap_bytes=10_000_000)
    cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", _bars(["2023-01-01T00:01:00"]))
    before = cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")
    assert len(before) == 1

    # Now shrink the cap below what is already on disk, so ANY further write refuses.
    cache.cap_bytes = 1
    with pytest.raises(CacheCapExceeded):
        cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "ETH-USD", _bars(["2023-01-01T00:01:00"], symbol="ETH-USD"))

    after = cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")
    assert len(after) == 1  # untouched
    assert not cache.feed_path(S.CHANNEL_D1_SPOT_BARS, "kraken", "ETH-USD").is_file()


def test_cap_counts_the_new_file_once(tmp_path):
    """Rewriting a feed at exactly the cap fits: the temp file is not double-counted."""
    cache = ResearchCache(source="kraken", root=tmp_path, cap_bytes=10_000_000)
    frame = _bars(["2023-01-01T00:01:00"])
    path = cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", frame)
    cache.cap_bytes = path.stat().st_size
    cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", frame)
    assert source_bytes("kraken", tmp_path) == cache.cap_bytes


def test_cap_is_per_source_not_global(tmp_path):
    kraken_cache = ResearchCache(source="kraken", root=tmp_path, cap_bytes=10_000_000)
    kraken_cache.write(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD", _bars(["2023-01-01T00:01:00"]))
    assert source_bytes("kraken", tmp_path) > 0
    assert source_bytes("bybit", tmp_path) == 0


@pytest.mark.parametrize("bad_source", ["../escape", "a/b", ".", ".."])
def test_invalid_source_names_are_refused(tmp_path, bad_source):
    with pytest.raises(ValueError):
        ResearchCache(source=bad_source, root=tmp_path)
