"""Fill models on hand-built books, with every expected fill computed by hand.

The point of this file is that no assertion below is read off the
implementation. Each test states a book, states the trades, and states the
fill that follows from the queue arithmetic in the docstring of
``arena.fills`` — so if the implementation changes its mind about queue
position, these fail rather than quietly agreeing with it.

The load-bearing test is ``test_naive_model_fills_what_the_queue_model_
correctly_refuses``: one order, one trade, two models, opposite answers.
Everything else establishes that the two models are otherwise identical, so
that a spread between them can only mean the queue.
"""
import pandas as pd
import pytest

from arena.engine import Engine
from arena.fills import ImmediateFillModel, QueueFillModel, TouchFillModel
from arena.latency import LatencyModel
from arena.orders import Order, OrderType, Side
from tests.arena.books import ASSET, flat_book, stream, submit_once, t
from tests.arena.fakes import zero_cost_model


def limit_buy(price=100.0, size=5.0, **kw):
    def make(ctx):
        return Order(
            asset=ASSET,
            side=Side.BUY,
            size=size,
            known_ts=ctx.known_ts,
            order_type=OrderType.LIMIT,
            limit_price=price,
            **kw,
        )

    return make


def limit_sell(price=101.0, size=5.0, **kw):
    def make(ctx):
        return Order(
            asset=ASSET,
            side=Side.SELL,
            size=size,
            known_ts=ctx.known_ts,
            order_type=OrderType.LIMIT,
            limit_price=price,
            **kw,
        )

    return make


def run_engine(events, strategy, fill_model, cost_model=zero_cost_model, cash=1_000_000.0):
    """Return (result, engine) — the engine so a test can inspect open orders."""
    engine = Engine(
        events, strategy, cost_model, starting_cash=cash, fill_model=fill_model
    )
    return engine.run(), engine


def run(events, strategy, fill_model, cost_model=zero_cost_model, cash=1_000_000.0):
    return run_engine(events, strategy, fill_model, cost_model, cash)[0]


# --- the headline case -------------------------------------------------------


def test_naive_model_fills_what_the_queue_model_correctly_refuses():
    """50 units are resting at 100.0 when our 5-unit bid joins, so we are 51st
    through 55th in line. A single 10-unit sell then trades at 100.0.

    Naive: the price traded at my limit, so I traded. Fill 5.
    Queue:  10 units arrived, 50 were in front of me. queue_ahead 50 -> 40,
            nothing reaches me. Fill 0.

    This is the entire thesis of the track in one assertion: the two models
    are given identical books, identical trades and an identical order, and
    they disagree about whether the strategy has a position.
    """
    events = stream(
        book_ticks=[flat_book(0, bid_size=50.0), flat_book(2, bid_size=40.0)],
        trades=[(1, "sell", 100.0, 10.0)],
    )
    strategy = submit_once(limit_buy(price=100.0, size=5.0))

    naive = run(events, strategy, TouchFillModel())
    strategy = submit_once(limit_buy(price=100.0, size=5.0))
    queue, engine = run_engine(events, strategy, QueueFillModel())

    assert len(naive.trade_log) == 1
    assert naive.trade_log.iloc[0]["size"] == pytest.approx(5.0)
    assert naive.filled_orders == 1

    assert queue.trade_log.empty
    assert queue.unfilled_orders == 1
    assert queue.unfilled_size == pytest.approx(5.0)

    # And the queue model recorded WHY it refused, so the refusal is
    # auditable rather than a silent absence: 50 in front on arrival, 40
    # after the 10-unit sell.
    [still_working] = list(engine.fill_model.open_orders())
    assert still_working.queue_ahead_at_entry == pytest.approx(50.0)
    assert still_working.queue_ahead == pytest.approx(40.0)


# --- queue arithmetic --------------------------------------------------------


