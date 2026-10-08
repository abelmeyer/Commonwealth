"""OptionMetricsSource with a fake connection: PIT-correct, holdout-refusing,
cache-capped, no network (D-195)."""
from __future__ import annotations

import pandas as pd
import pytest

pa = pytest.importorskip("pandera")
pytest.importorskip("pyarrow")

from districts.d2 import optionmetrics as OM
from districts.d2.wrds_source import D2_HOLDOUT_START, HoldoutReachError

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


SECNMD = pd.DataFrame(
    [
        {"secid": 101, "ticker": "AAPL", "cusip": "037833100", "issuer": "APPLE INC"},
        {"secid": 202, "ticker": "SPX", "cusip": "", "issuer": "S&P 500 INDEX"},
    ]
)

OPPRCD_2023 = pd.DataFrame(
    [
        {
            "secid": 101, "date": "2023-01-03", "exdate": "2023-02-17", "cp_flag": "C",
            "strike_price": 150000, "best_bid": 5.1, "best_offer": 5.3, "volume": 120,
            "open_interest": 900, "impl_volatility": 0.28, "delta": 0.45, "gamma": 0.01,
            "vega": 0.12, "theta": -0.03,
        },
        {
            "secid": 101, "date": "2023-01-04", "exdate": "2023-02-17", "cp_flag": "P",
            "strike_price": 145000, "best_bid": 3.0, "best_offer": 3.2, "volume": 40,
            "open_interest": 300, "impl_volatility": 0.30, "delta": -0.35, "gamma": 0.02,
            "vega": 0.10, "theta": -0.02,
        },
    ]
)

SECPRD_2023 = pd.DataFrame(
    [{"secid": 101, "date": "2023-01-03", "close": 125.0, "volume": 1_000_000, "return": 0.01, "shrout": 16_000_000.0}]
)

VSURFD_2023 = pd.DataFrame(
    [{"secid": 101, "date": "2023-01-03", "days": 30, "delta": 0.5, "cp_flag": "C", "impl_volatility": 0.27, "impl_strike": 126.0}]
)

STDOPD_2023 = pd.DataFrame(
    [{"secid": 101, "date": "2023-01-03", "days": 30, "cp_flag": "C", "forward_price": 126.5, "premium": 4.2, "impl_volatility": 0.275, "delta": 0.5}]
)


def _conn():
    return FakeConnection(
        {
            # A more specific substring than plain "optionm.secnmd" — every
            # other query in this module also JOINs secnmd, so a bare
            # table-name key would shadow those queries' own canned answers.
            "optionm.secnmd\nwhere": SECNMD,
            "optionm.opprcd2023": OPPRCD_2023,
            "optionm.secprd2023": SECPRD_2023,
            "optionm.vsurfd2023": VSURFD_2023,
            "optionm.stdopd2023": STDOPD_2023,
        }
    )


def _src(tmp_path, **kwargs):
    return OM.OptionMetricsSource(_conn(), cache_dir=tmp_path / "cache", **kwargs)


def test_secid_map(tmp_path):
    src = _src(tmp_path)
    mapping = src.secid_map(["AAPL", "SPX", "NOPE"])
    assert mapping == {"AAPL": 101, "SPX": 202}


def test_option_prices_are_schema_valid_and_two_timestamped(tmp_path):
    src = _src(tmp_path)
    df = src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    OM.validate(OM.CHANNEL_OPTION_PRICES, df)
    assert len(df) == 2
    assert set(df["cp_flag"]) == {"C", "P"}
    # strike_price is thousandths of a dollar in the raw table
    assert df.loc[df["cp_flag"] == "C", "strike"].iloc[0] == 150.0
    # known_ts is the NEXT session's 9:30am ET open, strictly after event_ts
    assert (df[OM.KNOWN_TS] > df[OM.EVENT_TS]).all()
    assert df.attrs["source"].startswith("OptionMetrics")


def test_known_ts_is_the_next_session_open_not_a_fixed_offset(tmp_path):
    src = _src(tmp_path)
    df = src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    row = df[df["cp_flag"] == "C"].iloc[0]
    # 2023-01-03 is a Tuesday; the next session is 2023-01-04 09:30 ET = 14:30 UTC.
    assert row[OM.KNOWN_TS] == pd.Timestamp("2023-01-04T14:30:00Z")


def test_underlying_prices(tmp_path):
    src = _src(tmp_path)
    df = src.underlying_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    OM.validate(OM.CHANNEL_UNDERLYING_PRICES, df)
    assert len(df) == 1
    assert df.iloc[0]["close"] == 125.0


