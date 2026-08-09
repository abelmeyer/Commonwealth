"""FixtureEquityDataSource — the D-007 placeholder: deterministic, PIT-correct."""
from __future__ import annotations

import pandas as pd

from cornucopia.loaders import Listing
from districts.d2 import schemas as S
from districts.d2.calendar import NYSECalendar
from districts.d2.datasource import PUBLICATION_LAG, FixtureEquityDataSource

UTC = "UTC"


def _source():
    listings = [
        Listing("ALPACA", "AAPL", pd.Timestamp("2020-01-01", tz=UTC)),
        Listing("ALPACA", "LEH", pd.Timestamp("2007-01-01", tz=UTC),
                delisted_ts=pd.Timestamp("2008-09-17", tz=UTC)),
    ]
    return FixtureEquityDataSource(listings)


def test_bars_are_schema_valid():
    src = _source()
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-31", tz=UTC))
    S.validate(S.CHANNEL_D2_BARS, df)  # raises on breach
    assert not df.empty
    assert set(df[S.SYMBOL]) == {"AAPL"}


def test_no_bars_before_listing_or_after_delisting():
    src = _source()
    df = src.daily_bars(
        ["LEH"], pd.Timestamp("2000-01-01", tz=UTC), pd.Timestamp("2020-01-01", tz=UTC)
    )
    assert not df.empty
    assert df[S.EVENT_TS].min() >= pd.Timestamp("2007-01-01", tz=UTC)
    assert df[S.EVENT_TS].max() < pd.Timestamp("2008-09-17", tz=UTC)


def test_unrequested_symbol_is_excluded():
    src = _source()
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-10", tz=UTC))
    assert "LEH" not in set(df[S.SYMBOL])


def test_known_ts_lags_event_ts_by_publication_lag():
    src = _source()
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-05", tz=UTC))
    diffs = (df[S.KNOWN_TS] - df[S.EVENT_TS]).unique()
    assert list(diffs) == [PUBLICATION_LAG]


def test_bars_only_on_trading_sessions():
    src = _source()
    cal = NYSECalendar()
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-31", tz=UTC))
    for ts in df[S.EVENT_TS]:
        assert cal.is_session(ts)


def test_deterministic_across_calls():
    src1, src2 = _source(), _source()
    df1 = src1.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-31", tz=UTC))
    df2 = src2.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-31", tz=UTC))
    pd.testing.assert_frame_equal(df1, df2)


def test_no_symbols_requested_returns_empty_schema_shaped_frame():
    src = _source()
    df = src.daily_bars([], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-01-31", tz=UTC))
    assert df.empty
    assert list(df.columns) == list(S.D2_BARS_SCHEMA.columns)


def test_naive_timestamp_rejected():
    import pytest

    src = _source()
    with pytest.raises(ValueError):
        src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-31", tz=UTC))
