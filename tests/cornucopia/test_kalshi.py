"""D3 Kalshi poller: normalization, dedup, and fault-isolation behavior.

All tests use an injected fake fetch (canned API payloads) and a fake writer —
no network, no ArcticDB.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.kalshi import normalize as N
from cornucopia.kalshi.client import KalshiClient
from cornucopia.kalshi.config import KalshiPollerConfig
from cornucopia.kalshi.poller import KalshiPoller
from cornucopia.recorder import schemas as S

RECEIPT = 1_785_715_200.0  # 2026-08-03T00:00:00Z


# -- normalization ------------------------------------------------------------

def test_book_snapshot_rows_are_imputed_and_schema_valid():
    book = {"yes": [[43, 120], [42, 50]], "no": [[56, 80]]}
    rows = N.normalize_book("KXCPIYOY-26AUG-T3.0", book, RECEIPT)
    assert len(rows) == 3
    df = S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    assert df[S.EVENT_TS_IMPUTED].all(), "poll snapshots have no exchange ts; imputation must be explicit"
    assert (df[S.EVENT_TS] == df[S.KNOWN_TS]).all()


def test_one_sided_or_empty_book_is_legitimate():
    assert len(N.normalize_book("T", {"yes": [[50, 1]]}, RECEIPT)) == 1
    assert N.normalize_book("T", {}, RECEIPT) == []


def test_trade_rows_keep_venue_event_time_and_polling_latency():
    trades = [{"trade_id": "abc", "taker_side": "yes", "yes_price": 43, "count": 7,
               "created_time": "2026-08-02T23:59:00Z"}]
    rows = N.normalize_trades("T", trades, RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_TRADES, pd.DataFrame(rows))
    assert not df[S.EVENT_TS_IMPUTED].any()
    latency = (df[S.KNOWN_TS] - df[S.EVENT_TS]).iloc[0]
    assert latency == pd.Timedelta(seconds=60), "known_ts must carry the honest polling delay"


def test_trade_without_id_is_dropped_not_stored():
    rows = N.normalize_trades("T", [{"taker_side": "no", "yes_price": 10, "count": 1}], RECEIPT)
    assert rows == []


# -- poller wiring ------------------------------------------------------------

PAYLOADS = {
    "/markets?series_ticker=GOODSERIES&status=open": {
        "markets": [{"ticker": "GOOD-M1"}], "cursor": None},
    "/markets/GOOD-M1/orderbook": {
        "orderbook": {"yes": [[43, 120]], "no": [[56, 80]]}},
    "/markets/trades?ticker=GOOD-M1": {
        "trades": [
            {"trade_id": "t1", "taker_side": "yes", "yes_price": 43, "count": 7,
             "created_time": "2026-08-02T23:59:00Z"},
            {"trade_id": "t2", "taker_side": "no", "yes_price": 42, "count": 3,
             "created_time": "2026-08-02T23:59:30Z"},
        ]},
}


def fake_fetch(url: str, timeout: float) -> dict:
    path = url.split("/trade-api/v2", 1)[1]
    # strip pagination/min_ts noise so canned keys stay readable
    path = path.replace("&cursor=", "").split("&min_ts=")[0]
    if "BADSERIES" in path:
        raise RuntimeError("HTTP 404: series not found")
    if path not in PAYLOADS:
        raise AssertionError(f"unexpected request {path}")
    return PAYLOADS[path]


class FakeWriter:
    def __init__(self):
        self.batches = []

    def write(self, channel, df):
        # storage re-validates on write; the fake preserves that contract
        S.validate(channel, df)
        self.batches.append((channel, df))
        return len(df)


class FakeClock:
    def __init__(self, start=RECEIPT):
        self.now = start

    def time(self):
        self.now += 1.0
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def make_poller(tmp_path, series):
    universe = tmp_path / "d3.yaml"
    universe.write_text("series:\n" + "".join(f"  - {s}\n" for s in series))
    config = KalshiPollerConfig(universe_path=universe)
    client = KalshiClient(config.api_base, config.request_timeout, fetch=fake_fetch)
    return KalshiPoller(config, client=client, writer=FakeWriter(), clock=FakeClock())


def test_cycle_polls_writes_and_validates(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])
    stats = poller.run_cycle()
    assert stats.ok and stats.markets_polled == 1
    channels = [c for c, _ in poller.writer.batches]
    assert channels == [S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES]
    assert stats.book_rows == 2 and stats.trade_rows == 2


def test_bad_series_degrades_cycle_instead_of_killing_it(tmp_path):
    poller = make_poller(tmp_path, ["BADSERIES", "GOODSERIES"])
    stats = poller.run_cycle()
    assert stats.markets_polled == 1, "the good series must still be polled"
    assert [name for name, _ in stats.failures] == ["BADSERIES"]
    assert not stats.ok


def test_overlapping_polls_do_not_double_count_trades(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])
    first = poller.run_cycle()
    second = poller.run_cycle()  # same canned trades come back inside the overlap
    assert first.trade_rows == 2
    assert second.trade_rows == 0, "trade ids seen last cycle must be deduplicated"
    assert second.book_rows == 2, "book snapshots are per-cycle and must keep flowing"


def test_failed_cycles_alert_once_then_recovery_alerts(tmp_path):
    poller = make_poller(tmp_path, ["BADSERIES"])
    sent = []
    poller.alerter.send = lambda title, message, severity="info": sent.append((title, severity))
    for _ in range(poller.config.alert_after_failed_cycles + 1):
        poller.run_cycle()
    assert sent == [("Kalshi poller failing", "warn")], "alert exactly once, not every cycle"

    poller.universe = {"series": ["GOODSERIES"]}
    poller.run_cycle()
    assert sent[-1] == ("Kalshi poller recovered", "info")


def test_universe_file_must_be_non_empty(tmp_path):
    empty = tmp_path / "d3.yaml"
    empty.write_text("series: []\n")
    with pytest.raises(ValueError, match="non-empty"):
        KalshiPollerConfig(universe_path=empty).load_universe()
