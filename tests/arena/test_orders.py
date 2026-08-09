"""Order/Fill validation and the Side sign convention."""
import pandas as pd
import pytest

from arena.orders import Order, OrderType, Side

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


def test_order_coerces_string_side():
    """D-069 debt: `Order(side="buy")` used to construct cleanly and only
    fail deep inside the Engine with `'str' object has no attribute 'sign'`.
    It must now coerce to the real Side member at construction time."""
    buy = Order(asset="BTC", side="buy", size=1.0, known_ts=TS)
    sell = Order(asset="BTC", side="sell", size=1.0, known_ts=TS)
    assert buy.side is Side.BUY
    assert sell.side is Side.SELL
    assert buy.side.sign == 1
    assert sell.side.sign == -1


def test_order_accepts_side_enum_unchanged():
    order = Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS)
    assert order.side is Side.BUY


def test_order_rejects_invalid_side_string():
    with pytest.raises(ValueError, match="side must be"):
        Order(asset="BTC", side="long", size=1.0, known_ts=TS)


def test_order_rejects_non_string_non_side():
    with pytest.raises(TypeError, match="side must be"):
        Order(asset="BTC", side=1, size=1.0, known_ts=TS)
    with pytest.raises(TypeError, match="side must be"):
        Order(asset="BTC", side=None, size=1.0, known_ts=TS)


# --- order type (Track X) ----------------------------------------------------


def test_orders_default_to_market_so_existing_callers_are_unaffected():
    order = Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS)
    assert order.order_type is OrderType.MARKET
    assert order.limit_price is None


def test_a_limit_order_carries_its_price():
    order = Order(
        asset="BTC",
        side=Side.BUY,
        size=1.0,
        known_ts=TS,
        order_type=OrderType.LIMIT,
        limit_price=100.0,
    )
    assert order.order_type is OrderType.LIMIT
    assert order.limit_price == 100.0


def test_order_coerces_string_order_type():
    order = Order(
        asset="BTC", side="buy", size=1.0, known_ts=TS,
        order_type="limit", limit_price=100.0,
    )
    assert order.order_type is OrderType.LIMIT


def test_a_limit_order_without_a_price_is_rejected_at_construction():
    """The failure mode this prevents is the D-069 one: an order that builds
    fine and only blows up inside the matching loop, where the traceback
    points at the fill model rather than at the strategy that made it."""
    with pytest.raises(ValueError, match="requires a limit_price"):
        Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS, order_type=OrderType.LIMIT)


def test_a_non_positive_limit_price_is_rejected():
    with pytest.raises(ValueError, match="limit_price must be > 0"):
        Order(
            asset="BTC", side=Side.BUY, size=1.0, known_ts=TS,
            order_type=OrderType.LIMIT, limit_price=0.0,
        )


def test_a_market_order_with_a_limit_price_is_rejected():
    """Silently ignoring the price would turn a passive order into an
    aggressive one without saying so — the most expensive kind of typo."""
    with pytest.raises(ValueError, match="only meaningful on a LIMIT order"):
        Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS, limit_price=100.0)


def test_order_rejects_invalid_order_type_string():
    with pytest.raises(ValueError, match="order_type must be"):
        Order(asset="BTC", side=Side.BUY, size=1.0, known_ts=TS, order_type="stop")
