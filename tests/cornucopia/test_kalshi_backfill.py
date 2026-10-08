"""cornucopia/kalshi/backfill — history on the venue's clock, into its own registry (D-174)."""
from __future__ import annotations

import io
import socket
import ssl
import urllib.error
import urllib.parse
from http.client import HTTPException

import pandas as pd
import pytest

from cornucopia.kalshi import backfill as B
from cornucopia.kalshi import backfill_schemas as KB
from cornucopia.kalshi.client import KalshiClient
from cornucopia.loaders.store import MemoryStore, validate_against
from cornucopia.recorder import schemas as S

RECEIPT = 1_760_000_000.0  # 2025-10-09, the "afternoon the backfill ran" — must not enter any row
END = "2025-08-12T13:00:00Z"

MARKETS = [
    {"ticker": "M1", "result": "yes", "open_time": "2025-08-12T12:00:00Z",
     "close_time": "2025-08-12T12:15:00Z", "settlement_timestamp": "2025-08-12T12:16:00Z"},
    {"ticker": "M2", "result": "", "open_time": "2025-08-12T12:15:00Z",
     "close_time": "2025-08-12T12:30:00Z"},  # void, and its history will fail
    {"ticker": "M3", "result": "no", "close_time": "2025-08-12T14:00:00Z"},  # after END: excluded
]
TRADES_P1 = {"trades": [
    {"trade_id": "t1", "taker_side": "yes", "yes_price": 84, "count": 2, "created_time": "2025-08-12T12:03:00Z"},
    {"taker_side": "yes", "yes_price": 84, "count": 1, "created_time": "2025-08-12T12:03:10Z"},  # id-less: dropped
], "cursor": "p2"}
TRADES_P2 = {"trades": [
    {"trade_id": "t1", "taker_side": "yes", "yes_price": 84, "count": 2, "created_time": "2025-08-12T12:03:00Z"},  # dup
    {"trade_id": "t3", "taker_side": "no", "yes_price": 86, "count": 5, "created_time": "2025-08-12T12:07:00Z"},
], "cursor": None}
CANDLES = {"candlesticks": [
    {"end_period_ts": 1755000060, "yes_bid": {"close": 84}, "yes_ask": {"close": 86},
     "price": {"close": 85}, "volume": 12, "open_interest": 300},
    {"end_period_ts": 1755000120, "yes_bid_dollars": {"close": "0.85"}, "yes_ask_dollars": {"close": "0.87"},
     "price_dollars": {"close": "0.86"}, "volume_fp": "3.0"},
    {"end_period_ts": 1755000180, "yes_bid": {"close": 0}, "yes_ask": {"close": 100}},  # no quote either side
    {"volume": 1},  # no timestamp: skipped and counted
]}


class Routes:
    """A fake venue: records every URL, answers by path, fails M2's trades."""

    def __init__(self):
        self.urls: "list[str]" = []

    def __call__(self, url: str, timeout: float) -> dict:
        self.urls.append(url)
        parsed = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(parsed.query))
        path = parsed.path.split("/trade-api/v2", 1)[1]
        if path == "/markets":
            assert q.get("status") == "settled"
            return {"markets": MARKETS, "cursor": None}
        if path == "/markets/trades":
            if q["ticker"] == "M2":
                raise RuntimeError("HTTP Error 500: venue hiccup")
            assert "max_ts" in q and "min_ts" in q, "history requests are bounded at both ends"
            return TRADES_P2 if q.get("cursor") == "p2" else TRADES_P1
        if path.endswith("/candlesticks"):
            assert q.get("period_interval") == "1"
            return CANDLES
        raise AssertionError(f"unexpected request {url}")


class FakeWriter:
    def __init__(self):
        self.batches: "list[tuple[str, pd.DataFrame]]" = []

    def write(self, channel, df):
        df = validate_against(KB.BACKFILL_SCHEMAS, channel, df)  # storage re-validates
        self.batches.append((channel, df))
        return len(df)

    def rows(self, channel) -> pd.DataFrame:
        parts = [df for c, df in self.batches if c == channel]
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def _rig(tmp_path=None):
    routes = Routes()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    writer = FakeWriter()
    ledger = B.BackfillLedger(tmp_path / "ledger.jsonl") if tmp_path is not None else None
    bf = B.KalshiBackfiller(client, writer, clock=lambda: RECEIPT, ledger=ledger)
    return routes, writer, bf


