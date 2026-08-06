"""Portfolio ledger: cash accounting, weighted-avg entry, realized P&L, equity."""
import pandas as pd
import pytest

from arena.orders import Fill, Side
from arena.portfolio import Portfolio

TS = pd.Timestamp("2026-01-01T00:00:00Z")


def make_fill(side, size, price, ref_price=None, order_id=1, asset="BTC"):
    ref_price = ref_price if ref_price is not None else price
    return Fill(
        order_id=order_id,
        asset=asset,
        side=side,
        size=size,
        ref_price=ref_price,
        price=price,
        known_ts=TS,
        bps_expected=0.0,
        bps_std=0.0,
        bps_realized=0.0,
        notional=size * price,
        cost_usd=0.0,
    )


def test_starting_cash_rejects_negative():
    with pytest.raises(ValueError, match="starting_cash"):
        Portfolio(starting_cash=-1.0)


def test_open_long_updates_cash_and_position():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=2.0, price=100.0))
    assert pf.cash == pytest.approx(100_000.0 - 200.0)
    pos = pf.position("BTC")
    assert pos.qty == pytest.approx(2.0)
    assert pos.avg_price == pytest.approx(100.0)


def test_extending_long_updates_weighted_average_price():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=2.0, price=100.0))
    pf.apply_fill(make_fill(Side.BUY, size=2.0, price=200.0))
    pos = pf.position("BTC")
    assert pos.qty == pytest.approx(4.0)
    assert pos.avg_price == pytest.approx(150.0)  # (2*100 + 2*200) / 4


def test_partial_close_realizes_pnl_and_keeps_avg_price():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=10.0, price=100.0))
    pf.apply_fill(make_fill(Side.SELL, size=4.0, price=90.0))
    pos = pf.position("BTC")
    assert pos.qty == pytest.approx(6.0)
    assert pos.avg_price == pytest.approx(100.0)  # unchanged for the remainder
    assert pos.realized_pnl == pytest.approx(4 * (90.0 - 100.0))  # -40
    assert pf.realized_pnl_total == pytest.approx(-40.0)


def test_full_close_zeroes_position_and_avg_price():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=10.0, price=100.0))
    pf.apply_fill(make_fill(Side.SELL, size=10.0, price=110.0))
    pos = pf.position("BTC")
    assert pos.qty == pytest.approx(0.0)
    assert pos.avg_price == pytest.approx(0.0)
    assert pos.realized_pnl == pytest.approx(100.0)  # 10 * (110-100)


def test_flip_closes_old_and_opens_new_at_fill_price():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=10.0, price=100.0))
    pf.apply_fill(make_fill(Side.SELL, size=15.0, price=90.0))
    pos = pf.position("BTC")
    assert pos.qty == pytest.approx(-5.0)
    assert pos.avg_price == pytest.approx(90.0)
    assert pos.realized_pnl == pytest.approx(10 * (90.0 - 100.0))  # -100, only the closed 10


def test_cash_accounting_matches_signed_notional_exactly():
    pf = Portfolio(starting_cash=1_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=1.0, price=100.0))
    pf.apply_fill(make_fill(Side.SELL, size=1.0, price=120.0))
    # bought at 100 (-100 cash), sold at 120 (+120 cash): net +20
    assert pf.cash == pytest.approx(1_000.0 + 20.0)


def test_equity_reflects_unrealized_pnl_via_mark_price():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=2.0, price=100.0))
    # cash = 100_000 - 200 = 99_800; mark to 150 -> position worth 300
    assert pf.equity({"BTC": 150.0}) == pytest.approx(99_800.0 + 300.0)


def test_equity_missing_mark_defaults_to_zero_contribution():
    pf = Portfolio(starting_cash=100_000.0)
    pf.apply_fill(make_fill(Side.BUY, size=2.0, price=100.0))
    assert pf.equity({}) == pytest.approx(pf.cash)
