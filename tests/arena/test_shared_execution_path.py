"""SPEC §6: ONE implementation, shared by the Arena and by live execution.

The constraint is easy to state and easy to violate by accident — a fill
model grows one convenience that only a backtest can supply (an events
dataframe, a peek at the run's end, a reference to the Engine) and from then
on live execution needs its own copy. Two copies of a fill model means the
backtest's fill assumption is never the one that gets reconciled against
reality, which is the failure D-095 opened this track to prevent.

So this file drives the fill models the way a live order router would: a
loop that receives one event at a time and holds nothing else. If it can
reproduce the Engine's fills exactly, the models are genuinely shared code.
If someone later reaches into the backtest from inside ``arena.fills``, this
is what breaks.
"""
import pytest

from arena.book import BookTracker
from arena.engine import Engine
from arena.fills import ExecutionContext, QueueFillModel, TouchFillModel
from arena.latency import LatencyModel
from arena.orders import Order, OrderType, Side
from arena.pricing import MidPriceTracker
from tests.arena.books import ASSET, flat_book, stream, submit_once
from tests.arena.fakes import zero_cost_model

EVENTS = stream(
    book_ticks=[
        flat_book(0, bid_size=20.0),
        flat_book(2, bid_size=12.0),
        flat_book(5, bid_size=5.0),
    ],
    trades=[
        (1, "sell", 100.0, 8.0),
        (3, "sell", 100.0, 6.0),
        (4, "sell", 100.0, 30.0),
    ],
)


def _limit_buy(ctx):
    return Order(
        asset=ASSET,
        side=Side.BUY,
        size=4.0,
        known_ts=ctx.known_ts,
        order_type=OrderType.LIMIT,
        limit_price=100.0,
    )


def _drive_like_a_live_router(fill_model, order_at_first_price=True):
    """Consume the event stream with no backtest machinery whatsoever.

    This is deliberately written the way an execution service would be: a
    price feed, a book, a fill model, and a loop. No Engine, no Portfolio,
    no RunResult, no dataframe of the future.
    """
    prices = MidPriceTracker()
    book = BookTracker()
    ctx = ExecutionContext(prices=prices, book=book, cost_model=zero_cost_model)

    fills = []
    submitted = False
    for event in EVENTS:
        update = book.observe(event)
        prices.observe(event)
        fills.extend(fill_model.on_event(event, update, ctx))

        if not submitted and prices.price(ASSET) is not None:
            submitted = True

            class _Ctx:  # the one field the order factory reads
                known_ts = event.known_ts

            fills.extend(fill_model.submit(_limit_buy(_Ctx), ctx, event.known_ts))
    return fills


def _engine_fills(fill_model):
    engine = Engine(
        EVENTS, submit_once(_limit_buy), zero_cost_model, fill_model=fill_model
    )
    engine.run()
    return engine._fills


def _comparable(fills):
    return [(f.known_ts, f.size, f.price, f.queue_ahead_at_entry) for f in fills]


@pytest.mark.parametrize(
    "model_factory",
    [lambda: QueueFillModel(), lambda: TouchFillModel()],
    ids=["queue", "touch"],
)
def test_a_bare_event_loop_reproduces_the_engine_fills_exactly(model_factory):
    assert _comparable(_drive_like_a_live_router(model_factory())) == _comparable(
        _engine_fills(model_factory())
    )


def test_the_shared_path_also_holds_under_latency():
    latency = LatencyModel.from_millis(feed_ms=500, order_ms=500)
    assert _comparable(
        _drive_like_a_live_router(QueueFillModel(latency=latency))
    ) == _comparable(_engine_fills(QueueFillModel(latency=latency)))


def test_the_queue_model_produces_a_real_multi_fill_lifecycle_here():
    """Guards the tests above from passing vacuously: if the fixture stopped
    producing fills, "identical" would be trivially true of two empty lists.

    Hand-computed: 20 rest at 100.0 when our 4-unit bid joins. The 8-unit
    sell at t=1 leaves 12 ahead; the 6-unit sell at t=3 leaves 6; the
    30-unit sell at t=4 clears the remaining 6 and delivers 24, filling all
    4 of ours at 100.0.
    """
    fills = _drive_like_a_live_router(QueueFillModel())
    assert len(fills) == 1
    assert fills[0].size == pytest.approx(4.0)
    assert fills[0].price == pytest.approx(100.0)
    assert fills[0].queue_ahead_at_entry == pytest.approx(20.0)


def test_the_execution_modules_do_not_import_the_backtest_loop():
    """A static counterpart to the behavioral tests: the shared modules must
    not reach for the Engine or the run-result aggregation, which are Arena
    concerns a live router has no equivalent of.
    """
    import arena.book
    import arena.fills
    import arena.latency

    forbidden = {"arena.engine", "arena.results", "arena.portfolio", "tools.synth_market_data"}
    for module in (arena.fills, arena.book, arena.latency):
        source = open(module.__file__).read()
        for name in forbidden:
            assert f"import {name}" not in source and f"from {name}" not in source, (
                f"{module.__name__} imports {name} — the fill models must stay "
                "usable by live execution, which has no Engine"
            )
