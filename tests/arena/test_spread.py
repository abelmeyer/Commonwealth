"""The fill-assumption spread: the metric this track exists to produce."""
import math

import pytest

from arena.engine import Engine
from arena.fills import QueueFillModel, TouchFillModel
from arena.latency import LatencyModel
from arena.orders import Order, OrderType, Side
from arena.results import RunResult
from arena.spread import fill_assumption_spread, run_fill_spread
from tests.arena.books import ASSET, flat_book, stream, submit_once, t
from tests.arena.fakes import zero_cost_model


def _round_trip_strategy(entry=100.0, size=5.0):
    """Buy passively at 100.0, then sell passively at 101.0.

    A round trip rather than a single order so the two runs differ in P&L,
    not merely in fill count — the spread is a P&L statement.
    """

    def factory():
        state = {"bought": False, "sold": False}

        def strategy(ctx):
            if ctx.mid_prices.get(ASSET) is None:
                return []
            if not state["bought"]:
                state["bought"] = True
                return [
                    Order(
                        asset=ASSET,
                        side=Side.BUY,
                        size=size,
                        known_ts=ctx.known_ts,
                        order_type=OrderType.LIMIT,
                        limit_price=entry,
                    )
                ]
            if not state["sold"] and ctx.portfolio.position(ASSET).qty > 0:
                state["sold"] = True
                return [
                    Order(
                        asset=ASSET,
                        side=Side.SELL,
                        size=size,
                        known_ts=ctx.known_ts,
                        order_type=OrderType.LIMIT,
                        limit_price=101.0,
                    )
                ]
            return []

        return strategy

    return factory


DEEP_QUEUE = stream(
    # 200 units resting at both touches; our 5-unit orders are far back.
    book_ticks=[flat_book(0, bid_size=200.0, ask_size=200.0), flat_book(4, bid_size=200.0)],
    trades=[(1, "sell", 100.0, 10.0), (2, "buy", 101.0, 10.0), (3, "sell", 100.0, 10.0)],
)


def test_the_spread_is_wide_when_the_queue_is_deep_and_the_prints_are_small():
    """The naive model round-trips and books a profit. The queue model never
    reaches the front of a 200-deep level on 10-unit prints and does not
    trade at all. Every dollar of the naive P&L is the fill assumption."""
    spread = run_fill_spread(DEEP_QUEUE, _round_trip_strategy(), zero_cost_model)

    assert spread.pnl_optimistic > 0
    assert spread.pnl_conservative == 0
    assert spread.pnl_spread == pytest.approx(spread.pnl_optimistic)
    assert spread.pnl_retained == pytest.approx(0.0)
    assert spread.fill_rate_optimistic > spread.fill_rate_conservative
    assert spread.conservative.unfilled_orders >= 1


