"""DeribitHistorySource over canned payloads — no network (D-195).

Mirrors tests/options_lab/test_deribit.py's ScriptedFetch pattern for the
transport layer, and districts/d2/test_optionmetrics.py's cache/holdout tests
for the source layer.
"""
from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")
pytest.importorskip("pandera")
pytest.importorskip("pyarrow")

from holdout import HoldoutBoundary, HoldoutReachError

from options_lab.data import deribit_history as DH

UTC = "UTC"


class ScriptedFetch:
    """Maps a URL substring to a canned payload, or a queue of pages for
    pagination tests (each call pops the next queued response)."""

    def __init__(self) -> None:
        self.calls: "list[str]" = []
        self._by_substring: "dict[str, object]" = {}

    def on(self, substring: str, response) -> None:
        self._by_substring[substring] = response

    def __call__(self, url: str, timeout: float):
        self.calls.append(url)
        for substring, response in self._by_substring.items():
            if substring in url:
                if isinstance(response, list):
                    # A scripted sequence of envelopes: pop the next page.
                    return response.pop(0)
                return response
        raise AssertionError(f"unscripted URL: {url}")


def _envelope(result):
    return {"jsonrpc": "2.0", "result": result}


def _client(fetch):
    return DH.DeribitHistoryClient("https://www.deribit.com", 5.0, fetch)


def _source(fetch, tmp_path, **kwargs):
    return DH.DeribitHistorySource(_client(fetch), cache_dir=tmp_path / "cache", **kwargs)


TRADE_1 = {
    "trade_id": "1", "instrument_name": "BTC-27JAN23-20000-C", "price": 0.05, "amount": 10,
    "direction": "buy", "timestamp": 1672704000000, "index_price": 16500.0, "iv": 55.2,
}
TRADE_2 = {
    "trade_id": "2", "instrument_name": "BTC-27JAN23-20000-C", "price": 0.06, "amount": 5,
    "direction": "sell", "timestamp": 1672704060000, "index_price": 16510.0, "iv": 54.9,
}


def test_option_trades_single_page(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_last_trades_by_currency_and_time", _envelope({"trades": [TRADE_1, TRADE_2]}))
    source = _source(fetch, tmp_path)

    df = source.option_trades("BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC))

    DH.validate(DH.CHANNEL_OPTION_TRADES, df)
    assert len(df) == 2
    assert set(df["direction"]) == {"buy", "sell"}
    assert (df[DH.KNOWN_TS] - df[DH.EVENT_TS] == DH.TRADE_LATENCY).all()
    assert df.attrs["known_ts_is_imputed"] is True
    assert df.attrs["source"].startswith("Deribit")


def test_option_trades_paginates_to_completion(tmp_path):
    """Two full pages of page_size=1 each, then an empty page stops it."""
    fetch = ScriptedFetch()
    fetch.on(
        "get_last_trades_by_currency_and_time",
        [_envelope({"trades": [TRADE_1]}), _envelope({"trades": [TRADE_2]}), _envelope({"trades": []})],
    )
    source = _source(fetch, tmp_path)

    df = source.option_trades(
        "BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-05", tz=UTC), page_size=1,
    )
    assert len(df) == 2
    assert list(df["trade_id"]) == ["1", "2"]


def test_option_trades_dedupes_repeated_trade_ids(tmp_path):
    fetch = ScriptedFetch()
    fetch.on(
        "get_last_trades_by_currency_and_time",
        [_envelope({"trades": [TRADE_1]}), _envelope({"trades": [TRADE_1, TRADE_2]}), _envelope({"trades": []})],
    )
    source = _source(fetch, tmp_path)

    df = source.option_trades(
        "BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-05", tz=UTC), page_size=1,
    )
    assert sorted(df["trade_id"]) == ["1", "2"]


DVOL_CANDLE = [1672704000000, 50.0, 52.0, 49.0, 51.0]