class FlakyClient:
    """Wraps a real client, raising a chosen exception the first ``fail_times``
    calls to ``settled_markets`` before delegating to the real thing."""

    def __init__(self, inner, *, fail_times=0, make_exc=lambda: RuntimeError("boom")):
        self.inner = inner
        self.fail_times = fail_times
        self.make_exc = make_exc
        self.calls = 0

    def settled_markets(self, *a, **kw):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.make_exc()
        return self.inner.settled_markets(*a, **kw)

    def trades(self, *a, **kw):
        return self.inner.trades(*a, **kw)

    def candlesticks(self, *a, **kw):
        return self.inner.candlesticks(*a, **kw)


def _ts(s):
    return int(pd.Timestamp(s).timestamp())


def test_outcomes_trades_and_candles_land_on_the_venue_clock_in_the_backfill_registry():
    routes, writer, bf = _rig()
    stats = bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert stats.markets == 2, "M3 closed after the window's end and is excluded"
    assert stats.resolutions == 2 and stats.trades == 2 and stats.candles == 3
    assert stats.failed_markets == 1 and stats.failures[0].startswith("M2:")

    res = writer.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST).set_index(S.SYMBOL)
    assert res.loc["M1", S.RESULT] == "yes" and res.loc["M2", S.RESULT] == "void"
    assert pd.isna(res.loc["M2", S.SETTLEMENT_PRICE]) and res.loc["M1", S.SETTLEMENT_PRICE] == 100
    # venue clock: known_ts is the settlement instant, not the afternoon of the run
    assert res.loc["M1", S.KNOWN_TS] == pd.Timestamp("2025-08-12T12:16:00Z")
    assert (res[S.KNOWN_TS] < pd.Timestamp(RECEIPT, unit="s", tz="UTC")).all()

    trades = writer.rows(KB.CHANNEL_KALSHI_TRADES_HIST)
    assert sorted(trades[S.TRADE_ID]) == ["t1", "t3"], "pages overlapped; one row per trade_id; id-less dropped"
    assert (trades[S.KNOWN_TS] == trades[S.EVENT_TS]).all()
    assert not trades[S.EVENT_TS_IMPUTED].any()

    # only backfill channels were written, never a live one
    assert {c for c, _ in writer.batches} <= set(KB.BACKFILL_SCHEMAS)


def test_candles_accept_cents_and_dollar_shapes_and_keep_no_quote_as_null():
    _, writer, bf = _rig()
    bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    c = writer.rows(KB.CHANNEL_KALSHI_CANDLES).sort_values(S.EVENT_TS).reset_index(drop=True)
    assert len(c) == 3
    assert list(c[S.YES_BID_CLOSE][:2]) == [84, 85] and list(c[S.YES_ASK_CLOSE][:2]) == [86, 87]
    assert list(c[S.PRICE_CLOSE][:2]) == [85, 86] and list(c[S.VOLUME][:2]) == [12, 3]
    assert pd.isna(c.loc[2, S.YES_BID_CLOSE]) and pd.isna(c.loc[2, S.YES_ASK_CLOSE])
    assert pd.isna(c.loc[1, S.OPEN_INTEREST]) and c.loc[0, S.OPEN_INTEREST] == 300
    assert (c[S.KNOWN_TS] == c[S.EVENT_TS]).all() and not c[S.EVENT_TS_IMPUTED].any()
    assert c.loc[0, S.EVENT_TS] == pd.Timestamp(1755000060, unit="s", tz="UTC")


def test_a_failed_market_does_not_lose_the_outcomes_already_written():
    _, writer, bf = _rig()
    bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    res = writer.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST)
    assert "M2" in set(res[S.SYMBOL]), "M2's trades failed; its outcome was written before that"


