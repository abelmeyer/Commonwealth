"""The loader CLI's actual code path (injectable clients, no network), mirroring
cornucopia.kalshi.backfill.main's injectable client/writer pattern.
"""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("pyarrow", reason="pyarrow is districts/d1's parquet engine — requirements-d1.txt")

from districts.d1 import loader as L
from districts.d1 import schemas as S
from districts.d1.cache import CacheCapExceeded, ResearchCache

UTC = "UTC"


class FakeKrakenClient:
    def __init__(self, bars=None, trades=None):
        self._bars = bars or {}
        self._trades = trades or {}

    def ohlc(self, pair, interval_minutes=1, since=None):
        return self._bars.get(since, ([], None))

    def trades(self, pair, since=None):
        return self._trades.get(since, ([], None))


class FakeBybitClient:
    def __init__(self, pages):
        self.pages = pages

    def funding_history(self, symbol, start_ms, end_ms):
        return self.pages.get(end_ms, [])


def test_pull_kraken_bars_writes_to_cache(tmp_path):
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:05:00", tz=UTC)
    since0 = int(start.timestamp()) - 1
    row = [int(start.timestamp()), "100", "101", "99", "100.5", "100.2", "1.5", 4]
    client = FakeKrakenClient(bars={since0: ([row], since0 + 60)})
    cache = ResearchCache(source="kraken", root=tmp_path)

    total = L.pull_kraken(cache, S.CHANNEL_D1_SPOT_BARS, "kraken", ["BTC-USD"], start, end, client=client)
    assert total == 1
    assert len(cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")) == 1


def test_pull_kraken_bars_resumes_using_the_caches_own_cursor(tmp_path):
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:10:00", tz=UTC)
    cache = ResearchCache(source="kraken", root=tmp_path)
    first_ts = int(start.timestamp()) + 60
    cache.write(
        S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD",
        S.validate(
            S.CHANNEL_D1_SPOT_BARS,
            pd.DataFrame(
                [
                    {
                        S.VENUE: "kraken", S.SYMBOL: "BTC-USD",
                        S.EVENT_TS: pd.Timestamp(first_ts, unit="s", tz=UTC),
                        S.KNOWN_TS: pd.Timestamp(first_ts, unit="s", tz=UTC) + pd.Timedelta(seconds=5),
                        S.OPEN: 100.0, S.HIGH: 101.0, S.LOW: 99.0, S.CLOSE: 100.5,
                        S.VOLUME: 1.0, S.TRADE_COUNT: 1,
                    }
                ]
            ),
        ),
    )
    next_ts = first_ts + 60
    row = [next_ts, "100", "101", "99", "100.5", "100.2", "1.5", 4]
    client = FakeKrakenClient(bars={first_ts: ([row], next_ts)})

    total = L.pull_kraken(cache, S.CHANNEL_D1_SPOT_BARS, "kraken", ["BTC-USD"], start, end, client=client)
    assert total == 1
    assert len(cache.read(S.CHANNEL_D1_SPOT_BARS, "kraken", "BTC-USD")) == 2  # old + new, not re-walked


def test_pull_bybit_funding_writes_to_cache(tmp_path):
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-02T00:00:00", tz=UTC)
    end_ms = int(end.timestamp() * 1000)
    row = {"symbol": "BTCUSDT", "fundingRate": "0.0001", "fundingRateTimestamp": str(int(start.timestamp() * 1000))}
    client = FakeBybitClient({end_ms: [row]})
    cache = ResearchCache(source="bybit", root=tmp_path)

    total = L.pull_bybit_funding(cache, "bybit", ["BTC-USD"], start, end, client=client)
    assert total == 1


def test_cache_cap_exceeded_propagates_from_pull(tmp_path):
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:05:00", tz=UTC)
    since0 = int(start.timestamp()) - 1
    row = [int(start.timestamp()), "100", "101", "99", "100.5", "100.2", "1.5", 4]
    client = FakeKrakenClient(bars={since0: ([row], since0)})
    cache = ResearchCache(source="kraken", root=tmp_path, cap_bytes=1)

    with pytest.raises(CacheCapExceeded):
        L.pull_kraken(cache, S.CHANNEL_D1_SPOT_BARS, "kraken", ["BTC-USD"], start, end, client=client)


# --- CLI argument handling (main()) -----------------------------------------


def test_main_dry_run_writes_nothing(tmp_path, capsys):
    rc = L.main(
        [
            "--channel", S.CHANNEL_D1_SPOT_BARS,
            "--symbols", "BTC-USD",
            "--start", "2023-01-01",
            "--end", "2023-01-02",
            "--cache-root", str(tmp_path),
            "--dry-run",
        ]
    )
    assert rc == 0
    assert "dry run" in capsys.readouterr().out
    assert not (tmp_path / "kraken").exists()


def test_main_refuses_end_before_start(tmp_path):
    rc = L.main(
        [
            "--channel", S.CHANNEL_D1_SPOT_BARS, "--symbols", "BTC-USD",
            "--start", "2023-01-02", "--end", "2023-01-01", "--cache-root", str(tmp_path),
        ]
    )
    assert rc == 2


def test_main_refuses_a_future_end():
    rc = L.main(
        [
            "--channel", S.CHANNEL_D1_SPOT_BARS, "--symbols", "BTC-USD",
            "--start", "2023-01-01", "--end", "2999-01-01",
        ]
    )
    assert rc == 2


def test_main_refuses_an_unwired_venue_channel_combination(tmp_path):
    rc = L.main(
        [
            "--channel", S.CHANNEL_D1_FUNDING, "--symbols", "BTC-USD", "--venue", "kraken",
            "--start", "2023-01-01", "--end", "2023-01-02", "--cache-root", str(tmp_path),
        ]
    )
    assert rc == 2