def test_the_spread_closes_when_the_prints_dwarf_the_queue():
    """Same strategy, same prices — but the trades are large enough to clear
    the level. Both models fill, the interval collapses, and the strategy's
    result is robust to the fill assumption. This is the reading that makes
    the metric useful: a narrow spread is information, not a null result."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=2.0, ask_size=2.0), flat_book(4, bid_size=2.0)],
        trades=[(1, "sell", 100.0, 500.0), (2, "buy", 101.0, 500.0)],
    )
    spread = run_fill_spread(events, _round_trip_strategy(), zero_cost_model)

    assert spread.pnl_optimistic == pytest.approx(spread.pnl_conservative)
    assert spread.pnl_spread == pytest.approx(0.0)
    assert spread.pnl_retained == pytest.approx(1.0)
    assert spread.fill_rate_spread == pytest.approx(0.0)


def test_latency_applies_identically_to_both_runs():
    """The interval must isolate the queue. If latency were applied to only
    one side, the spread would be a latency measurement wearing a queue
    model's name — so both runs must put the same order at the venue at the
    same moment, and only then disagree about what happens to it."""
    events = stream(
        # Shallow level, big print: both models fill, so both trade logs
        # exist and their arrival times can be compared directly.
        book_ticks=[flat_book(0, bid_size=1.0), flat_book(3, bid_size=1.0)],
        trades=[(2, "sell", 100.0, 500.0)],
    )
    factory = lambda: submit_once(  # noqa: E731 - one-liner factory, by design
        lambda ctx: Order(
            asset=ASSET,
            side=Side.BUY,
            size=5.0,
            known_ts=ctx.known_ts,
            order_type=OrderType.LIMIT,
            limit_price=100.0,
        )
    )
    latency = LatencyModel.from_millis(feed_ms=400, order_ms=600)
    spread = run_fill_spread(events, factory, zero_cost_model, latency=latency)

    arrivals = {
        spread.optimistic.trade_log.iloc[0]["arrival_ts"],
        spread.conservative.trade_log.iloc[0]["arrival_ts"],
    }
    assert len(arrivals) == 1
    assert arrivals.pop() == t(1.0)  # decided at t=0, 400ms + 600ms in flight


def test_cancel_ahead_fraction_moves_the_conservative_bound_only():
    """Relaxing the cancellation assumption can only help the conservative
    run — the optimistic bound has no queue to relax."""
    strict = run_fill_spread(DEEP_QUEUE, _round_trip_strategy(), zero_cost_model)
    lenient = run_fill_spread(
        DEEP_QUEUE, _round_trip_strategy(), zero_cost_model, cancel_ahead_fraction=1.0
    )
    assert strict.pnl_optimistic == pytest.approx(lenient.pnl_optimistic)
    assert lenient.pnl_spread <= strict.pnl_spread


def test_each_run_gets_a_fresh_strategy_instance():
    """Stateful strategies (every reference strategy carries a trailing
    window) must not carry the first run's history into the second."""
    built = []

    def factory():
        state = {"fired": False}
        built.append(state)

        def strategy(ctx):
            return []

        return strategy

    run_fill_spread(DEEP_QUEUE, factory, zero_cost_model)
    assert len(built) == 2
    assert built[0] is not built[1]


def test_pairing_runs_with_different_starting_capital_is_rejected():
    a = RunResult.build(equity_curve=[], fills=[], starting_cash=1_000.0)
    b = RunResult.build(equity_curve=[], fills=[], starting_cash=2_000.0)
    with pytest.raises(ValueError, match="same capital"):
        fill_assumption_spread(a, b)


def test_pnl_retained_is_none_rather_than_zero_when_there_was_no_pnl_to_retain():
    """A strategy that made nothing optimistically has not "lost 100% to
    fills" — the ratio is undefined, and reporting 0.0 would read as a
    catastrophic result on a run that simply did nothing."""
    events = stream(book_ticks=[flat_book(0), flat_book(1)])
    spread = run_fill_spread(events, lambda: (lambda ctx: []), zero_cost_model)
    assert spread.pnl_optimistic == 0
    assert spread.pnl_retained is None
    assert math.isnan(spread.as_dict()["pnl_retained"])


def test_as_dict_is_flat_and_numeric_for_mlflow():
    spread = run_fill_spread(DEEP_QUEUE, _round_trip_strategy(), zero_cost_model)
    metrics = spread.as_dict()
    assert set(metrics) >= {"pnl_spread", "fill_rate_spread", "notional_spread"}
    assert all(isinstance(v, float) for v in metrics.values())


def test_summary_names_both_bounds():
    spread = run_fill_spread(DEEP_QUEUE, _round_trip_strategy(), zero_cost_model)
    text = spread.summary()
    assert "optimistic" in text and "queue model" in text


def test_hand_paired_runs_reach_the_same_spread_as_the_convenience_runner():
    """``run_fill_spread`` is a convenience, not a separate code path — a
    caller wiring the two engines itself must land on the same numbers."""
    factory = _round_trip_strategy()
    optimistic = Engine(
        DEEP_QUEUE, factory(), zero_cost_model, fill_model=TouchFillModel()
    ).run()
    conservative = Engine(
        DEEP_QUEUE, factory(), zero_cost_model, fill_model=QueueFillModel()
    ).run()
    manual = fill_assumption_spread(optimistic, conservative)
    auto = run_fill_spread(DEEP_QUEUE, factory, zero_cost_model)
    assert manual.pnl_spread == pytest.approx(auto.pnl_spread)
    assert manual.fill_rate_spread == pytest.approx(auto.fill_rate_spread)