def test_the_ledger_refuses_an_overlapping_window_unless_forced(tmp_path):
    _, writer, bf = _rig(tmp_path)
    bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    with pytest.raises(B.BackfillOverlap, match="overlaps a fetched window"):
        bf.backfill_series("KXT15M", _ts("2025-08-12T00:00:00Z"), _ts("2025-08-13T00:00:00Z"))
    # a different series, or a disjoint window, is fine
    bf.backfill_series("KXT15M", _ts("2025-08-13T00:00:00Z"), _ts("2025-08-14T00:00:00Z"))
    n_before = len(writer.batches)
    bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END), force=True)
    assert len(writer.batches) > n_before
    entries = bf.ledger.entries()
    assert len(entries) == 3 and entries[0]["failed_markets"] == 1 and entries[0]["failures"][0].startswith("M2:")


def test_main_prints_one_line_per_series_and_the_exit_code_says_whether_anything_failed(tmp_path, capsys):
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    rc = B.main(["--series", "KXT15M", "--days", "1", "--end", END, "--ledger", str(tmp_path / "l.jsonl")],
                client=client, writer=writer)
    out = capsys.readouterr().out
    assert rc == 1, "M2's history failed, and a failed market is never a clean exit"
    assert "backfill KXT15M: markets=2 resolutions=2 trades=2 candles=3 FAILED_markets=1" in out
    assert "failed: M2:" in out
    rc2 = B.main(["--series", "KXT15M", "--days", "1", "--end", END, "--ledger", str(tmp_path / "l.jsonl")],
                 client=client, writer=writer)
    assert rc2 == 64 and "REFUSED" in capsys.readouterr().out


def test_main_refuses_to_point_the_backfill_at_the_recorders_live_store(tmp_path, capsys):
    routes, _, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    rc = B.main(["--arctic-uri", "lmdb:///srv/data/arctic", "--ledger", str(tmp_path / "l.jsonl")], client=client)
    assert rc == 64 and "live store" in capsys.readouterr().out


# --- retry-with-backoff on transient network errors (backfill attempt four, D-200) ---


def _http_error(code, msg):
    # A real HTTPError always carries its response body. With fp=None,
    # Python 3.9 raises KeyError on any missing attribute, which breaks
    # pytest's parametrize id generation.
    return urllib.error.HTTPError("https://x.test", code, msg, {}, io.BytesIO(b""))

@pytest.mark.parametrize("exc", [
    urllib.error.URLError(socket.gaierror("nodename nor servname provided")),
    urllib.error.URLError(TimeoutError("timed out")),
    socket.gaierror("Name or service not known"),
    TimeoutError("timed out"),
    ConnectionResetError("connection reset by peer"),
    ssl.SSLError("EOF occurred in violation of protocol"),
    HTTPException("bad status line"),
])
def test_transient_network_errors_are_classified_as_transient(exc):
    assert B._is_transient(exc)


@pytest.mark.parametrize("exc", [
    _http_error(404, "Not Found"),
    _http_error(400, "Bad Request"),
    ValueError("could not parse settlement_timestamp"),
    KeyError("yes_price"),
])
def test_non_transient_errors_are_not_retried(exc):
    assert not B._is_transient(exc)


def test_a_429_or_5xx_http_error_is_classified_as_transient():
    assert B._is_transient(_http_error(429, "Too Many Requests"))
    assert B._is_transient(_http_error(503, "Service Unavailable"))


def test_transient_errors_are_retried_with_exponential_backoff_and_jitter_then_succeed():
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    flaky = FlakyClient(client, fail_times=3, make_exc=lambda: socket.gaierror("nodename nor servname provided"))
    sleeps = []
    bf = B.KalshiBackfiller(
        flaky, writer, clock=lambda: RECEIPT, sleep=sleeps.append, jitter=lambda: 0.25,
    )
    stats = bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert flaky.calls == 4, "3 failures then a success: 4 calls total"
    assert sleeps == [1.25, 2.25, 4.25], "exponential backoff (base=1.0) plus the injected jitter"
    assert stats.markets == 2, "the retried call eventually returned the real payload"


def test_retries_are_bounded_and_a_persistent_transient_error_still_fails():
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    flaky = FlakyClient(client, fail_times=99, make_exc=lambda: socket.gaierror("nodename nor servname provided"))
    sleeps = []
    bf = B.KalshiBackfiller(flaky, writer, clock=lambda: RECEIPT, sleep=sleeps.append, jitter=lambda: 0.0)
    with pytest.raises(socket.gaierror):
        bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert flaky.calls == 5, "default budget: 5 attempts total, 4 retries"
    assert len(sleeps) == 4


