"""The offline QC audit's contract (SPEC §5 nightly QC; D-042).

Protects: gap detection including window edges, D1 expectations from the
versioned universe (a configured feed with no data is MISSING), observed-only
auditing of dynamic D3 feeds, pandera schema enforcement on what actually
landed, and the out-of-process recorder-health staleness check.

All tests inject a fake reader and explicit clocks — no arcticdb, no prefect.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.qc.report import (
    expected_d1_feeds,
    find_gaps,
    qc_report,
    recorder_health,
)
from cornucopia.recorder import schemas as S

WINDOW_START = pd.Timestamp("2026-08-02 00:00:00", tz="UTC")
WINDOW_END = pd.Timestamp("2026-08-03 00:00:00", tz="UTC")

TOLERANCES = {channel: 60.0 for channel in S.SCHEMAS}

UNIVERSE = {
    "venues": {
        "kraken": {"channels": ["l2_book", "trades"], "symbols": ["BTC-USD", "ETH-USD"]}
    }
}


def book_df(timestamps, venue="kraken", symbol="BTC-USD", bad_price=False):
    ts = pd.DatetimeIndex(timestamps)
    if ts.tz is None:
        ts = ts.tz_localize("UTC")
    n = len(ts)
    return pd.DataFrame(
        {
            S.VENUE: [venue] * n,
            S.SYMBOL: [symbol] * n,
            S.EVENT_TS: ts,
            S.KNOWN_TS: ts,
            S.EVENT_TS_IMPUTED: [False] * n,
            S.SIDE: ["bid"] * n,
            S.PRICE: [-1.0 if bad_price else 50_000.0] * n,
            S.SIZE: [1.0] * n,
            S.IS_SNAPSHOT: [False] * n,
        }
    )


def trades_df(timestamps, venue="kraken", symbol="BTC-USD"):
    ts = pd.DatetimeIndex(timestamps)
    if ts.tz is None:
        ts = ts.tz_localize("UTC")
    n = len(ts)
    return pd.DataFrame(
        {
            S.VENUE: [venue] * n,
            S.SYMBOL: [symbol] * n,
            S.EVENT_TS: ts,
            S.KNOWN_TS: ts,
            S.EVENT_TS_IMPUTED: [False] * n,
            S.TRADE_ID: [f"t{i}" for i in range(n)],
            S.SIDE: ["buy"] * n,
            S.PRICE: [50_000.0] * n,
            S.SIZE: [0.5] * n,
        }
    )


def dense(start=WINDOW_START, end=WINDOW_END, freq="30s"):
    return pd.date_range(start, end, freq=freq)


class FakeReader:
    def __init__(self):
        self.store = {}

    def add(self, channel, venue, symbol, df):
        self.store[(channel, venue, symbol)] = df

    def list_feeds(self, channel):
        return [(v, s) for (c, v, s) in self.store if c == channel]

    def read_window(self, channel, venue, symbol, start, end):
        df = self.store.get((channel, venue, symbol))
        if df is None:
            return None
        mask = (df[S.KNOWN_TS] >= start) & (df[S.KNOWN_TS] <= end)
        return df[mask]

    def last_known_ts(self, channel, venue, symbol):
        df = self.store.get((channel, venue, symbol))
        if df is None or df.empty:
            return None
        return df[S.KNOWN_TS].max()


def full_reader(overrides=None):
    """A reader where every expected UNIVERSE feed is dense and clean."""
    reader = FakeReader()
    for symbol in ("BTC-USD", "ETH-USD"):
        reader.add(S.CHANNEL_BOOK, "kraken", symbol, book_df(dense(), symbol=symbol))
        reader.add(S.CHANNEL_TRADES, "kraken", symbol, trades_df(dense(), symbol=symbol))
    for (channel, venue, symbol), df in (overrides or {}).items():
        if df is None:
            del reader.store[(channel, venue, symbol)]
        else:
            reader.add(channel, venue, symbol, df)
    return reader


# -- find_gaps ----------------------------------------------------------------

def test_interior_gap_detected():
    ts = dense().delete(slice(100, 340))  # cut a 2h hole
    gaps = find_gaps(pd.Series(ts), 60.0, WINDOW_START, WINDOW_END)
    assert len(gaps) == 1
    assert gaps[0].seconds == pytest.approx(240 * 30, abs=60)


def test_sub_tolerance_silence_is_not_a_gap():
    gaps = find_gaps(pd.Series(dense(freq="45s")), 60.0, WINDOW_START, WINDOW_END)
    assert gaps == []


def test_leading_and_trailing_gaps_count():
    late_start = WINDOW_START + pd.Timedelta(hours=1)
    early_stop = WINDOW_END - pd.Timedelta(hours=2)
    gaps = find_gaps(pd.Series(dense(late_start, early_stop)), 60.0, WINDOW_START, WINDOW_END)
    assert len(gaps) == 2
    assert gaps[0].start == WINDOW_START
    assert gaps[-1].end == WINDOW_END


def test_empty_feed_is_one_window_sized_gap():
    gaps = find_gaps(pd.Series([], dtype="datetime64[ns, UTC]"), 60.0, WINDOW_START, WINDOW_END)
    assert len(gaps) == 1
    assert gaps[0].seconds == pytest.approx(24 * 3600)


# -- expectations -------------------------------------------------------------

def test_expected_feeds_expand_venue_channels_symbols():
    expected = expected_d1_feeds(UNIVERSE)
    assert ("kraken", S.CHANNEL_BOOK, "BTC-USD") in expected
    assert ("kraken", S.CHANNEL_TRADES, "ETH-USD") in expected
    assert len(expected) == 4


def test_unknown_channel_key_is_a_config_error():
    with pytest.raises(ValueError):
        expected_d1_feeds({"venues": {"kraken": {"channels": ["quotes"], "symbols": ["X"]}}})


# -- qc_report ----------------------------------------------------------------

def test_clean_feeds_pass():
    report = qc_report(full_reader(), expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    assert report.ok
    assert report.missing == []
    assert len(report.feeds) == 4
    assert all(f.rows > 0 for f in report.feeds)


def test_expected_feed_with_no_data_is_missing():
    reader = full_reader({(S.CHANNEL_TRADES, "kraken", "ETH-USD"): None})
    report = qc_report(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    assert not report.ok
    assert report.missing == [("kraken", S.CHANNEL_TRADES, "ETH-USD")]


def test_planted_gap_is_a_finding():
    holed = book_df(dense().delete(slice(100, 340)))
    reader = full_reader({(S.CHANNEL_BOOK, "kraken", "BTC-USD"): holed})
    report = qc_report(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    assert not report.ok
    (bad,) = [f for f in report.feeds if f.gaps]
    assert (bad.venue, bad.channel, bad.symbol) == ("kraken", S.CHANNEL_BOOK, "BTC-USD")


def test_schema_breach_is_a_finding():
    corrupt = book_df(dense(), bad_price=True)
    reader = full_reader({(S.CHANNEL_BOOK, "kraken", "BTC-USD"): corrupt})
    report = qc_report(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    assert not report.ok
    (bad,) = [f for f in report.feeds if not f.schema_ok]
    assert bad.schema_error


def test_unexpected_feeds_are_audited_observed_only():
    reader = full_reader()
    kalshi_ts = dense(freq="30s")
    kalshi = pd.DataFrame(
        {
            S.VENUE: ["kalshi"] * len(kalshi_ts),
            S.SYMBOL: ["KXCPIYOY-26AUG"] * len(kalshi_ts),
            S.EVENT_TS: kalshi_ts,
            S.KNOWN_TS: kalshi_ts,
            S.EVENT_TS_IMPUTED: [True] * len(kalshi_ts),
            S.SIDE: ["yes"] * len(kalshi_ts),
            S.PRICE: [42] * len(kalshi_ts),
            S.SIZE: [10] * len(kalshi_ts),
            S.IS_SNAPSHOT: [True] * len(kalshi_ts),
        }
    )
    reader.add(S.CHANNEL_KALSHI_BOOK, "kalshi", "KXCPIYOY-26AUG", kalshi)
    report = qc_report(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    assert report.ok
    assert len(report.feeds) == 5
    # ...but its absence tomorrow would not be a finding: it is not expected.
    assert ("kalshi", S.CHANNEL_KALSHI_BOOK, "KXCPIYOY-26AUG") not in report.missing


def test_report_markdown_names_the_findings():
    reader = full_reader({(S.CHANNEL_TRADES, "kraken", "ETH-USD"): None})
    report = qc_report(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_START, WINDOW_END)
    md = report.to_markdown()
    assert "MISSING" in md and "ETH-USD" in md and "FAIL" in md


# -- recorder health ----------------------------------------------------------

def test_health_all_fresh():
    stale = recorder_health(full_reader(), expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_END)
    assert stale == []


def test_health_flags_stale_and_never_recorded():
    reader = full_reader(
        {
            (S.CHANNEL_BOOK, "kraken", "BTC-USD"): book_df(dense(end=WINDOW_END - pd.Timedelta(hours=3))),
            (S.CHANNEL_TRADES, "kraken", "ETH-USD"): None,
        }
    )
    stale = recorder_health(reader, expected_d1_feeds(UNIVERSE), TOLERANCES, WINDOW_END)
    by_feed = {(s.venue, s.channel, s.symbol): s for s in stale}
    assert by_feed[("kraken", S.CHANNEL_BOOK, "BTC-USD")].age_seconds == pytest.approx(3 * 3600)
    assert by_feed[("kraken", S.CHANNEL_TRADES, "ETH-USD")].age_seconds is None
    assert len(stale) == 2


# -- streaming audit (D-071): chunking must never change the report -----------
#
# The first real VPS run of run_qc.py was OOM-killed (exit 137) reading a 24h
# depth-10 L2 window on a 1 GB droplet, so the audit now reads the window in
# slices. That turns a correctness question into the important one: does the
# answer depend on the slice size? It must not, or the chunk setting silently
# rewrites the 72h acceptance evidence.

def test_gap_scanner_matches_find_gaps_at_every_chunk_size():
    """Streaming and all-at-once must agree, for any chunking of the input."""
    from cornucopia.qc.report import GapScanner

    ts = dense().delete(slice(100, 340))  # same 2h hole as the interior test
    series = pd.Series(ts)
    start, end = series.iloc[0], series.iloc[len(series) - 1]
    expected = find_gaps(series, 60, start, end)

    for n_chunks in (1, 2, 3, 7, 13, 50):
        scanner = GapScanner(60, start, end)
        size = max(1, len(series) // n_chunks)
        for i in range(0, len(series), size):
            scanner.feed(series.iloc[i:i + size])
        assert scanner.finish() == expected, (
            f"chunking into {n_chunks} changed the gap verdict — the chunk size "
            "is a memory knob and must never be a correctness knob"
        )


def test_gap_scanner_finds_the_boundary_gap_a_naive_per_slice_scan_would_miss():
    """The gap that falls BETWEEN two slices is the one chunking can lose."""
    from cornucopia.qc.report import GapScanner

    first = pd.date_range("2026-03-01T00:00:00Z", periods=5, freq="1s")
    second = pd.date_range("2026-03-01T02:00:00Z", periods=5, freq="1s")
    scanner = GapScanner(60, first[0], second[-1])
    scanner.feed(pd.Series(first))
    scanner.feed(pd.Series(second))
    gaps = scanner.finish()
    assert len(gaps) == 1, "the silence spanning the slice boundary is a real gap"
    assert gaps[0].start == first[-1] and gaps[0].end == second[0]


def test_chunked_qc_report_equals_unchunked():
    """End-to-end: the whole report is identical however the window is sliced.

    Deliberately a SHORT window with fine slices: the property under test is
    that slicing changes nothing, and the number of slice boundaries crossed is
    what exercises it — not the calendar span. A 24h window at 5-minute slices
    proved the same thing and cost 18s of every CI run.
    """
    reader = full_reader()
    ts = dense()
    start, end = ts[0], ts[0] + pd.Timedelta(hours=2)
    expected = expected_d1_feeds(UNIVERSE)
    tolerances = {S.CHANNEL_BOOK: 60, S.CHANNEL_TRADES: 900}

    whole = qc_report(reader, expected, tolerances, start, end,
                      chunk=pd.Timedelta(days=365))
    for minutes in (5, 17, 60):
        sliced = qc_report(reader, expected, tolerances, start, end,
                           chunk=pd.Timedelta(minutes=minutes))
        assert sliced.ok == whole.ok
        assert sorted(f.rows for f in sliced.feeds) == sorted(f.rows for f in whole.feeds), (
            f"chunk={minutes}m changed row counts — boundary rows double-counted"
        )
        assert [len(f.gaps) for f in sliced.feeds] == [len(f.gaps) for f in whole.feeds]


# -- adaptive chunking (D-075): slice big feeds, never slice small ones -------
#
# The 2026-08-06 run never finished. Chunking bounds MEMORY, but applied to the
# ~700 tiny Kalshi market feeds it multiplied a cheap audit into ~100k windowed
# reads. Chunking must therefore be conditional on feed size, and that condition
# has to be pinned or the pathology returns the next time someone tunes a knob.

class CountingReader(FakeReader):
    """FakeReader that records every read_window call and can report row counts."""

    def __init__(self, report_counts=True):
        super().__init__()
        self.reads = 0
        self._report_counts = report_counts

    def read_window(self, channel, venue, symbol, start, end):
        self.reads += 1
        return super().read_window(channel, venue, symbol, start, end)

    def row_count(self, channel, venue, symbol):
        if not self._report_counts:
            return None
        df = self.store.get((channel, venue, symbol))
        return None if df is None else len(df)


def _one_feed_reader(n_rows, report_counts=True):
    reader = CountingReader(report_counts=report_counts)
    ts = pd.date_range(WINDOW_START, periods=n_rows, freq="30s")
    reader.add(S.CHANNEL_TRADES, "kraken", "BTC-USD", trades_df(ts, symbol="BTC-USD"))
    return reader, ts


def test_small_feed_is_read_once_not_sliced():
    """A few-hundred-row feed must cost ONE read regardless of window length."""
    reader, ts = _one_feed_reader(200)
    from cornucopia.qc.report import _audit_feed

    _audit_feed(reader, "kraken", S.CHANNEL_TRADES, "BTC-USD", 900,
                ts[0], ts[0] + pd.Timedelta(hours=24),
                pd.Timedelta(minutes=10), chunk_threshold_rows=250_000)
    assert reader.reads == 1, (
        f"a 200-row feed was sliced into {reader.reads} reads — this is the "
        "pathology that stalled the 2026-08-06 audit across ~700 Kalshi markets"
    )


def test_large_feed_is_still_sliced():
    """Above the threshold, slicing must still happen — memory is the point."""
    reader, ts = _one_feed_reader(400)
    from cornucopia.qc.report import _audit_feed

    _audit_feed(reader, "kraken", S.CHANNEL_TRADES, "BTC-USD", 900,
                ts[0], ts[-1], pd.Timedelta(minutes=10), chunk_threshold_rows=10)
    assert reader.reads > 1, "a feed above the threshold must be read in slices"


def test_unknown_row_count_falls_back_to_slicing():
    """No size information means assume large — the safe direction is memory."""
    reader, ts = _one_feed_reader(400, report_counts=False)
    from cornucopia.qc.report import _audit_feed

    _audit_feed(reader, "kraken", S.CHANNEL_TRADES, "BTC-USD", 900,
                ts[0], ts[-1], pd.Timedelta(minutes=10), chunk_threshold_rows=10)
    assert reader.reads > 1, "unknown size must not silently disable chunking"


def test_adaptive_chunking_does_not_change_the_verdict():
    """Fast path and sliced path must agree — speed is not a correctness knob."""
    from cornucopia.qc.report import _audit_feed

    reader_small, ts = _one_feed_reader(400)
    fast = _audit_feed(reader_small, "kraken", S.CHANNEL_TRADES, "BTC-USD", 900,
                       ts[0], ts[-1], pd.Timedelta(minutes=10),
                       chunk_threshold_rows=250_000)
    reader_big, _ = _one_feed_reader(400)
    sliced = _audit_feed(reader_big, "kraken", S.CHANNEL_TRADES, "BTC-USD", 900,
                         ts[0], ts[-1], pd.Timedelta(minutes=10),
                         chunk_threshold_rows=10)
    assert fast.rows == sliced.rows
    assert [(g.start, g.end) for g in fast.gaps] == [(g.start, g.end) for g in sliced.gaps]


# -- venue case (D-076): the universe says `kraken`, the venue says `KRAKEN` --
#
# The first real QC run reported all six expected D1 feeds MISSING — the report's
# loudest alarm — while simultaneously listing the same data as observed-only
# findings under `KRAKEN`. The data was present the whole time. The dangerous
# half is not the noise: a genuinely dead feed produced an identical report, so
# the "expected feed must exist" check was not checking anything.

class UpperVenueReader(FakeReader):
    """Stores feeds under an UPPERCASE venue, as cryptofeed reports them."""

    def read_window(self, channel, venue, symbol, start, end):
        return super().read_window(channel, venue.upper(), symbol, start, end)

    def last_known_ts(self, channel, venue, symbol):
        return super().last_known_ts(channel, venue.upper(), symbol)


def _upper_reader():
    reader = UpperVenueReader()
    ts = dense()
    for symbol in ("BTC-USD", "ETH-USD"):
        reader.add(S.CHANNEL_BOOK, "KRAKEN", symbol, book_df(ts, symbol=symbol))
        reader.add(S.CHANNEL_TRADES, "KRAKEN", symbol, trades_df(ts, symbol=symbol))
    return reader, ts


def test_expected_feed_is_found_despite_venue_case_mismatch():
    """`kraken` in the universe must match `KRAKEN` on disk — data is present."""
    reader, ts = _upper_reader()
    report = qc_report(reader, expected_d1_feeds(UNIVERSE),
                       {S.CHANNEL_BOOK: 60, S.CHANNEL_TRADES: 900},
                       ts[0], ts[-1])
    assert report.missing == [], (
        f"present data reported MISSING: {report.missing} — this is the failure "
        "that made the loudest alarm in the report permanently meaningless"
    )


def test_case_mismatch_does_not_audit_the_same_feed_twice():
    """Once as expected, never again as observed-only."""
    reader, ts = _upper_reader()
    report = qc_report(reader, expected_d1_feeds(UNIVERSE),
                       {S.CHANNEL_BOOK: 60, S.CHANNEL_TRADES: 900},
                       ts[0], ts[-1])
    seen = [(f.channel, f.symbol.lower()) for f in report.feeds]
    assert len(seen) == len(set(seen)), f"feed audited twice: {seen}"


def test_a_genuinely_absent_expected_feed_is_still_missing():
    """The fix must not make MISSING unreachable — that is the whole check."""
    reader, ts = _upper_reader()
    del reader.store[(S.CHANNEL_BOOK, "KRAKEN", "BTC-USD")]
    report = qc_report(reader, expected_d1_feeds(UNIVERSE),
                       {S.CHANNEL_BOOK: 60, S.CHANNEL_TRADES: 900},
                       ts[0], ts[-1])
    assert any(c == S.CHANNEL_BOOK and s == "BTC-USD" for _, c, s in report.missing), (
        "a truly absent feed must still be reported MISSING"
    )
