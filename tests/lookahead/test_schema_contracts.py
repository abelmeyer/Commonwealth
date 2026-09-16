"""Lookahead audit #4 — schema contracts (SPEC §5).

pandera contracts on every recorded table, plus enforcement that the
two-timestamp columns are present and tz-aware on every channel. This is the
audit that gates ``cornucopia/`` commits today (the recorder is the only data
layer that exists so far). Audits #1-3 activate as their subjects land — see the
sibling placeholder modules.
"""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

from cornucopia.kalshi import normalize as KN
from cornucopia.kalshi import backfill_schemas as KB
from cornucopia.kalshi.backfill import venue_clock
from cornucopia.recorder import normalize as N
from cornucopia.recorder import schemas as S
from cornucopia.recorder.bookdiff import BookDiffer
from cornucopia.loaders.store import validate_against
from tests.fakes import (
    RECEIPT_EPOCH,
    make_book,
    make_funding,
    make_open_interest,
    make_trade,
)

# one representative normalized batch per channel. The book's producer is
# stateful (D-114) and is exercised on the path that actually runs: a fresh
# BookDiffer's first callback is the snapshot batch.
_SAMPLES = {
    S.CHANNEL_BOOK: lambda: BookDiffer(record_depth=None, snapshot_seconds=None).normalize(
        make_book(bids={100.0: 2.0}, asks={100.5: 1.0}), RECEIPT_EPOCH
    ),
    S.CHANNEL_TRADES: lambda: N.normalize_trade(make_trade(), RECEIPT_EPOCH),
    S.CHANNEL_FUNDING: lambda: N.normalize_funding(make_funding(), RECEIPT_EPOCH),
    S.CHANNEL_OPEN_INTEREST: lambda: N.normalize_open_interest(make_open_interest(), RECEIPT_EPOCH),
    S.CHANNEL_KALSHI_BOOK: lambda: KN.normalize_book(
        "KXTEST-26AUG-T3.0", {"yes": [[43, 120]], "no": [[56, 80]]}, RECEIPT_EPOCH
    ),
    S.CHANNEL_KALSHI_TRADES: lambda: KN.normalize_trades(
        "KXTEST-26AUG-T3.0",
        [{"trade_id": "t1", "taker_side": "yes", "yes_price": 43, "count": 7,
          "created_time": "2026-08-02T23:59:00Z"}],
        RECEIPT_EPOCH,
    ),
    # D3 outcomes (D-151). The settlement instant precedes our poll, which is
    # the whole point: known_ts carries the delay before we could have known
    # how the market ended.
    S.CHANNEL_KALSHI_RESOLUTIONS: lambda: KN.normalize_resolutions(
        [{"ticker": "KXTEST-26AUG-T3.0", "result": "yes",
          "close_time": "2026-08-02T23:00:00Z"}],
        RECEIPT_EPOCH,
    ),
}


def test_every_channel_has_a_schema():
    assert set(_SAMPLES) == set(S.SCHEMAS), "a channel is missing a sample or a schema"


@pytest.mark.parametrize("channel", sorted(_SAMPLES))
def test_normalized_batch_satisfies_contract(channel):
    df = pd.DataFrame(_SAMPLES[channel]())
    validated = S.validate(channel, df)
    assert not validated.empty


@pytest.mark.parametrize("channel", sorted(_SAMPLES))
def test_two_timestamp_rule_enforced_on_every_channel(channel):
    validated = S.validate(channel, pd.DataFrame(_SAMPLES[channel]()))
    for col in (S.EVENT_TS, S.KNOWN_TS):
        assert col in validated.columns
        assert str(validated[col].dtype) == "datetime64[ns, UTC]", f"{channel}.{col} must be tz-aware UTC"
    assert S.EVENT_TS_IMPUTED in validated.columns  # imputation is always explicit


@pytest.mark.parametrize("channel", sorted(_SAMPLES))
def test_unaudited_column_is_rejected(channel):
    """A column the normalizer never intended must not silently reach storage."""
    df = pd.DataFrame(_SAMPLES[channel]())
    df["leaked_future_col"] = 1.0
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(channel, df)