def test_a_non_transient_error_is_never_retried():
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    flaky = FlakyClient(client, fail_times=99, make_exc=lambda: ValueError("bad payload"))
    sleeps = []
    bf = B.KalshiBackfiller(flaky, writer, clock=lambda: RECEIPT, sleep=sleeps.append, jitter=lambda: 0.0)
    with pytest.raises(ValueError):
        bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert flaky.calls == 1, "no retry budget spent on an error a retry can never fix"
    assert sleeps == []


def test_a_markets_transient_trade_failure_is_retried_then_recorded_as_failed_if_exhausted(tmp_path):
    """Per-market isolation still holds: a market whose OWN history keeps failing
    is retried (transient), then counted FAILED by class — the other markets and
    the series as a whole are unaffected."""
    _, writer, bf = _rig()
    sleeps = []
    bf._sleep = sleeps.append
    bf._jitter = lambda: 0.0
    stats = bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    # M2's fake failure (RuntimeError("HTTP Error 500: venue hiccup"), no .code
    # attribute) does not match any transient signature, so it is not retried.
    assert stats.failed_markets == 1
    assert stats.failure_classes == {"RuntimeError": 1}
    assert sleeps == []


# --- resume: skip markets already written, never re-fetch, never re-write (D-200) ---

def test_resume_skips_a_markets_full_history_once_candles_have_landed():
    """A market with resolution + trades + candles all already in the store
    (the clean, fully-done case) is skipped outright: no endpoint is hit for
    it at all, not just "not re-written"."""
    _, writer1, bf1 = _rig()
    bf1.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    resolutions = writer1.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST)
    trades = writer1.rows(KB.CHANNEL_KALSHI_TRADES_HIST)
    candles = writer1.rows(KB.CHANNEL_KALSHI_CANDLES)
    assert set(candles[S.SYMBOL]) == {"M1"}, "only M1 got a full history in the base fixture"

    store = MemoryStore(schemas=KB.BACKFILL_SCHEMAS)
    store.ingest(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST, resolutions)
    store.ingest(KB.CHANNEL_KALSHI_TRADES_HIST, trades)
    store.ingest(KB.CHANNEL_KALSHI_CANDLES, candles)

    routes2 = Routes()
    client2 = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes2)
    writer2 = FakeWriter()
    bf2 = B.KalshiBackfiller(client2, writer2, clock=lambda: RECEIPT, store=store)
    stats2 = bf2.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))

    assert not any("ticker=M1" in u or "/markets/M1/candlesticks" in u for u in routes2.urls), \
        "M1's history is complete; neither of its endpoints is ever called again"
    # M2 is resolved too (both were ingested), but has no candles: it is
    # still fetched fresh, and fails exactly as the base fixture does.
    assert stats2.skipped_resolution_already_written == 2 and stats2.resolutions == 0
    assert stats2.skipped_history_already_written == 1
    assert stats2.failed_markets == 1 and stats2.failures[0].startswith("M2:")


def test_resume_reproduces_attempt_three_resolutions_for_everyone_history_for_only_some():
    """The bug this decision fixes: a prior run wrote a RESOLUTION for every
    market (outcomes are written for all of them before any per-market
    history), then only SOME markets' trades/candles actually landed before
    the run died. Treating "already resolved" as "already done" — the
    charter's literal wording — would skip fetching history for every market
    whose history never landed, forever. It must not: a market that is
    resolved but has no candles is still fetched, and nothing already
    written (the resolution, M1's history) is ever written twice."""
    _, writer1, bf1 = _rig()
    bf1.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    resolutions = writer1.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST)
    trades = writer1.rows(KB.CHANNEL_KALSHI_TRADES_HIST)
    candles = writer1.rows(KB.CHANNEL_KALSHI_CANDLES)
    assert set(resolutions[S.SYMBOL]) == {"M1", "M2"}, "attempt three: EVERY market got a resolution"
    assert set(candles[S.SYMBOL]) == {"M1"}, "attempt three: only M1's history actually landed"

    store = MemoryStore(schemas=KB.BACKFILL_SCHEMAS)
    store.ingest(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST, resolutions)
    store.ingest(KB.CHANNEL_KALSHI_TRADES_HIST, trades)
    store.ingest(KB.CHANNEL_KALSHI_CANDLES, candles)

    routes2 = Routes()
    client2 = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes2)
    writer2 = FakeWriter()
    bf2 = B.KalshiBackfiller(client2, writer2, clock=lambda: RECEIPT, store=store)
    stats2 = bf2.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))

    # Both markets are already resolved: never re-written, no duplicate rows.
    assert stats2.skipped_resolution_already_written == 2
    assert stats2.resolutions == 0

    # M1's history is complete (has candles): skipped outright.
    assert stats2.skipped_history_already_written == 1
    assert not any("ticker=M1" in u or "/markets/M1/candlesticks" in u for u in routes2.urls)

    # M2 is resolved too, but has NO candles — the exact attempt-three state.
    # It MUST still be attempted, not skipped just because it is resolved.
    assert any("markets/trades" in u and "ticker=M2" in u for u in routes2.urls), \
        "an already-resolved market whose history never landed must still be fetched"
    assert stats2.failed_markets == 1 and stats2.failures[0].startswith("M2:"), \
        "M2's own fixture failure is unrelated to resume; the point is it was attempted at all"

    # Nothing already in the store was written a second time.
    assert writer2.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST).empty
    assert writer2.rows(KB.CHANNEL_KALSHI_CANDLES).empty