def test_dvol_history(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_volatility_index_data", _envelope({"data": [DVOL_CANDLE]}))
    source = _source(fetch, tmp_path)

    df = source.dvol_history("BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC))

    DH.validate(DH.CHANNEL_DVOL, df)
    assert len(df) == 1
    assert df.iloc[0]["close"] == 51.0
    assert (df[DH.KNOWN_TS] - df[DH.EVENT_TS] == DH.TRADE_LATENCY).all()


HV_POINT = [1672704000000, 62.5]


def test_historical_volatility(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_historical_volatility", _envelope([HV_POINT]))
    source = _source(fetch, tmp_path)

    df = source.historical_volatility("BTC")

    DH.validate(DH.CHANNEL_HISTORICAL_VOLATILITY, df)
    assert df.iloc[0]["volatility"] == 62.5


def test_repeated_query_is_served_from_cache_without_a_second_fetch(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_volatility_index_data", _envelope({"data": [DVOL_CANDLE]}))
    source = _source(fetch, tmp_path)

    df1 = source.dvol_history("BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC))
    calls_after_first = len(fetch.calls)
    df2 = source.dvol_history("BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC))
    assert len(fetch.calls) == calls_after_first, "a cache hit must not touch the network again"
    pd.testing.assert_frame_equal(df1.reset_index(drop=True), df2.reset_index(drop=True))


def test_cache_cap_is_refused_not_silently_evicted(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_volatility_index_data", _envelope({"data": [DVOL_CANDLE]}))
    source = _source(fetch, tmp_path, cache_cap_bytes=1)

    with pytest.raises(DH.CacheCapExceeded):
        source.dvol_history("BTC", pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC))
    cache_dir = tmp_path / "cache"
    leftover = list(cache_dir.rglob("*")) if cache_dir.exists() else []
    assert not any(f.suffix == ".tmp" for f in leftover)
    assert not any(f.suffix == ".parquet" for f in leftover)


def test_unclamped_source_has_no_holdout_to_check(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_volatility_index_data", _envelope({"data": [DVOL_CANDLE]}))
    source = _source(fetch, tmp_path)
    assert source.holdout is None
    # Even a window far in the "future" is unrefused for bare research — no
    # tribute, no boundary, exactly PITLoader's unclamped-constructor stance.
    df = source.dvol_history("BTC", pd.Timestamp("2030-01-01", tz=UTC), pd.Timestamp("2030-01-02", tz=UTC))
    assert isinstance(df, pd.DataFrame)


def test_a_tributes_forward_holdout_is_refused_before_any_fetch(tmp_path):
    fetch = ScriptedFetch()
    fetch.on("get_volatility_index_data", _envelope({"data": [DVOL_CANDLE]}))
    boundary = HoldoutBoundary(
        district="D1",
        registered_at=pd.Timestamp("2026-01-01", tz=UTC),
        forward_boundary=pd.Timestamp("2026-01-01", tz=UTC),
        rule="RULES §1 (D1 forward holdout, test)",
    )
    source = _source(fetch, tmp_path, holdout=boundary)

    with pytest.raises(HoldoutReachError):
        source.dvol_history("BTC", pd.Timestamp("2026-01-02", tz=UTC), pd.Timestamp("2026-01-03", tz=UTC))
    assert fetch.calls == [], "a refused read must not touch the network"

    # A window entirely before the forward boundary is fine.
    df = source.dvol_history("BTC", pd.Timestamp("2025-01-01", tz=UTC), pd.Timestamp("2025-01-02", tz=UTC))
    assert isinstance(df, pd.DataFrame)


def test_naive_timestamps_are_refused(tmp_path):
    fetch = ScriptedFetch()
    source = _source(fetch, tmp_path)
    with pytest.raises(ValueError):
        source.dvol_history("BTC", pd.Timestamp("2023-01-01"), pd.Timestamp("2023-01-02", tz=UTC))


def test_history_client_has_no_write_capable_method():
    """Structural GET-only check, extended for the two new endpoints: still
    nothing on this class (or its base) can write to Deribit."""
    public_methods = {
        name for name in dir(DH.DeribitHistoryClient)
        if not name.startswith("_") and callable(getattr(DH.DeribitHistoryClient, name))
    }
    assert public_methods == {
        "get_instruments",
        "get_book_summary_by_currency",
        "get_last_trades_by_currency_and_time",
        "get_volatility_index_data",
        "get_historical_volatility",
    }


def test_cache_usage_bytes_of_a_missing_directory_is_zero(tmp_path):
    assert DH.cache_usage_bytes(tmp_path / "does-not-exist") == 0
