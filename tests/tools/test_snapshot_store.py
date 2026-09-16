"""tools/snapshot_store.py over fake reader/writer — no ArcticDB in tests (D-172)."""
from __future__ import annotations

import pandas as pd
import pytest

from tools import snapshot_store as ss


def _frame(ts: "list[str]") -> pd.DataFrame:
    idx = pd.DatetimeIndex(pd.to_datetime(ts, utc=True), name="known_ts")
    return pd.DataFrame({"price": range(len(ts)), "known_ts": idx}, index=idx)


class FakeReader:
    """``row_count`` returns None by default: an unknown size means "chunk it"."""

    def __init__(self, feeds, fail=(), counts=None):
        self.feeds = feeds
        self.fail = set(fail)
        self.counts = counts  # None = size unknown; dict = per-feed row count
        self.reads: "list[tuple]" = []

    def row_count(self, channel, venue, symbol):
        if self.counts is None:
            return None
        return self.counts.get((channel, venue, symbol))

    def list_feeds(self, channel):
        return sorted({(v, s) for (c, v, s) in self.feeds if c == channel})

    def first_known_ts(self, channel, venue, symbol):
        df = self.feeds.get((channel, venue, symbol))
        return None if df is None or df.empty else pd.Timestamp(df.index.min())

    def last_known_ts(self, channel, venue, symbol):
        df = self.feeds.get((channel, venue, symbol))
        return None if df is None or df.empty else pd.Timestamp(df.index.max())

    def read_window(self, channel, venue, symbol, start, end):
        if (channel, venue, symbol) in self.fail:
            raise OSError("MDB_PAGE_NOTFOUND")
        self.reads.append((channel, venue, symbol, start, end))
        df = self.feeds[(channel, venue, symbol)]
        return df[(df.index >= start) & (df.index <= end)]


class FakeWriter:
    def __init__(self):
        self.calls: "list[tuple]" = []
        self.data: "dict[tuple, list[pd.DataFrame]]" = {}

    def write(self, channel, venue, symbol, df, *, first):
        key = (channel, venue, symbol)
        self.calls.append((key, first, len(df)))
        if first:
            self.data[key] = [df]
        else:
            self.data[key].append(df)


def test_every_source_row_lands_exactly_once_across_chunks():
    ts = [f"2026-09-14T{h:02d}:{m:02d}:00Z" for h in range(0, 5) for m in (0, 30, 59)]
    reader = FakeReader({("trades", "kraken", "BTC-USD"): _frame(ts)})
    writer = FakeWriter()
    summary = ss.snapshot(reader, writer, ["trades"], chunk_hours=1.0, report=lambda s: None)
    copied = pd.concat(writer.data[("trades", "kraken", "BTC-USD")])
    assert len(copied) == len(ts)
    assert copied.index.is_monotonic_increasing and copied.index.is_unique
    assert summary.rows == len(ts) and summary.copied == 1 and summary.failed == 0
    firsts = [c for c in writer.calls if c[1]]
    assert len(firsts) == 1, "the first chunk replaces; every later chunk appends"


def test_chunk_bounds_touch_without_overlap_and_cover_the_last_row():
    first = pd.Timestamp("2026-09-14T00:00:00Z")
    last = pd.Timestamp("2026-09-14T02:30:00Z")
    bounds = list(ss.chunk_bounds(first, last, 1.0))
    assert bounds[0][0] == first and bounds[-1][1] == last
    for (_, e1), (s2, _) in zip(bounds, bounds[1:]):
        assert s2 == e1 + pd.Timedelta(nanoseconds=1)


def test_an_empty_feed_is_reported_empty_and_never_written():
    reader = FakeReader({("trades", "kraken", "ETH-USD"): _frame([])})
    writer = FakeWriter()
    summary = ss.snapshot(reader, writer, ["trades"], report=lambda s: None)
    assert summary.empty == 1 and summary.copied == 0 and writer.calls == []