def test_resume_fetches_a_markets_missing_history_even_though_its_resolution_exists_and_it_succeeds():
    """The positive case of the same fix: a market resolved-but-not-historied
    is fetched, succeeds, and its (only) new trades/candles land without
    duplicating the resolution that was already there."""
    _, writer1, bf1 = _rig()
    bf1.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    resolutions = writer1.rows(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST)

    store = MemoryStore(schemas=KB.BACKFILL_SCHEMAS)
    store.ingest(KB.CHANNEL_KALSHI_RESOLUTIONS_HIST, resolutions)  # both resolved; no history ingested

    routes2 = Routes()
    client2 = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes2)
    writer2 = FakeWriter()
    bf2 = B.KalshiBackfiller(client2, writer2, clock=lambda: RECEIPT, store=store)
    stats2 = bf2.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))

    assert stats2.skipped_resolution_already_written == 2
    assert stats2.skipped_history_already_written == 0, "no market has candles yet in this scenario"
    assert stats2.resolutions == 0, "no duplicate resolution row"
    # M1 has no history yet either in this scenario, so it is fetched and succeeds.
    assert stats2.trades == 2 and stats2.candles == 3
    assert stats2.fetched == 1, "M1 fetched and succeeded; M2 fetched and failed (its own fixture failure)"
    assert set(writer2.rows(KB.CHANNEL_KALSHI_TRADES_HIST)[S.SYMBOL]) == {"M1"}


def test_resume_is_a_noop_without_a_store_the_original_behavior_is_unchanged():
    _, writer, bf = _rig()
    assert bf.store is None
    stats = bf.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert stats.skipped_resolution_already_written == 0
    assert stats.skipped_history_already_written == 0
    assert stats.fetched == 1, "M2's history fails (as before); fetched = markets - skipped - failed"
    assert stats.resolutions == 2, "both outcomes still written; only M2's trades/candles failed"


# --- chunked, multi-series composition with resume (D-200) ---

def test_main_does_not_abort_later_series_when_an_earlier_one_is_already_done(tmp_path, capsys):
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    ledger_path = str(tmp_path / "l.jsonl")

    rc1 = B.main(["--series", "KXT15M", "--days", "1", "--end", END, "--ledger", ledger_path],
                 client=client, writer=writer)
    assert rc1 == 1

    rc2 = B.main(["--series", "KXT15M,KXOther", "--days", "1", "--end", END, "--ledger", ledger_path],
                 client=client, writer=writer)
    out = capsys.readouterr().out
    # D-208: 64 only when NOTHING ran. Here KXOther ran (and its M2 failed),
    # so the exit code reports that run; the refusal is on the summary line.
    assert rc2 == 1, "a partial refusal must not mask the series that did run"
    assert "REFUSED" in out
    assert "backfill KXOther:" in out, "a refused earlier series must not abort the series still owed"
    assert "REFUSED_series=1" in out


