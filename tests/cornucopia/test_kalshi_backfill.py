"""cornucopia/kalshi/backfill — history on the venue's clock, into its own registry (D-174)."""
from __future__ import annotations

import urllib.parse

import pandas as pd
import pytest

from cornucopia.kalshi import backfill as B
from cornucopia.kalshi import backfill_schemas as KB
from cornucopia.kalshi.client import KalshiClient
from cornucopia.loaders.store import validate_against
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