def test_one_failing_feed_does_not_stop_the_others_and_is_counted_as_failed():
    good = ("trades", "kraken", "SOL-USD")
    bad = ("trades", "kraken", "BTC-USD")
    reader = FakeReader(
        {good: _frame(["2026-09-14T00:00:00Z"]), bad: _frame(["2026-09-14T00:00:00Z"])},
        fail={bad},
    )
    writer = FakeWriter()
    lines: "list[str]" = []
    summary = ss.snapshot(reader, writer, ["trades"], report=lines.append)
    assert summary.failed == 1 and summary.copied == 1
    assert good in writer.data and bad not in writer.data
    assert any("FAILED" in ln and "BTC-USD" in ln for ln in lines)
    assert lines[-1].startswith("snapshot done:") and "FAILED=1" in lines[-1]


def test_a_channel_with_no_feeds_is_said_so_not_skipped_silently():
    lines: "list[str]" = []
    ss.snapshot(FakeReader({}), FakeWriter(), ["kalshi_book"], report=lines.append)
    assert lines[0] == "kalshi_book: no feeds in the source store"


def test_main_refuses_to_create_a_store_where_none_exists(tmp_path, capsys):
    rc = ss.main(["--src", f"lmdb://{tmp_path / 'nope'}", "--dest", f"lmdb://{tmp_path / 'out'}"])
    assert rc == 7
    assert "NO STORE" in capsys.readouterr().out
    assert not (tmp_path / "nope").exists() and not (tmp_path / "out").exists()


def test_a_feed_whose_size_is_known_and_small_is_copied_in_one_read():
    """Chunking bounds memory; a feed that fits needs none of it.

    On 2026-09-16 the live run issued one ArcticDB query per hour of tape —
    ~2,900 of them for three Kraken trade feeds that fit in memory whole.
    """
    ts = [f"2026-09-14T{h:02d}:00:00Z" for h in range(0, 10)]
    key = ("trades", "kraken", "BTC-USD")
    reader = FakeReader({key: _frame(ts)}, counts={key: 10})
    writer = FakeWriter()
    summary = ss.snapshot(reader, writer, ["trades"], chunk_hours=1.0, report=lambda s: None)
    assert len(reader.reads) == 1, "one query, not one per hour"
    assert summary.rows == len(ts) and summary.results[0].chunks == 1
    start, end = reader.reads[0][3], reader.reads[0][4]
    assert start == pd.Timestamp(ts[0]) and end == pd.Timestamp(ts[-1])


def test_a_feed_bigger_than_the_single_read_bound_is_still_chunked():
    ts = [f"2026-09-14T{h:02d}:00:00Z" for h in range(0, 5)]
    key = ("trades", "kraken", "BTC-USD")
    reader = FakeReader({key: _frame(ts)}, counts={key: 10_000_000})
    writer = FakeWriter()
    ss.snapshot(reader, writer, ["trades"], chunk_hours=1.0, single_read_rows=1_000,
                report=lambda s: None)
    assert len(reader.reads) == 5


def test_an_unknown_size_is_chunked_rather_than_assumed_small():
    """"Could not read the size" and "the feed is small" are different answers."""
    ts = [f"2026-09-14T{h:02d}:00:00Z" for h in range(0, 4)]
    reader = FakeReader({("trades", "kraken", "BTC-USD"): _frame(ts)})  # counts=None
    ss.snapshot(reader, FakeWriter(), ["trades"], chunk_hours=1.0, report=lambda s: None)
    assert len(reader.reads) == 4


def test_chunk_bounds_uses_explicit_units_and_emits_no_deprecation_warning():
    """The generic-unit warning fired once per chunk and buried the report."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        bounds = list(ss.chunk_bounds(pd.Timestamp("2026-09-14T00:00:00Z"),
                                      pd.Timestamp("2026-09-14T03:00:00Z"), 1.0))
    assert len(bounds) == 4
