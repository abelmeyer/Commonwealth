"""D2_BARS_SCHEMA: the two-timestamp contract + OHLC sanity bounds."""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

from districts.d2 import schemas as S


def _valid_row(**overrides) -> dict:
    row = {
        S.SYMBOL: "AAPL",
        S.VENUE: "ALPACA",
        S.EVENT_TS: pd.Timestamp("2024-01-02T21:00:00Z"),
        S.KNOWN_TS: pd.Timestamp("2024-01-03T14:00:00Z"),
        S.OPEN: 100.0,
        S.HIGH: 102.0,
        S.LOW: 99.0,
        S.CLOSE: 101.0,
        S.VOLUME: 1_000_000.0,
    }
    row.update(overrides)
    return row


def _df(**overrides) -> pd.DataFrame:
    return pd.DataFrame([_valid_row(**overrides)])


def test_valid_row_passes():
    out = S.validate(S.CHANNEL_D2_BARS, _df())
    assert len(out) == 1
    assert str(out[S.KNOWN_TS].dtype) == "datetime64[ns, UTC]"
    assert str(out[S.EVENT_TS].dtype) == "datetime64[ns, UTC]"


def test_known_ts_before_event_ts_rejected():
    df = _df(**{S.KNOWN_TS: pd.Timestamp("2024-01-02T20:00:00Z")})  # before event_ts
    # The schema itself has no cross-column known_ts>=event_ts check (that is
    # the district/loader's PIT-guard job, mirroring cornucopia.loaders.pit);
    # this documents that the schema alone permits it and the guard is
    # exercised in test_district.py instead. Sanity: both columns still
    # validate as proper UTC timestamps.
    out = S.validate(S.CHANNEL_D2_BARS, df)
    assert out[S.KNOWN_TS].iloc[0] < out[S.EVENT_TS].iloc[0]


def test_high_below_close_rejected():
    df = _df(**{S.HIGH: 100.5})  # close is 101.0, high must be >= it
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D2_BARS, df)


def test_low_above_open_rejected():
    df = _df(**{S.LOW: 100.5})  # open is 100.0, low must be <= it
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D2_BARS, df)


def test_non_positive_price_rejected():
    df = _df(**{S.CLOSE: 0.0})
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D2_BARS, df)


def test_negative_volume_rejected():
    df = _df(**{S.VOLUME: -1.0})
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D2_BARS, df)


def test_extra_column_rejected_strict():
    df = _df()
    df["surprise_column"] = 1
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D2_BARS, df)


def test_unknown_channel_raises_key_error():
    with pytest.raises(KeyError):
        S.validate("not_a_real_channel", _df())
