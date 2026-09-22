"""RULES Amendment 7's hold-to-settlement fill/settlement model — known-answer tests.

The two constants pinned in :func:`test_the_amendment_7_constants_are_pinned`
matter more than any single number here: Amendment 7 clause 2 permits making
either MORE conservative (a bigger surcharge, a smaller cap) at any time, and
requires a further dated amendment to do the opposite. A silent change to
either value would be exactly the kind of undated relaxation §3/Amendment 7
forbid.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.orders import Order, Side
from cornucopia.recorder import schemas as S
from costs.d3_settlement import (
    ENTRY_ASK_SURCHARGE_CENTS,
    MAX_CONTRACTS_PER_MARKET,
    RESULT_UNRESOLVED,
    RESULT_VOID,
    settle_order,
)
from costs.fees import kalshi_trade_fee_usd

SYMBOL = "KXBTC15M-26SEP15-1200"
ENTRY_TS = pd.Timestamp("2026-09-15T11:52:00Z")
SETTLE_TS = pd.Timestamp("2026-09-15T12:00:00Z")


def _candle_row(known_ts, yes_bid_close, yes_ask_close, price_close=None):
    return {
        S.VENUE: "KALSHI",
        S.SYMBOL: SYMBOL,
        S.EVENT_TS: known_ts,
        S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False,
        S.YES_BID_CLOSE: yes_bid_close,
        S.YES_ASK_CLOSE: yes_ask_close,
        S.PRICE_CLOSE: price_close if price_close is not None else float("nan"),
        S.VOLUME: 1.0,
        S.OPEN_INTEREST: 1.0,
    }


def _candles(*rows):
    return pd.DataFrame([_candle_row(*row) for row in rows])


def _resolution(result, settlement_price, known_ts=SETTLE_TS):
    return pd.Series(
        {
            S.VENUE: "KALSHI",
            S.SYMBOL: SYMBOL,
            S.EVENT_TS: known_ts,
            S.KNOWN_TS: known_ts,
            S.EVENT_TS_IMPUTED: False,
            S.RESULT: result,
            S.SETTLEMENT_PRICE: settlement_price,
        }
    )


def _order(side=Side.BUY, size=1.0, known_ts=ENTRY_TS):
    return Order(asset=SYMBOL, side=side, size=size, known_ts=known_ts)


def test_the_amendment_7_constants_are_pinned():
    assert ENTRY_ASK_SURCHARGE_CENTS == 1
    assert MAX_CONTRACTS_PER_MARKET == 1


# --- (a) in-band favourite, entered once at ask+1, settles with the fee deducted ---


def test_yes_favourite_enters_at_ask_plus_one_and_settles_to_the_recorded_outcome():
    candles = _candles((ENTRY_TS, 86, 90))
    resolution = _resolution("yes", 100.0)
    got = settle_order(_order(Side.BUY), candles, resolution)

    assert got is not None
    assert got.side == "yes"
    assert got.entry_price_cents == 90 + ENTRY_ASK_SURCHARGE_CENTS == 91
    assert got.contracts == 1
    expected_fee = kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    assert got.fee_usd == pytest.approx(expected_fee)
    assert got.result == "yes"
    assert got.settle_known_ts == SETTLE_TS
    # settlement credit 100c, paid 91c, minus the fee.
    assert got.pnl_usd == pytest.approx((100 - 91) / 100.0 - expected_fee)


def test_no_favourite_enters_at_its_own_ask_and_settles_mirrored():
    # yes_bid=10, yes_ask=14 -> favourite NO, no_ask = 100 - yes_bid = 90.
    candles = _candles((ENTRY_TS, 10, 14))
    resolution = _resolution("no", 0.0)  # NO wins -> settlement credit on NO side = 100.
    got = settle_order(_order(Side.SELL), candles, resolution)

    assert got is not None
    assert got.side == "no"
    assert got.entry_price_cents == 90 + ENTRY_ASK_SURCHARGE_CENTS == 91
    assert got.result == "no"
    expected_fee = kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    assert got.pnl_usd == pytest.approx((100 - 91) / 100.0 - expected_fee)


def test_a_losing_settlement_still_deducts_the_fee():
    candles = _candles((ENTRY_TS, 86, 90))
    resolution = _resolution("no", 0.0)
    got = settle_order(_order(Side.BUY), candles, resolution)
    expected_fee = kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    assert got.pnl_usd == pytest.approx((0 - 91) / 100.0 - expected_fee)


def test_never_more_than_the_cap_even_if_the_order_asks_for_more():
    candles = _candles((ENTRY_TS, 86, 90))
    resolution = _resolution("yes", 100.0)
    got = settle_order(_order(Side.BUY, size=5.0), candles, resolution)
    assert got.contracts == MAX_CONTRACTS_PER_MARKET == 1


# --- (b) out of band is the strategy's job (tested there); null ask -> no fill ---


def test_a_null_ask_at_the_entry_bucket_is_no_fill():
    candles = _candles((ENTRY_TS, 86, float("nan")))
    resolution = _resolution("yes", 100.0)
    assert settle_order(_order(Side.BUY), candles, resolution) is None


def test_a_missing_entry_bucket_is_no_fill():
    candles = _candles((ENTRY_TS + pd.Timedelta(minutes=1), 86, 90))
    resolution = _resolution("yes", 100.0)
    assert settle_order(_order(Side.BUY), candles, resolution) is None


# --- (c) structural no-stop: settlement ignores everything between entry and settlement ---


def test_settlement_ignores_an_interim_collapse_through_the_published_stop():
    """The published bot would have stopped out below 40c; this model must not."""
    candles = _candles(
        (ENTRY_TS, 86, 90),
        (ENTRY_TS + pd.Timedelta(minutes=1), 30, 33),  # crosses the 40c stop
        (ENTRY_TS + pd.Timedelta(minutes=2), 5, 8),
    )
    resolution = _resolution("yes", 100.0)  # settles YES despite the interim collapse
    got = settle_order(_order(Side.BUY), candles, resolution)
    expected_fee = kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    # Priced ONLY off the entry bucket (ask 90) and the settlement (100) —
    # the interim 30/33, 5/8 buckets must not appear anywhere in the math.
    assert got.entry_price_cents == 91
    assert got.pnl_usd == pytest.approx((100 - 91) / 100.0 - expected_fee)


# --- void and unresolved ---


def test_void_is_a_full_wash():
    candles = _candles((ENTRY_TS, 86, 90))
    resolution = _resolution(RESULT_VOID, float("nan"))
    got = settle_order(_order(Side.BUY), candles, resolution)
    assert got.result == RESULT_VOID
    assert got.pnl_usd == 0.0


def test_unresolved_marks_at_the_last_candle_mid_and_is_reported_separately():
    candles = _candles(
        (ENTRY_TS, 86, 90),
        (ENTRY_TS + pd.Timedelta(minutes=1), 80, 84),
    )
    got = settle_order(_order(Side.BUY), candles, None)
    assert got.result == RESULT_UNRESOLVED
    assert got.mark_price_cents == pytest.approx((80 + 84) / 2.0)
    expected_fee = kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    assert got.pnl_usd == pytest.approx((82 - 91) / 100.0 - expected_fee)
