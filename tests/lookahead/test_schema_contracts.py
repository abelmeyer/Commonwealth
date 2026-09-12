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
from cornucopia.recorder import normalize as N
from cornucopia.recorder import schemas as S
from cornucopia.recorder.bookdiff import BookDiffer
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
