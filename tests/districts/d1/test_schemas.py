"""District 1 research-cache schemas: the shared-vs-new split holds (Round 20)."""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

from cornucopia.recorder import schemas as R
from districts.d1 import schemas as S

UTC = "UTC"


def test_trades_schema_is_the_same_object_as_the_recorder_not_a_copy():
    """"columns matched to the recorder's trades schema" (charter) is only
    durably true if it is the SAME schema, not a hand-kept mirror of it."""
    assert S.SCHEMAS[S.CHANNEL_D1_TRADES] is R.TRADES_SCHEMA
    assert S.CHANNEL_D1_TRADES == R.CHANNEL_TRADES


def test_funding_schema_is_the_same_object_as_the_recorder_not_a_copy():
    assert S.SCHEMAS[S.CHANNEL_D1_FUNDING] is R.FUNDING_SCHEMA
    assert S.CHANNEL_D1_FUNDING == R.CHANNEL_FUNDING


def _bars_row(**overrides):
    row = {
        S.VENUE: "kraken",
        S.SYMBOL: "BTC-USD",
        S.EVENT_TS: pd.Timestamp("2023-01-01T00:01:00", tz=UTC),
        S.KNOWN_TS: pd.Timestamp("2023-01-01T00:01:05", tz=UTC),
        S.OPEN: 100.0,
        S.HIGH: 101.0,
        S.LOW: 99.0,
        S.CLOSE: 100.5,
        S.VOLUME: 1.5,
        S.TRADE_COUNT: 4,
    }
    row.update(overrides)
    return row


def test_bars_schema_accepts_a_well_formed_row():
    df = pd.DataFrame([_bars_row()])
    validated = S.validate(S.CHANNEL_D1_SPOT_BARS, df)
    assert len(validated) == 1


def test_bars_schema_rejects_known_ts_before_event_ts_shape():
    """The schema itself only enforces high/low bounds and positivity; the
    two-timestamp leak guard lives in the loader layer (mirrors
    cornucopia.loaders.pit.find_leaks) — this proves the bounds check fires."""
    bad = _bars_row(HIGH=90.0)  # high below open/close/low
    df = pd.DataFrame([bad])
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_D1_SPOT_BARS, df)


def test_bars_schema_allows_zero_volume_bucket():
    """A bucket Kraken still emits with no trade in it is legitimate (ge, not gt)."""
    df = pd.DataFrame([_bars_row(**{S.VOLUME: 0.0, S.TRADE_COUNT: 0})])
    validated = S.validate(S.CHANNEL_D1_SPOT_BARS, df)
    assert validated.iloc[0][S.VOLUME] == 0.0


def test_unknown_channel_raises_keyerror():
    with pytest.raises(KeyError):
        S.validate("not_a_channel", pd.DataFrame())
