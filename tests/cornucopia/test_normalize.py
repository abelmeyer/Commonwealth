"""Unit tests for the two-timestamp normalization layer."""
from __future__ import annotations

import pandas as pd

from cornucopia.recorder import normalize as N
from cornucopia.recorder import schemas as S
from tests.fakes import (
    EVENT_EPOCH,
    RECEIPT_EPOCH,
    make_book,
    make_funding,
    make_open_interest,
    make_trade,
)

EXPECTED_EVENT = pd.Timestamp(EVENT_EPOCH, unit="s", tz="UTC")
EXPECTED_KNOWN = pd.Timestamp(RECEIPT_EPOCH, unit="s", tz="UTC")


def test_trade_two_timestamps_and_fields():
    (row,) = N.normalize_trade(make_trade(side="BUY", tid=99), RECEIPT_EPOCH)
    assert row[S.EVENT_TS] == EXPECTED_EVENT
    assert row[S.KNOWN_TS] == EXPECTED_KNOWN
    assert row[S.EVENT_TS_IMPUTED] is False
    assert row[S.SIDE] == "buy"          # side is lowercased
    assert row[S.TRADE_ID] == "99"       # id coerced to str
    assert row[S.VENUE] == "BYBIT"


def test_event_ts_imputed_when_exchange_ts_missing():
    (row,) = N.normalize_trade(make_trade(ts=None), RECEIPT_EPOCH)
    assert row[S.EVENT_TS_IMPUTED] is True
    # imputation makes event_ts fall back to known_ts, never invents a value
    assert row[S.EVENT_TS] == row[S.KNOWN_TS] == EXPECTED_KNOWN


def test_book_snapshot_emits_all_levels():
    book = make_book(delta=None, bids={100.0: 2.0, 99.5: 1.0}, asks={100.5: 3.0})
    rows = N.normalize_book(book, RECEIPT_EPOCH)
    assert len(rows) == 3
    assert all(r[S.IS_SNAPSHOT] for r in rows)
    assert {r[S.SIDE] for r in rows} == {"bid", "ask"}
    bid = next(r for r in rows if r[S.PRICE] == 100.0)
    assert bid[S.SIDE] == "bid" and bid[S.SIZE] == 2.0


def test_book_delta_preserves_zero_size_removal():
    book = make_book(delta={"bid": [(100.0, 0.0)], "ask": [(101.0, 5.0)]})
    rows = N.normalize_book(book, RECEIPT_EPOCH)
    assert len(rows) == 2
    assert all(not r[S.IS_SNAPSHOT] for r in rows)
    removal = next(r for r in rows if r[S.SIDE] == "bid")
    assert removal[S.SIZE] == 0.0  # a level removal is kept verbatim


def test_funding_handles_optional_mark_price():
    (row,) = N.normalize_funding(make_funding(mark_price=None), RECEIPT_EPOCH)
    assert row[S.FUNDING_RATE] == 0.0001
    assert row[S.MARK_PRICE] is None
    assert row[S.NEXT_FUNDING_TS] == pd.Timestamp(EVENT_EPOCH + 28_800, unit="s", tz="UTC")


def test_open_interest_row():
    (row,) = N.normalize_open_interest(make_open_interest(open_interest=42.0), RECEIPT_EPOCH)
    assert row[S.OPEN_INTEREST] == 42.0
    assert row[S.KNOWN_TS] == EXPECTED_KNOWN