# --- the BACKFILL registry (D-174) --------------------------------------------
# Kalshi history channels live in their own registry (never in S.SCHEMAS, which
# QC reads as the list of live feeds) but they are recorded tables all the same,
# so the same three contracts apply. On these rows known_ts is the venue's own
# clock; the two-timestamp rule still demands known_ts >= event_ts.
_BACKFILL_SAMPLES = {
    # The twins are what the backfill actually writes: the live normalizer's
    # rows moved onto the venue's clock.
    KB.CHANNEL_KALSHI_TRADES_HIST: lambda: venue_clock(_SAMPLES[S.CHANNEL_KALSHI_TRADES]()),
    KB.CHANNEL_KALSHI_RESOLUTIONS_HIST: lambda: venue_clock(_SAMPLES[S.CHANNEL_KALSHI_RESOLUTIONS]()),
    KB.CHANNEL_KALSHI_CANDLES: lambda: KN.normalize_candles(
        "KXTEST-26AUG-T3.0",
        [{"end_period_ts": 1754179140, "yes_bid": {"close": 84}, "yes_ask": {"close": 86},
          "price": {"close": 85}, "volume": 3, "open_interest": 10}],
        RECEIPT_EPOCH,
    ),
}


def test_every_backfill_channel_has_a_schema_and_none_leaks_into_the_live_registry():
    assert set(_BACKFILL_SAMPLES) == set(KB.BACKFILL_SCHEMAS)
    assert not set(KB.BACKFILL_SCHEMAS) & set(S.SCHEMAS), "a backfilled channel would read as a silent live feed"


@pytest.mark.parametrize("channel", sorted(_BACKFILL_SAMPLES))
def test_backfill_batch_satisfies_contract_and_the_two_timestamp_rule(channel):
    validated = validate_against(KB.BACKFILL_SCHEMAS, channel, pd.DataFrame(_BACKFILL_SAMPLES[channel]()))
    assert not validated.empty
    for col in (S.EVENT_TS, S.KNOWN_TS):
        assert str(validated[col].dtype) == "datetime64[ns, UTC]", f"{channel}.{col} must be tz-aware UTC"
    assert S.EVENT_TS_IMPUTED in validated.columns
    assert (validated[S.KNOWN_TS] >= validated[S.EVENT_TS]).all(), "nothing is known before it happens"


@pytest.mark.parametrize("channel", sorted(_BACKFILL_SAMPLES))
def test_backfill_unaudited_column_is_rejected(channel):
    df = pd.DataFrame(_BACKFILL_SAMPLES[channel]())
    df["leaked_future_col"] = 1.0
    with pytest.raises(pandera.errors.SchemaErrors):
        validate_against(KB.BACKFILL_SCHEMAS, channel, df)


# --- every declared dtype must be one the store can actually hold (D-181) ------


@pytest.mark.parametrize(
    "registry_name,registry",
    [("recorder", S.SCHEMAS), ("kalshi backfill", KB.BACKFILL_SCHEMAS)],
)
def test_no_column_declares_a_pandas_extension_dtype(registry_name, registry):
    """A contract the store cannot hold is not a contract — it is a deferred crash.

    ArcticDB's normalizer handles numpy dtypes only: a pandas extension dtype
    (``Int64``, ``boolean``, ``string``) raises "Cannot interpret 'Int64Dtype()'
    as a data type" at write time. D-165 fixed a validation failure by reaching
    for nullable ``Int64`` and introduced exactly that, and nothing caught it for
    two days because the channel in question had never had a successful write
    (D-167). Nullable-and-numeric is spelled ``float`` here, with NaN as the
    absence; nullable-and-textual is ``str`` (object), which the store does hold.
    """
    for channel, schema in registry.items():
        for name, column in schema.columns.items():
            dtype = pd.api.types.pandas_dtype(column.dtype.type)
            if isinstance(dtype, pd.DatetimeTZDtype):
                # The one extension dtype the store demonstrably holds: every
                # channel's event_ts/known_ts pair is tz-aware UTC and has been
                # written and read back since the recorder's first cycle.
                continue
            assert not isinstance(dtype, pd.api.extensions.ExtensionDtype), (
                f"{registry_name}/{channel}.{name} declares {dtype!r}, a masked pandas "
                "extension dtype ArcticDB cannot store — use float (NaN is the absence)"
            )