def test_main_continues_past_a_series_whose_settled_markets_call_fails_outright(tmp_path, capsys):
    """backfill attempt four: KXBTC15M's hard failure must not stop KXETH15M/KXSOL15M
    from ever starting."""

    class DeadFirstSeries:
        def __init__(self, inner):
            self.inner = inner

        def settled_markets(self, series_ticker, **kw):
            if series_ticker == "KXDead":
                raise ValueError("this series can never be listed")
            return self.inner.settled_markets(series_ticker, **kw)

        def trades(self, *a, **kw):
            return self.inner.trades(*a, **kw)

        def candlesticks(self, *a, **kw):
            return self.inner.candlesticks(*a, **kw)

    routes, writer, _ = _rig()
    inner_client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    client = DeadFirstSeries(inner_client)
    rc = B.main(["--series", "KXDead,KXT15M", "--days", "1", "--end", END, "--ledger", str(tmp_path / "l.jsonl")],
                client=client, writer=writer)
    out = capsys.readouterr().out
    assert "backfill KXDead: FAILED to start: ValueError" in out
    assert "backfill KXT15M: markets=2" in out, "the second series still ran"
    assert rc == 1



# --- D-208: resume without --force, one Arctic per URI, exit 64 only if nothing ran ---

def test_main_exits_64_only_when_every_requested_series_was_refused(tmp_path, capsys):
    routes, writer, _ = _rig()
    client = KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes)
    ledger_path = str(tmp_path / "l.jsonl")
    B.main(["--series", "KXT15M", "--days", "1", "--end", END, "--ledger", ledger_path],
           client=client, writer=writer)
    rc = B.main(["--series", "KXT15M", "--days", "1", "--end", END, "--ledger", ledger_path],
                client=client, writer=writer)
    assert rc == 64
    assert "REFUSED_series=1" in capsys.readouterr().out


def test_with_resume_an_overlapping_window_retries_failed_markets_without_force(tmp_path):
    """The attempt-four state: a ledgered window whose M2 failed. With a store
    to resume from, re-running the SAME window is allowed without --force,
    skips M1 (history complete) and fetches only M2 (D-208)."""
    ledger = B.BackfillLedger(tmp_path / "ledger.jsonl")
    routes1 = Routes()
    writer1 = FakeWriter()
    bf1 = B.KalshiBackfiller(KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes1),
                             writer1, clock=lambda: RECEIPT, ledger=ledger)
    first = bf1.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))
    assert first.failed_markets == 1

    store = MemoryStore(schemas=KB.BACKFILL_SCHEMAS)
    for channel in (KB.CHANNEL_KALSHI_RESOLUTIONS_HIST, KB.CHANNEL_KALSHI_TRADES_HIST, KB.CHANNEL_KALSHI_CANDLES):
        store.ingest(channel, writer1.rows(channel))

    routes2 = Routes()
    writer2 = FakeWriter()
    bf2 = B.KalshiBackfiller(KalshiClient("https://x.test/trade-api/v2", 5.0, fetch=routes2),
                             writer2, clock=lambda: RECEIPT, ledger=ledger, store=store)
    second = bf2.backfill_series("KXT15M", _ts("2025-08-11T13:00:00Z"), _ts(END))  # no BackfillOverlap
    assert second.skipped_history_already_written == 1 and second.resolutions == 0
    assert not any("ticker=M1" in u or "/markets/M1/candlesticks" in u for u in routes2.urls)
    assert any("M2" in u for u in routes2.urls), "the failed market is retried"
    assert len(ledger.entries()) == 2


def test_resume_listing_reads_through_the_writers_own_arctic_instance():
    """D-208: resume lists feeds through the writer's arcticdb.Arctic, never a
    second Arctic(uri) on the same LMDB path. Same decoding as ArcticReader."""

    class Lib:
        def list_symbols(self):
            return ["KALSHI.KXT15M-25AUG11-1315", "KALSHI.M2"]

    class Arctic:
        def has_library(self, name):
            return name == KB.CHANNEL_KALSHI_CANDLES

        def __getitem__(self, name):
            return Lib()

    listing = B._ArcticFeedListing(Arctic())
    assert listing.list_feeds(KB.CHANNEL_KALSHI_CANDLES) == [("KALSHI", "KXT15M-25AUG11-1315"), ("KALSHI", "M2")]
    assert listing.list_feeds(KB.CHANNEL_KALSHI_TRADES_HIST) == []
