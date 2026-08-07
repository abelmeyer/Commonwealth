"""Engine: the event loop, order execution via the injected cost model, outputs."""
import pandas as pd
import pytest

from cornucopia.recorder import schemas as S

from arena.engine import Engine, _time_of_day
from arena.events import build_event_stream
from arena.orders import Order, Side
from tests.arena.fakes import FixedCostModel, zero_cost_model
from tools.synth_market_data import generate_book, generate_trades

ASSET = "BTC-USDT-PERP"


def _events(periods=30, seed=7):
    book = generate_book(periods=periods, seed=seed)
    trades = generate_trades(periods=periods, seed=seed)
    return build_event_stream({S.CHANNEL_BOOK: book, S.CHANNEL_TRADES: trades})


def test_time_of_day_fraction():
    ts = pd.Timestamp("2026-01-01T06:30:00Z")
    assert _time_of_day(ts) == pytest.approx(6.5 / 24.0)
    assert _time_of_day(pd.Timestamp("2026-01-01T00:00:00Z")) == 0.0


def test_equity_curve_has_one_row_per_event():
    events = _events()
    engine = Engine(events, strategy=lambda ctx: [], cost_model=zero_cost_model)
    result = engine.run()
    assert len(result.equity_curve) == len(events)
    assert list(result.equity_curve.columns) == ["known_ts", "equity"]


def test_no_orders_means_flat_equity_at_starting_cash():
    events = _events()
    engine = Engine(events, strategy=lambda ctx: [], cost_model=zero_cost_model, starting_cash=250_000.0)
    result = engine.run()
    assert (result.equity_curve["equity"] == 250_000.0).all()
    assert result.trade_log.empty


def test_cost_model_called_with_order_params_and_fractional_tod():
    events = _events()
    cost_model = FixedCostModel(bps_expected=10.0, bps_std=2.0)
    fired = {"done": False}

    def strategy(ctx):
        if not fired["done"] and ctx.mid_prices.get(ASSET) is not None:
            fired["done"] = True
            return [Order(asset=ASSET, side=Side.BUY, size=3.0, known_ts=ctx.known_ts, urgency=0.4)]
        return []

    engine = Engine(events, strategy, cost_model)
    result = engine.run()

    assert len(cost_model.calls) == 1
    asset, size, urgency, tod = cost_model.calls[0]
    assert asset == ASSET
    assert size == 3.0
    assert urgency == 0.4
    assert 0.0 <= tod < 1.0

    [row] = result.trade_log.to_dict("records")
    assert row["bps_expected"] == 10.0
    assert row["bps_std"] == 2.0
    assert row["side"] == "buy"


def test_zero_cost_fill_price_equals_reference_price():
    events = _events()
    seen_ref = {}

    def strategy(ctx):
        if ASSET in ctx.mid_prices and "order" not in seen_ref:
            seen_ref["order"] = True
            seen_ref["ref"] = ctx.mid_prices[ASSET]
            return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]
        return []

    engine = Engine(events, strategy, zero_cost_model)
    result = engine.run()
    [row] = result.trade_log.to_dict("records")
    assert row["price"] == pytest.approx(seen_ref["ref"])
    assert row["ref_price"] == pytest.approx(seen_ref["ref"])


def test_buy_pays_more_than_reference_sell_receives_less():
    events = _events()
    cost_model = FixedCostModel(bps_expected=20.0, bps_std=0.0)

    def buy_once(ctx):
        if ASSET in ctx.mid_prices:
            return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]
        return []

    def sell_once(ctx):
        if ASSET in ctx.mid_prices:
            return [Order(asset=ASSET, side=Side.SELL, size=1.0, known_ts=ctx.known_ts)]
        return []

    buy_result = Engine(events, buy_once, cost_model).run()
    sell_result = Engine(_events(), sell_once, cost_model).run()

    buy_row = buy_result.trade_log.iloc[0]
    sell_row = sell_result.trade_log.iloc[0]
    assert buy_row["price"] > buy_row["ref_price"]
    assert sell_row["price"] < sell_row["ref_price"]


def test_turnover_matches_manual_calculation():
    events = _events()
    cost_model = FixedCostModel(bps_expected=0.0, bps_std=0.0)
    count = {"n": 0}

    def strategy(ctx):
        if ASSET in ctx.mid_prices and count["n"] < 3:
            count["n"] += 1
            return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]
        return []

    engine = Engine(events, strategy, cost_model, starting_cash=1_000_000.0)
    result = engine.run()

    expected_notional = result.trade_log["notional"].sum()
    expected_turnover = expected_notional / result.equity_curve["equity"].mean()
    assert result.total_notional == pytest.approx(expected_notional)
    assert result.turnover == pytest.approx(expected_turnover)


def test_order_before_any_reference_price_raises():
    events = _events()

    def strategy(ctx):
        return [Order(asset="NEVER-SEEN", side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]

    engine = Engine(events, strategy, zero_cost_model)
    with pytest.raises(ValueError, match="no reference price"):
        engine.run()


def test_order_with_string_side_fills_correctly_through_the_engine():
    """D-069 regression: an Order built with side="buy" (a plain string, not
    Side.BUY) used to construct cleanly and only blow up deep inside
    Engine._execute with `'str' object has no attribute 'sign'`. Now the
    coercion happens at Order construction, so the string works end-to-end."""
    events = _events()
    cost_model = FixedCostModel(bps_expected=10.0, bps_std=0.0)
    fired = {"done": False}

    def strategy(ctx):
        if not fired["done"] and ASSET in ctx.mid_prices:
            fired["done"] = True
            return [Order(asset=ASSET, side="buy", size=1.0, known_ts=ctx.known_ts)]
        return []

    result = Engine(events, strategy, cost_model).run()
    [row] = result.trade_log.to_dict("records")
    assert row["side"] == "buy"
    assert row["price"] > row["ref_price"]  # buy pays up, same as Side.BUY would


def test_engine_rejects_out_of_order_known_ts():
    events = _events()
    # Consecutive rows of one book tick can share known_ts (same timestamp
    # group), so a naive adjacent swap might not violate the guard's strict
    # `<`. Pick two events with genuinely distinct known_ts and swap those.
    distinct = sorted({e.known_ts for e in events})
    assert len(distinct) >= 2
    first_idx = next(i for i, e in enumerate(events) if e.known_ts == distinct[0])
    second_idx = next(i for i, e in enumerate(events) if e.known_ts == distinct[1])
    shuffled = list(events)
    shuffled[first_idx], shuffled[second_idx] = shuffled[second_idx], shuffled[first_idx]

    engine = Engine(shuffled, strategy=lambda ctx: [], cost_model=zero_cost_model)
    with pytest.raises(ValueError, match="known_ts"):
        engine.run()
