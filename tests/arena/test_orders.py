"""Order/Fill validation and the Side sign convention."""
import pandas as pd
import pytest

from arena.orders import Order, Side

TS = pd.Timestamp("2026-01-01T00:00:00Z")


def test_side_sign():
    assert Side.BUY.sign == 1
    assert Side.SELL.sign == -1


def test_order_rejects_nonpositive_size():
    with pytest.raises(ValueError, match="size must be"):
        Order(asset="BTC", side=Side.BUY, size=0.0, known_ts=TS)
    with pytest.raises(ValueError, match="size must be"):
        Order(asset="BTC", side=Side.BUY, size=-1.0, known_ts=TS)


@pytest.mark.parametrize("urgency", [-0.1, 1.1])
def test_order_rejects_urgency_out_of_range(urgency):
    with pytest.raises(ValueError, match="urgency must be"):
        Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS, urgency=urgency)


def test_order_ids_are_unique_and_increasing():
    a = Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS)
    b = Order(asset="BTC", side=Side.SELL, size=1.0, known_ts=TS)
    assert b.order_id > a.order_id