def test_queue_fills_only_the_volume_left_after_the_queue_is_exhausted():
    """50 ahead, then a 62-unit sell prints at our price. 50 clears the queue,
    12 is left, our order is 5 — we fill all 5 and nothing remains."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=50.0)],
        trades=[(1, "sell", 100.0, 62.0)],
    )
    result = run(events, submit_once(limit_buy(size=5.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(5.0)
    assert row["price"] == pytest.approx(100.0)
    assert row["remaining_after"] == pytest.approx(0.0)
    assert row["queue_ahead_at_entry"] == pytest.approx(50.0)


def test_queue_partial_fill_leaves_the_remainder_working():
    """50 ahead, a 53-unit sell: 50 clears the queue, 3 reaches us, our order
    is 5 — fill 3, leave 2 working."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=50.0)],
        trades=[(1, "sell", 100.0, 53.0)],
    )
    result = run(events, submit_once(limit_buy(size=5.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(3.0)
    assert row["remaining_after"] == pytest.approx(2.0)
    assert result.filled_orders == 1
    assert result.unfilled_orders == 1  # still working: partial is not done
    assert result.unfilled_size == pytest.approx(2.0)


def test_queue_drains_across_several_trades():
    """30 ahead; sells of 10, 10, 15 at our price. The first two leave the
    queue at 10; the third clears it with 5 to spare, filling 5 of our 8."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=30.0)],
        trades=[
            (1, "sell", 100.0, 10.0),
            (2, "sell", 100.0, 10.0),
            (3, "sell", 100.0, 15.0),
        ],
    )
    result = run(events, submit_once(limit_buy(size=8.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(5.0)
    assert row["known_ts"] == t(3)
    assert row["remaining_after"] == pytest.approx(3.0)


def test_a_trade_through_our_price_fills_us_in_full():
    """Price-time priority: a sell printing at 99.5 had to clear the 100.0
    bids first, so our order is gone regardless of how deep the queue was."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=10_000.0)],
        trades=[(1, "sell", 99.5, 1.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(5.0)
    assert row["price"] == pytest.approx(100.0)


def test_a_trade_above_our_bid_does_nothing():
    events = stream(
        book_ticks=[flat_book(0, bid_size=1.0)],
        trades=[(1, "buy", 101.0, 500.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel())
    assert result.trade_log.empty


def test_a_buy_taker_at_our_bid_price_does_not_consume_our_bid():
    """Only taker sells hit bids. A buy printing at 100.0 lifted an offer
    there; it did not eat the queue our bid is sitting in."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=2.0)],
        trades=[(1, "buy", 100.0, 500.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel())
    assert result.trade_log.empty


def test_sell_side_queue_mirrors_the_buy_side():
    """40 ahead at 101.0; a 45-unit buy prints there. 40 clears the queue,
    5 reaches our 5-unit offer — filled exactly, at 101.0."""
    events = stream(
        book_ticks=[flat_book(0, ask_size=40.0)],
        trades=[(1, "buy", 101.0, 45.0)],
    )
    result = run(events, submit_once(limit_sell(price=101.0, size=5.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["side"] == "sell"
    assert row["size"] == pytest.approx(5.0)
    assert row["price"] == pytest.approx(101.0)


def test_a_bid_below_the_book_starts_at_the_front_of_an_empty_level():
    """Nothing is quoted at 98.0, so nobody is in front of us there — the
    first sell that reaches 98.0 fills us."""
    events = stream(
        book_ticks=[flat_book(0)],
        trades=[(1, "sell", 98.0, 3.0)],
    )
    result = run(events, submit_once(limit_buy(price=98.0, size=2.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(2.0)
    assert row["queue_ahead_at_entry"] == pytest.approx(0.0)


def test_our_own_orders_queue_behind_each_other_at_the_same_level():
    """Two 4-unit bids at 100.0 behind 10 visible units. A 16-unit sell
    clears the 10 and delivers 6: the first order fills all 4, the second
    fills the remaining 2.

    Our own resting size is never in the recorded feed, so the second order
    has to be told about the first. Without that, both would see a queue of
    10, both would take 6, and the pair would fill 8 units off a print that
    could only fill 6 — a strategy quoting one level repeatedly would
    manufacture free fills."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=10.0)],
        trades=[(1, "sell", 100.0, 16.0)],
    )
    # Both orders go out on the same event, so both are resting when the
    # print arrives — an order submitted after a trade cannot fill from it.
    result = run(
        events,
        submit_once(lambda ctx: limit_buy(price=100.0, size=4.0)(ctx), n=2),
        QueueFillModel(),
    )
    rows = result.trade_log.to_dict("records")
    assert [r["size"] for r in rows] == [pytest.approx(4.0), pytest.approx(2.0)]
    assert [r["queue_ahead_at_entry"] for r in rows] == [
        pytest.approx(10.0),
        pytest.approx(14.0),
    ]


# --- cancellations -----------------------------------------------------------


def _cancellation_events():
    """50 resting at 100.0; the level shrinks to 20 with no trades in between
    (30 units of pure cancellation); then a 25-unit sell prints at 100.0."""
    return stream(
        book_ticks=[flat_book(0, bid_size=50.0), flat_book(1, bid_size=20.0)],
        trades=[(2, "sell", 100.0, 25.0)],
    )


def test_default_assumes_every_cancellation_was_behind_us_and_does_not_fill():
    """Default cancel_ahead_fraction=0: the 30 cancelled units are assumed to
    have been behind us, so the queue is still 50. The 25-unit sell takes it
    to 25 and nothing reaches us."""
    result = run(
        _cancellation_events(),
        submit_once(limit_buy(price=100.0, size=5.0)),
        QueueFillModel(),
    )
    assert result.trade_log.empty


def test_crediting_every_cancellation_as_ahead_of_us_does_fill():
    """cancel_ahead_fraction=1.0: the 30 cancels were all in front, so the
    queue is 20. The 25-unit sell clears it with 5 to spare — exactly our
    size. Same book, same trade, opposite outcome: the assumption is the
    whole difference, which is why it is a named parameter and not a
    constant buried in the matching loop."""
    result = run(
        _cancellation_events(),
        submit_once(limit_buy(price=100.0, size=5.0)),
        QueueFillModel(cancel_ahead_fraction=1.0),
    )
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(5.0)


def test_half_credit_advances_the_queue_by_half_the_cancellation():
    """cancel_ahead_fraction=0.5 on 30 cancelled units credits 15: queue
    50 -> 35. The 25-unit sell leaves 10 ahead of us, still no fill."""
    result = run(
        _cancellation_events(),
        submit_once(limit_buy(price=100.0, size=5.0)),
        QueueFillModel(cancel_ahead_fraction=0.5),
    )
    assert result.trade_log.empty


def test_a_decrease_explained_by_trades_is_not_counted_as_a_cancellation():
    """The level goes 50 -> 40 across a tick in which 10 units traded at that
    price. Nothing was cancelled, so even full cancellation credit must not
    advance the queue past what the trade itself did (50 -> 40). A second
    35-unit sell then leaves 5 ahead — no fill. If the trade were
    double-counted as a cancel the queue would be 30 and we would fill."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=50.0), flat_book(2, bid_size=40.0)],
        trades=[(1, "sell", 100.0, 10.0), (3, "sell", 100.0, 35.0)],
    )
    result = run(
        events,
        submit_once(limit_buy(price=100.0, size=5.0)),
        QueueFillModel(cancel_ahead_fraction=1.0),
    )
    assert result.trade_log.empty


def test_cancel_ahead_fraction_is_validated():
    with pytest.raises(ValueError, match="cancel_ahead_fraction"):
        QueueFillModel(cancel_ahead_fraction=1.5)
    with pytest.raises(ValueError, match="cancel_ahead_fraction"):
        QueueFillModel(cancel_ahead_fraction=-0.1)


def test_the_queue_is_never_silently_clamped_to_the_visible_size():
    """The level collapses from 500 to 1 with no trades. Under the strict
    default our position is unchanged at 500 even though only 1 unit is
    visible — clamping the queue to the visible size here would be
    cancel_ahead_fraction=1.0 applied without being asked for. A 400-unit
    sell then still does not reach us."""
    events = stream(
        book_ticks=[flat_book(0, bid_size=500.0), flat_book(1, bid_size=1.0)],
        trades=[(2, "sell", 100.0, 400.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel())
    assert result.trade_log.empty


# --- latency -----------------------------------------------------------------


def test_latency_delays_arrival_so_an_earlier_trade_cannot_fill_the_order():
    """The order is decided on the t=0 book; feed 300ms + order 200ms puts it
    at the venue at t=0.5s. The trade at t=0.2s therefore cannot fill it, and
    the identical trade at t=1s can. Without the latency model both fill."""
    events = stream(
        book_ticks=[flat_book(0, bid=99.0)],
        trades=[(0.2, "sell", 99.0, 1.0), (1.0, "sell", 99.0, 1.0)],
    )
    latency = LatencyModel.from_millis(feed_ms=300, order_ms=200)
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel(latency))
    [row] = result.trade_log.to_dict("records")
    assert row["known_ts"] == t(1.0)
    assert row["arrival_ts"] == t(0.5)

    instant = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel())
    assert instant.trade_log.iloc[0]["known_ts"] == t(0.2)


def test_feed_and_order_latency_are_separate_but_additive():
    """Same round trip, different split: both land at t=0.5s. They are
    configured apart because the remedies differ, not because the arrival
    arithmetic does."""
    a = LatencyModel.from_millis(feed_ms=500, order_ms=0)
    b = LatencyModel.from_millis(feed_ms=0, order_ms=500)
    c = LatencyModel.from_millis(feed_ms=250, order_ms=250)
    assert a.round_trip == b.round_trip == c.round_trip == pd.Timedelta(milliseconds=500)
    assert a.feed != b.feed
    assert a.arrival_ts(t(0)) == t(0.5)


def test_negative_latency_is_rejected():
    with pytest.raises(ValueError, match="must be >= 0"):
        LatencyModel(feed=pd.Timedelta(milliseconds=-1))


def test_the_queue_is_read_from_the_book_at_arrival_not_at_decision():
    """The strategy decides on the t=0 book, where 5 units rest at 100.0. By
    the time the order lands (t=1.5s) the level has grown to 200. It joins
    behind 200, not behind 5 — so a 100-unit sell does not reach it. Under
    the decision-time book it would have filled."""
    events = stream(
        book_ticks=[
            flat_book(0, bid_size=5.0),
            flat_book(1, bid_size=200.0),
            flat_book(2, bid_size=200.0),
        ],
        trades=[(3, "sell", 100.0, 100.0)],
    )
    latency = LatencyModel.from_millis(order_ms=1500)
    result = run(events, submit_once(limit_buy(price=100.0, size=5.0)), QueueFillModel(latency))
    assert result.trade_log.empty


def test_an_order_that_never_arrives_before_the_stream_ends_is_counted_unfilled():
    events = stream(book_ticks=[flat_book(0), flat_book(1)])
    latency = LatencyModel.from_millis(order_ms=60_000)
    result = run(events, submit_once(limit_buy()), QueueFillModel(latency))
    assert result.submitted_orders == 1
    assert result.unfilled_orders == 1
    assert result.fill_rate == 0.0


def test_market_orders_are_delayed_but_still_take_liquidity_on_arrival():
    events = stream(
        book_ticks=[flat_book(0), flat_book(1), flat_book(2)],
    )

    def market(ctx):
        return Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)

    latency = LatencyModel.from_millis(feed_ms=500, order_ms=500)
    result = run(events, submit_once(market), QueueFillModel(latency))
    [row] = result.trade_log.to_dict("records")
    assert row["order_type"] == "market"
    assert row["arrival_ts"] == t(1.0)
    assert row["known_ts"] == t(1.0)  # filled by the first event at/after arrival
    assert row["queue_ahead_at_entry"] is None or pd.isna(row["queue_ahead_at_entry"])


# --- marketable limits and market orders -------------------------------------


def test_a_limit_priced_through_the_far_touch_crosses_immediately():
    """A bid at 102.0 against a 101.0 offer is not passive — it crosses on
    arrival rather than joining a queue that, by construction, it is not in.

    Submitted at t=1 rather than t=0 because marketability is judged against
    the committed touch, and the t=0 tick is still open while the strategy
    is being called on it (``arena.book``)."""
    events = stream(book_ticks=[flat_book(0), flat_book(1), flat_book(2)])
    result = run(
        events,
        submit_once(limit_buy(price=102.0, size=1.0), after=t(1)),
        QueueFillModel(),
    )
    [row] = result.trade_log.to_dict("records")
    assert row["price"] == pytest.approx(102.0)
    assert row["queue_ahead_at_entry"] == pytest.approx(0.0)


def test_market_orders_are_priced_by_the_cost_model_under_every_model():
    """The fill model decides whether you trade; the cost model decides what
    it costs. A market order goes through the cost model identically under
    all three, which is what keeps the spread a fill-assumption measurement
    rather than a cost comparison."""
    from tests.arena.fakes import FixedCostModel

    events = stream(book_ticks=[flat_book(0), flat_book(1), flat_book(2)])

    def market(ctx):
        return Order(asset=ASSET, side=Side.BUY, size=2.0, known_ts=ctx.known_ts)

    prices = []
    for model in (ImmediateFillModel(), TouchFillModel(), QueueFillModel()):
        result = run(events, submit_once(market), model, cost_model=FixedCostModel(20.0, 1.0))
        [row] = result.trade_log.to_dict("records")
        prices.append(row["price"])
        assert row["bps_expected"] == 20.0
    assert prices[0] == pytest.approx(prices[1]) == pytest.approx(prices[2])


# --- limit-fill pricing ------------------------------------------------------


def test_a_maker_run_over_by_a_trade_through_records_the_adverse_selection():
    """Our bid fills at its own 100.0, but the market printed 99.5 to get
    there — we bought 50bps above where it actually traded. bps_realized
    measures exactly that gap, which is the honest cost of a passive fill
    that only happened because the market was leaving. The cost model
    predicted zero here and is overruled by what occurred: that divergence
    is what ``bps_realized`` is for."""
    events = stream(
        book_ticks=[flat_book(0, bid=99.0)],
        trades=[(1, "sell", 99.5, 1.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=1.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["ref_price"] == pytest.approx(99.5)
    assert row["bps_expected"] == 0.0  # zero_cost_model's ex-ante estimate
    assert row["bps_realized"] == pytest.approx((100.0 - 99.5) / 99.5 * 1e4)
    assert row["cost_usd"] > 0


def test_the_sell_side_adverse_selection_has_the_same_sign():
    """Our offer at 101.0 is lifted while the market prints 101.5: we sold
    50bps below where it traded. Selling low and buying high are both
    positive costs — the convention does not flip with the side."""
    events = stream(
        book_ticks=[flat_book(0, ask=105.0)],
        trades=[(1, "buy", 101.5, 1.0)],
    )
    result = run(events, submit_once(limit_sell(price=101.0, size=1.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["ref_price"] == pytest.approx(101.5)
    assert row["bps_realized"] == pytest.approx((101.5 - 101.0) / 101.5 * 1e4)
    assert row["cost_usd"] > 0


def test_a_maker_filled_at_its_own_price_records_exactly_zero_slippage():
    """The clean case: the trade printed at our limit, so the fill price and
    the reference agree and the passive fill cost nothing. A model that
    charged spread-crossing bps to a maker would show a cost here."""
    events = stream(
        book_ticks=[flat_book(0, bid=99.0)],
        trades=[(1, "sell", 100.0, 4.0)],
    )
    result = run(events, submit_once(limit_buy(price=100.0, size=1.0)), QueueFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["price"] == pytest.approx(100.0)
    assert row["ref_price"] == pytest.approx(100.0)
    assert row["bps_realized"] == pytest.approx(0.0)
    assert row["cost_usd"] == pytest.approx(0.0)


# --- the immediate baseline is genuinely unchanged ---------------------------


def test_immediate_model_ignores_the_queue_entirely():
    """The legacy default. 10_000 units ahead, no trades at all — and it
    fills anyway, at submission. Keeping this behavior available (and
    default) is what makes every pre-Track-X Arena result still comparable."""
    events = stream(book_ticks=[flat_book(0, bid_size=10_000.0), flat_book(1)])
    result = run(events, submit_once(limit_buy(size=5.0)), ImmediateFillModel())
    [row] = result.trade_log.to_dict("records")
    assert row["size"] == pytest.approx(5.0)
    assert row["fill_model"] == "immediate"
    assert result.unfilled_orders == 0
    assert result.fill_rate == 1.0


def test_immediate_is_the_default_fill_model():
    events = stream(book_ticks=[flat_book(0), flat_book(1)])
    engine = Engine(events, submit_once(limit_buy()), zero_cost_model)
    assert isinstance(engine.fill_model, ImmediateFillModel)
    assert engine.run().fill_model == "immediate"


def test_immediate_model_still_raises_on_an_order_with_no_reference_price():
    events = stream(book_ticks=[flat_book(0), flat_book(1)])

    def strategy(ctx):
        return [Order(asset="NEVER-SEEN", side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]

    with pytest.raises(ValueError, match="no reference price"):
        run(events, strategy, ImmediateFillModel())


# --- the two bounds agree where they should ----------------------------------


def test_the_two_models_agree_when_nothing_is_ahead_in_the_queue():
    """An empty level means queue_ahead is 0, and then the conservative model
    IS the optimistic one. A spread that did not close here would mean the
    two models differ in something other than the queue."""
    events = stream(
        book_ticks=[flat_book(0, bid=99.0)],
        trades=[(1, "sell", 100.0, 50.0)],
    )
    naive = run(events, submit_once(limit_buy(size=5.0)), TouchFillModel())
    queue = run(events, submit_once(limit_buy(size=5.0)), QueueFillModel())
    assert naive.ending_equity == pytest.approx(queue.ending_equity)
    assert len(naive.trade_log) == len(queue.trade_log) == 1


def test_the_naive_model_does_not_ration_by_the_printed_size():
    """It is the upper bound, so it fills the whole order on a touch even
    when only a sliver traded. The queue model fills at most what printed."""
    events = stream(
        book_ticks=[flat_book(0, bid=99.0)],
        trades=[(1, "sell", 100.0, 0.25)],
    )
    naive = run(events, submit_once(limit_buy(size=5.0)), TouchFillModel())
    queue = run(events, submit_once(limit_buy(size=5.0)), QueueFillModel())
    assert naive.trade_log.iloc[0]["size"] == pytest.approx(5.0)
    assert queue.trade_log.iloc[0]["size"] == pytest.approx(0.25)


# --- a property of the synthetic generator, recorded so it is not mistaken
# --- for a broken model ------------------------------------------------------


def test_the_queue_never_binds_on_the_synthetic_generator_and_that_is_the_data():
    """On ``tools.synth_market_data`` output the two models agree exactly,
    and the reason is the fixture, not the model.

    The generator walks the book mid and the trade price as two INDEPENDENT
    random walks, so they drift apart and the print is almost always outside
    the current book rather than at its touch. Every fill is therefore a
    trade-through, which both models fill in full by construction — even
    though the queue is real (several units sit in front of a half-unit
    order).

    Recorded as a test because the alternative is a future session running
    the spread on generated data, seeing 0.00, and concluding the queue
    model does nothing. It does; this data cannot show it. Real recorded
    books — where trades cluster at the touch — are where the queue binds,
    and the hand-built fixtures above are where it is verified.
    """
    from cornucopia.recorder import schemas as S
    from arena.events import build_event_stream
    from tools import synth_market_data as M

    asset = M.DEFAULT_SYMBOL
    events = build_event_stream(
        {
            S.CHANNEL_BOOK: M.generate_book(periods=400, seed=11),
            S.CHANNEL_TRADES: M.generate_trades(periods=400, seed=11),
        }
    )

    class JoinTheBid:
        def __init__(self):
            self.n = 0

        def __call__(self, ctx):
            self.n += 1
            bid = ctx.book.best_bid(asset)
            if bid is None or self.n % 40:
                return []
            return [
                Order(
                    asset=asset,
                    side=Side.BUY,
                    size=0.5,
                    known_ts=ctx.known_ts,
                    order_type=OrderType.LIMIT,
                    limit_price=bid,
                )
            ]

    queue = run(events, JoinTheBid(), QueueFillModel())
    naive = run(events, JoinTheBid(), TouchFillModel())

    assert not queue.trade_log.empty
    # The queue is genuinely non-trivial — this is not "queue_ahead was 0".
    assert queue.trade_log["queue_ahead_at_entry"].mean() > 1.0
    # And yet every fill is a trade-through: the fill price differs from the
    # reference (the print), which only happens when the market went past us.
    through = (queue.trade_log["price"] - queue.trade_log["ref_price"]).abs() > 1e-9
    assert through.all()
    assert queue.ending_equity == pytest.approx(naive.ending_equity)
