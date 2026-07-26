"""Unit tests for the canonical pandera schemas (the storage-boundary contract)."""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

from cornucopia.recorder import normalize as N
from cornucopia.recorder import schemas as S
from tests.fakes import RECEIPT_EPOCH, make_trade


def _valid_trades_df() -> pd.DataFrame:
    rows = N.normalize_trade(make_trade(), RECEIPT_EPOCH)
    return pd.DataFrame(rows)


def test_valid_dataframe_passes():
    out = S.validate(S.CHANNEL_TRADES, _valid_trades_df())
    assert len(out) == 1
    # timestamps are tz-aware UTC after validation/coercion
    assert str(out[S.KNOWN_TS].dtype) == "datetime64[ns, UTC]"


def test_negative_price_rejected():
    df = _valid_trades_df()
    df.loc[0, S.PRICE] = -1.0
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_TRADES, df)


def test_missing_known_ts_rejected():
    df = _valid_trades_df().drop(columns=[S.KNOWN_TS])
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_TRADES, df)


def test_extra_column_rejected_by_strict():
    df = _valid_trades_df()
    df["surprise"] = 1
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_TRADES, df)


def test_unknown_channel_raises():
    with pytest.raises(KeyError):
        S.validate("not_a_channel", _valid_trades_df())