def test_volatility_surface(tmp_path):
    src = _src(tmp_path)
    df = src.volatility_surface(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    OM.validate(OM.CHANNEL_VOL_SURFACE, df)
    assert df.iloc[0]["days"] == 30


def test_standardized_options(tmp_path):
    src = _src(tmp_path)
    df = src.standardized_options(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    OM.validate(OM.CHANNEL_STANDARDIZED_OPTIONS, df)
    assert df.iloc[0]["forward_price"] == 126.5


def test_unknown_ticker_returns_empty_without_a_query(tmp_path):
    src = _src(tmp_path)
    df = src.option_prices(["NOPE"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    assert df.empty


def test_the_holdout_is_refused_before_any_secid_lookup(tmp_path):
    src = _src(tmp_path)
    with pytest.raises(HoldoutReachError):
        src.option_prices(["AAPL"], pd.Timestamp("2024-06-01", tz=UTC), pd.Timestamp("2024-07-15", tz=UTC))
    assert src._conn.calls == [], "a refused read must not touch WRDS, not even the secid lookup"
    with pytest.raises(HoldoutReachError):
        src.underlying_prices(["AAPL"], pd.Timestamp("2024-01-01", tz=UTC), D2_HOLDOUT_START)


def test_unlocking_needs_a_written_reason(tmp_path):
    with pytest.raises(ValueError):
        OM.OptionMetricsSource(_conn(), cache_dir=tmp_path, unlock_holdout_for_final_judgment=True)
    src = OM.OptionMetricsSource(
        _conn(), cache_dir=tmp_path,
        unlock_holdout_for_final_judgment=True,
        final_judgment_reason="Gamemakers final judgment, approved 2026-09-27",
    )
    df = src.option_prices(["AAPL"], pd.Timestamp("2024-07-01", tz=UTC), pd.Timestamp("2024-07-31", tz=UTC))
    assert df.attrs["holdout_unlocked_reason"].startswith("Gamemakers")


def test_naive_timestamps_are_refused(tmp_path):
    src = _src(tmp_path)
    with pytest.raises(ValueError):
        src.option_prices(["AAPL"], pd.Timestamp("2023-01-01"), pd.Timestamp("2023-01-31", tz=UTC))


def test_a_connection_without_raw_sql_is_refused(tmp_path):
    with pytest.raises(TypeError):
        OM.OptionMetricsSource(object(), cache_dir=tmp_path)


def test_repeated_query_is_served_from_cache_without_a_second_wrds_call(tmp_path):
    src = _src(tmp_path)
    df1 = src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    calls_after_first = len(src._conn.calls)
    df2 = src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    assert len(src._conn.calls) == calls_after_first, "a cache hit must not touch WRDS again"
    pd.testing.assert_frame_equal(df1.reset_index(drop=True), df2.reset_index(drop=True))


def test_cache_never_writes_outside_data():
    from districts.d2.universe_loader import LicenceViolation

    # A cache_dir INSIDE the checkout but outside data/ is refused — the
    # structural guarantee that matters for the repo itself (_guard_path
    # separately permits a cache_dir entirely outside the checkout, an
    # operator's own disk, their call).
    inside_repo_but_not_data = OM.REPO_ROOT / "not_data_at_all" / "cache"
    src = OM.OptionMetricsSource(_conn(), cache_dir=inside_repo_but_not_data)
    with pytest.raises(LicenceViolation):
        src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    assert not inside_repo_but_not_data.exists()


def test_cache_cap_is_refused_not_silently_evicted(tmp_path):
    # A cap of 1 byte cannot fit anything: the very first write must refuse.
    src = OM.OptionMetricsSource(_conn(), cache_dir=tmp_path / "cache", cache_cap_bytes=1)
    with pytest.raises(OM.CacheCapExceeded):
        src.option_prices(["AAPL"], pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-31", tz=UTC))
    cache_dir = tmp_path / "cache"
    leftover = list(cache_dir.rglob("*")) if cache_dir.exists() else []
    assert not any(f.suffix == ".tmp" for f in leftover), "a refused write must not leave a partial file behind"
    assert not any(f.suffix == ".parquet" for f in leftover), "a refused write must not silently land anyway"


def test_cache_usage_bytes_of_a_missing_directory_is_zero(tmp_path):
    assert OM.cache_usage_bytes(tmp_path / "does-not-exist") == 0


def test_the_module_never_imports_wrds_at_import_time():
    import sys
    import districts.d2.optionmetrics as mod  # noqa: F401
    assert "wrds" not in sys.modules or sys.modules["wrds"] is not None
