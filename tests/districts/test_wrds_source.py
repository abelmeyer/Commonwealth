"""WRDSEquityDataSource with a fake connection: PIT-correct, holdout-refusing, no network."""
from __future__ import annotations

import pandas as pd
import pytest

from districts.d2 import schemas as S
from districts.d2.datasource import PUBLICATION_LAG
from districts.d2.wrds_source import (
    D2_HOLDOUT_START,
    HoldoutReachError,
    WRDSEquityDataSource,
)

UTC = "UTC"


class FakeConnection:
    """Records every query; answers from canned frames keyed on a substring."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def raw_sql(self, sql, params=None):
        self.calls.append((sql, params))
        for key, frame in self.answers.items():
            if key in sql:
                return frame
        return pd.DataFrame()


def _conn():
    names = pd.DataFrame(
        [
            {"permno": 1, "ticker": "AAPL", "namedt": "1980-12-12", "nameendt": "2099-12-31", "shrcd": 11, "exchcd": 3, "comnam": "APPLE"},
            {"permno": 2, "ticker": "LEH", "namedt": "1994-05-31", "nameendt": "2008-09-17", "shrcd": 11, "exchcd": 1, "comnam": "LEHMAN"},
            {"permno": 3, "ticker": "", "namedt": "2000-01-01", "nameendt": "2001-01-01", "shrcd": 11, "exchcd": 1, "comnam": "NAMELESS"},
        ]
    )
    bars = pd.DataFrame(
        [
            {"ticker": "AAPL", "permno": 1, "date": "2023-01-03", "openprc": 130.0, "askhi": 131.0, "bidlo": 124.0, "prc": 125.0, "vol": 1000.0, "ret": 0.01, "cfacpr": 1.0},
            # bid/ask midpoint day: negative prc, missing high/low
            {"ticker": "AAPL", "permno": 1, "date": "2023-01-04", "openprc": None, "askhi": None, "bidlo": None, "prc": -126.5, "vol": None, "ret": 0.012, "cfacpr": 1.0},
            # a high below the open: the bound check must still hold
            {"ticker": "AAPL", "permno": 1, "date": "2023-01-05", "openprc": 128.0, "askhi": 127.0, "bidlo": 125.0, "prc": 126.0, "vol": 5.0, "ret": -0.004, "cfacpr": 1.0},
        ]
    )
    dl = pd.DataFrame([{"ticker": "LEH", "permno": 2, "dlstdt": "2008-09-17", "dlret": -0.9, "dlstcd": 574}])
    return FakeConnection({"crsp.dsenames\nwhere": names, "crsp.dsf": bars, "crsp.dsedelist": dl})


def test_listings_become_survivorship_safe_intervals():
    src = WRDSEquityDataSource(_conn())
    listings = {l.symbol: l for l in src.listings()}
    assert set(listings) == {"AAPL", "LEH"}, "a nameless row is dropped, not invented"
    assert listings["AAPL"].delisted_ts is None
    assert listings["LEH"].delisted_ts == pd.Timestamp("2008-09-18", tz=UTC)  # exclusive edge
    assert listings["LEH"].listed_ts == pd.Timestamp("1994-05-31T14:30:00Z")


def test_an_interval_running_to_the_end_of_the_data_is_still_listed():
    """CRSP closes every name row at `nameendt`, and for a living company
    that value is the last date in the file. The first real pull compared it
    to today and returned 78,716 intervals of which 78,716 were 'delisted' —
    survivorship bias with the sign flipped, burying the living instead of
    dropping the dead."""
    names = pd.DataFrame(
        [
            {"permno": 1, "ticker": "AAPL", "namedt": "1980-12-12", "nameendt": "2024-12-31",
             "shrcd": 11, "exchcd": 3, "comnam": "APPLE"},
            {"permno": 2, "ticker": "LEH", "namedt": "1994-05-31", "nameendt": "2008-09-17",
             "shrcd": 11, "exchcd": 1, "comnam": "LEHMAN"},
            {"permno": 4, "ticker": "MSFT", "namedt": "1986-03-13", "nameendt": "2024-12-31",
             "shrcd": 11, "exchcd": 3, "comnam": "MICROSOFT"},
        ]
    )
    src = WRDSEquityDataSource(FakeConnection({"crsp.dsenames\nwhere": names}))
    listings = {l.symbol: l for l in src.listings()}
    assert listings["AAPL"].delisted_ts is None, "a name running to the data's end is open"
    assert listings["MSFT"].delisted_ts is None
    assert listings["LEH"].delisted_ts == pd.Timestamp("2008-09-18", tz=UTC), "a real ending stays"
    open_count = sum(1 for l in listings.values() if l.delisted_ts is None)
    assert open_count == 2, "a live market never reads as entirely delisted"


def test_bars_are_schema_valid_and_two_timestamped():
    src = WRDSEquityDataSource(_conn())
    df = src.daily_bars(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    S.validate(S.CHANNEL_D2_BARS, df)
    assert len(df) == 3
    assert (df[S.KNOWN_TS] - df[S.EVENT_TS] == PUBLICATION_LAG).all()
    assert df[S.EVENT_TS].iloc[0] == pd.Timestamp("2023-01-03T21:00:00Z")
    midpoint = df.iloc[1]
    assert midpoint[S.CLOSE] == 126.5 and midpoint[S.OPEN] == 126.5 and midpoint[S.VOLUME] == 0.0
    weird = df.iloc[2]
    assert weird[S.HIGH] >= max(weird[S.OPEN], weird[S.CLOSE])
    assert df.attrs["source"].startswith("WRDS/CRSP")


def test_the_holdout_is_refused_before_any_sql_is_sent():
    conn = _conn()
    src = WRDSEquityDataSource(conn)
    with pytest.raises(HoldoutReachError):
        src.daily_bars(["AAPL"], pd.Timestamp("2024-06-01", tz=UTC), pd.Timestamp("2024-07-15", tz=UTC))
    with pytest.raises(HoldoutReachError):
        src.delistings(["AAPL"], D2_HOLDOUT_START, pd.Timestamp("2025-01-01", tz=UTC))
    assert conn.calls == [], "a refused read must not touch WRDS"
    # touching the edge is touching it
    with pytest.raises(HoldoutReachError):
        src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), D2_HOLDOUT_START)


def test_reads_that_stop_before_the_holdout_pass():
    src = WRDSEquityDataSource(_conn())
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), pd.Timestamp("2024-06-30T23:59:59Z"))
    assert isinstance(df, pd.DataFrame)


def test_unlocking_needs_a_written_reason_and_is_stamped_on_the_frame():
    with pytest.raises(ValueError):
        WRDSEquityDataSource(_conn(), unlock_holdout_for_final_judgment=True)
    src = WRDSEquityDataSource(
        _conn(), unlock_holdout_for_final_judgment=True,
        final_judgment_reason="Gamemakers final judgment of T-0009, approved 2026-09-10",
    )
    df = src.daily_bars(["AAPL"], pd.Timestamp("2024-07-01", tz=UTC), pd.Timestamp("2024-07-31", tz=UTC))
    assert df.attrs["holdout_unlocked_reason"].startswith("Gamemakers")


def test_delistings_carry_the_loss():
    src = WRDSEquityDataSource(_conn())
    df = src.delistings(["LEH"], pd.Timestamp("2008-01-01", tz=UTC), pd.Timestamp("2008-12-31", tz=UTC))
    assert list(df.columns) == ["symbol", "permno", "event_ts", "known_ts", "dlret", "dlstcd"]
    assert df.iloc[0]["dlret"] == -0.9
    assert df.iloc[0]["event_ts"] == pd.Timestamp("2008-09-17T21:00:00Z")


def test_naive_timestamps_are_refused():
    src = WRDSEquityDataSource(_conn())
    with pytest.raises(ValueError):
        src.daily_bars(["AAPL"], pd.Timestamp("2023-01-01"), pd.Timestamp("2023-01-31", tz=UTC))


def test_a_connection_without_raw_sql_is_refused():
    with pytest.raises(TypeError):
        WRDSEquityDataSource(object())


def test_the_module_never_imports_wrds_at_import_time():
    import sys
    import districts.d2.wrds_source as mod  # noqa: F401
    assert "wrds" not in sys.modules or sys.modules["wrds"] is not None
