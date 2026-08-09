from decimal import Decimal

import pytest

from reconcile import FillRecord


def test_signed_qty_buy_is_positive():
    fill = FillRecord(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=Decimal("2"), price=Decimal("100"))
    assert fill.signed_qty == Decimal("2")


def test_signed_qty_sell_is_negative():
    fill = FillRecord(venue_fill_id="1", symbol="BTC-USD", side="sell", qty=Decimal("2"), price=Decimal("100"))
    assert fill.signed_qty == Decimal("-2")


def test_rejects_unknown_side():
    with pytest.raises(ValueError, match="side"):
        FillRecord(venue_fill_id="1", symbol="BTC-USD", side="short", qty=Decimal("1"), price=Decimal("1"))


@pytest.mark.parametrize("field", ["venue_fill_id", "symbol"])
def test_rejects_empty_identifiers(field):
    kwargs = dict(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=Decimal("1"), price=Decimal("1"))
    kwargs[field] = ""
    with pytest.raises(ValueError):
        FillRecord(**kwargs)


def test_rejects_float_qty():
    with pytest.raises(TypeError):
        FillRecord(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=1.0, price=Decimal("1"))


def test_rejects_float_price():
    with pytest.raises(TypeError):
        FillRecord(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=Decimal("1"), price=1.0)


@pytest.mark.parametrize("qty", [Decimal("0"), Decimal("-1")])
def test_rejects_nonpositive_qty(qty):
    with pytest.raises(ValueError, match="qty"):
        FillRecord(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=qty, price=Decimal("1"))


@pytest.mark.parametrize("price", [Decimal("0"), Decimal("-1")])
def test_rejects_nonpositive_price(price):
    with pytest.raises(ValueError, match="price"):
        FillRecord(venue_fill_id="1", symbol="BTC-USD", side="buy", qty=Decimal("1"), price=price)
