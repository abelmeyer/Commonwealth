"""Recorder gaps: detection, and what the Engine does about them (D-122 defect 1).

The defect these pin: the Engine used to mark equity at the next event
whatever the wall-clock distance to it, so a position held across a recorder
blackout was credited with the entire move across it. On ``fixtures/real/``
that was the dominant term in the result. The tests below are built so that
the leak is *computable by hand* — one unit, two prices, one blackout — and
then assert the Engine refuses exactly that number and no more.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.book import BookTracker
from arena.engine import Engine
from arena.events import build_event_stream
from arena.fills import QueueFillModel
from arena.gaps import (
    CHANNEL_GAP_TOLERANCE,
    INTERIOR,
    POLICY_FLATTEN,
    POLICY_IGNORE,
    POLICY_REFUSE,
    SLOW_CHANNEL_GAP_TOLERANCE,
    GapRefusedError,
    blind_time,
    channel_tolerance,
    find_stream_gaps,
)
from arena.orders import (
    ORIGIN_GAP_FLATTEN,
    ORIGIN_GAP_REENTER,
    ORIGIN_STRATEGY,
    Order,
    OrderType,
    Side,
)
from cornucopia.recorder import schemas as S

from tests.arena import books as B
from tests.arena.fakes import FixedCostModel, zero_cost_model


# ---------------------------------------------------------------------------
# The tolerances are the recorder's own, not a number invented here
# ---------------------------------------------------------------------------


def test_tolerances_match_the_qc_recorder_defaults():
    """``arena.gaps`` duplicates ``QCConfig``'s numbers; they must not drift.

    They are literals in ``arena.gaps`` rather than an import because
    ``QCConfig`` is env-loaded and an Arena run's gap classification must not
    depend on the operator's shell. This test is the price of that choice:
    the two copies are compared here, so a change to the recorder's own
    tolerance cannot silently leave the Arena judging blackouts by the old
    one.
    """
    config = pytest.importorskip("cornucopia.qc.config")
    defaults = config.QCConfig()
    assert CHANNEL_GAP_TOLERANCE[S.CHANNEL_BOOK] == pd.Timedelta(
        seconds=defaults.book_gap_seconds
    )
    assert CHANNEL_GAP_TOLERANCE[S.CHANNEL_TRADES] == pd.Timedelta(
        seconds=defaults.trades_gap_seconds
    )
    assert SLOW_CHANNEL_GAP_TOLERANCE == pd.Timedelta(seconds=defaults.slow_gap_seconds)
    assert channel_tolerance(S.CHANNEL_FUNDING) == SLOW_CHANNEL_GAP_TOLERANCE


def test_gap_kind_vocabulary_matches_the_qc_report():
    """D-103's words, reused rather than a second gap language invented."""
    report = pytest.importorskip("cornucopia.qc.report")
    qc_gap = report.Gap(start=B.t(0), end=B.t(10))
    assert qc_gap.kind == INTERIOR
    gaps = find_stream_gaps(
        build_event_stream({S.CHANNEL_TRADES: B.trade_frame(
            [(0, "buy", 100.0, 1.0), (5_000, "buy", 100.0, 1.0)]
        )})
    )
    assert [g.kind for g in gaps] == [INTERIOR]
    # Same interval, same reading of "how long was it": the two Gap types
    # are interchangeable to a reader, which is the point of reusing D-103's
    # shape instead of inventing a parallel one.
    assert gaps[0].seconds == report.Gap(start=gaps[0].start, end=gaps[0].end).seconds


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


def _trades_stream(seconds):
    frame = B.trade_frame([(s, "buy", 100.0 + i, 1.0) for i, s in enumerate(seconds)])
    return build_event_stream({S.CHANNEL_TRADES: frame})


def test_a_dense_stream_has_no_gaps():
    assert find_stream_gaps(_trades_stream([0, 1, 2, 3, 4])) == []


def test_a_quiet_tape_is_not_an_outage_on_a_trades_only_stream():
    """100 seconds of no prints is a quiet market, not a dead recorder.

    This is the whole reason the tolerance is per-channel: ``QCConfig``
    gives trades 900 s precisely because trade sparsity is market behaviour.
    A flat 60-second threshold over ``fixtures/real/`` invents 71 outages on
    SOL-USD that are nothing but a thin tape.
    """
    assert find_stream_gaps(_trades_stream([0, 100, 200])) == []


def test_a_long_silence_on_a_trades_only_stream_is_an_outage():
    gaps = find_stream_gaps(_trades_stream([0, 1_000, 1_001]))
    assert len(gaps) == 1
    assert gaps[0].start == B.t(0) and gaps[0].end == B.t(1_000)
    assert gaps[0].tolerance == CHANNEL_GAP_TOLERANCE[S.CHANNEL_TRADES]
    assert gaps[0].channels_in_force == (S.CHANNEL_TRADES,)
    assert blind_time(gaps) == pd.Timedelta(seconds=1_000)


def test_the_book_channel_tightens_the_tolerance_where_it_is_in_force():
    """The same 100-second silence, judged twice.

    With a live book bracketing it the silence breaches the 60 s book
    tolerance and is an outage; the previous test showed the identical
    silence is not one when only trades are in force. Getting this wrong in
    either direction is a real error on the committed fixture, whose book
    frames start ~1.2 days after its trades frames.
    """
    events = build_event_stream(
        {
            S.CHANNEL_TRADES: B.trade_frame(
                [(0, "buy", 100.0, 1.0), (100, "buy", 101.0, 1.0)]
            ),
            S.CHANNEL_BOOK: B.book_frame(
                [(0, [("bid", 99.0, 5.0), ("ask", 101.0, 5.0)]),
                 (100, [("bid", 99.0, 5.0), ("ask", 101.0, 5.0)])]
            ),
        }
    )
    gaps = find_stream_gaps(events)
    assert len(gaps) == 1
    assert gaps[0].tolerance == CHANNEL_GAP_TOLERANCE[S.CHANNEL_BOOK]
    assert set(gaps[0].channels_in_force) == {S.CHANNEL_BOOK, S.CHANNEL_TRADES}


def test_a_slow_channels_own_cadence_is_never_an_outage():
    """A funding stream is silent between settlements. That is not a blackout.

    Found the hard way: judging an 8-hourly funding cadence against the
    2-hour slow-channel tolerance declared a blackout at EVERY settlement and
    flattened the position each time — forced trades invented out of a
    channel working perfectly. Only ``CONTINUITY_CHANNELS`` can establish
    that the recorder stopped.
    """
    from tools.synth_market_data import generate_funding

    events = build_event_stream({S.CHANNEL_FUNDING: generate_funding(periods=6, seed=3)})
    assert len(events) == 6
    assert (events[-1].known_ts - events[0].known_ts) > SLOW_CHANNEL_GAP_TOLERANCE
    assert find_stream_gaps(events) == []

    result = Engine(events, lambda ctx: None, zero_cost_model,
                    gap_policy=POLICY_FLATTEN).run()
    report = result.gap_report
    assert not report.gap_detection_possible
    assert report.n_gaps == 0
    # …and it says "not assessed", not a reassuring "none".
    assert "NOT ASSESSED" in report.summary()


def test_a_stream_with_a_continuity_channel_reports_a_real_verdict():
    result = Engine(_trades_stream([0, 1, 2]), lambda ctx: None, zero_cost_model).run()
    assert result.gap_report.gap_detection_possible
    assert result.gap_report.continuity_channels == (S.CHANNEL_TRADES,)


def test_a_channel_that_has_not_started_yet_does_not_tighten_the_tolerance():
    """A book that begins AFTER a silence was not silent through it.

    The bracketing test, in the exact shape ``fixtures/real/`` presents:
    trades run from the start, the book only joins later, and the early
    quiet stretches must be judged by the trades tolerance alone.
    """
    events = build_event_stream(
        {
            S.CHANNEL_TRADES: B.trade_frame(
                [(0, "buy", 100.0, 1.0), (100, "buy", 101.0, 1.0), (200, "buy", 102.0, 1.0)]
            ),
            S.CHANNEL_BOOK: B.book_frame(
                [(200, [("bid", 99.0, 5.0), ("ask", 101.0, 5.0)])]
            ),
        }
    )
    assert find_stream_gaps(events) == []


# ---------------------------------------------------------------------------
# The Engine's answer to a gap
# ---------------------------------------------------------------------------

PRE_GAP_PRICE = 100.0
POST_GAP_PRICE = 110.0
GAP_SECONDS = 5_000


def _blackout_stream():
    """One unit bought at 100, a blackout, then the tape resumes at 110.

    Every number the tests below assert is worked out from these three
    literals rather than read back out of the implementation.
    """
    return build_event_stream(
        {
            S.CHANNEL_TRADES: B.trade_frame(
                [
                    (0, "buy", PRE_GAP_PRICE, 1.0),
                    (1, "buy", PRE_GAP_PRICE, 1.0),
                    (1 + GAP_SECONDS, "buy", POST_GAP_PRICE, 1.0),
                    (2 + GAP_SECONDS, "buy", POST_GAP_PRICE, 1.0),
                ]
            )
        }
    )


class _BuyOnceStrategy:
    """Buys one unit on the first event and never trades again."""

    def __init__(self, asset: str = B.ASSET) -> None:
        self.asset = asset
        self.done = False

    def __call__(self, ctx):
        if self.done:
            return None
        self.done = True
        return [
            Order(asset=self.asset, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)
        ]


def _run(policy, *, cost_model=None, fill_model=None):
    events = _blackout_stream()
    engine = Engine(
        events,
        _BuyOnceStrategy(),
        cost_model if cost_model is not None else zero_cost_model,
        starting_cash=1_000.0,
        gap_policy=policy,
        fill_model=fill_model,
    )
    return engine.run()


def test_ignore_reproduces_the_leak_it_is_kept_to_reproduce():
    """The pre-D-122 behaviour, still available and still wrong.

    One unit bought at 100 and marked at 110 across a blackout books +10 of
    P&L that no account could have realised — nobody exits a position on a
    dead feed. This is the number the default policy removes.
    """
    result = _run(POLICY_IGNORE)
    assert result.ending_equity - result.starting_cash == pytest.approx(10.0)
    assert result.gap_report.n_gaps == 1
    assert result.gap_report.flattened_legs == 0
    # Even doing nothing about it, the run says so.
    assert result.gap_report.blind_time == pd.Timedelta(seconds=GAP_SECONDS)


def test_flatten_removes_exactly_the_blackout_move_and_says_how_much():
    result = _run(POLICY_FLATTEN)
    report = result.gap_report

    assert result.ending_equity - result.starting_cash == pytest.approx(0.0)
    assert report.flattened_legs == 1
    assert report.reentered_legs == 1
    assert report.pending_reentries == 0
    assert report.blind_pnl_excluded_usd == pytest.approx(10.0)

    leg = report.legs[0]
    assert leg.asset == B.ASSET
    assert leg.qty == pytest.approx(1.0)
    assert leg.price_before == pytest.approx(PRE_GAP_PRICE)
    assert leg.price_after == pytest.approx(POST_GAP_PRICE)
    assert leg.gap.kind == INTERIOR


def test_the_excluded_pnl_is_exactly_the_difference_between_the_two_policies():
    """The invariant that makes the fix auditable rather than merely plausible.

    Measured the same way on the committed fixture: BTC-USD gross falls
    +1,785.30 -> +1,439.85 and the report says +345.45; ETH +29.14 ->
    +15.22 with +13.92; SOL +2.37 -> -0.86 with +3.23. Three symbols, three
    exact reconciliations.
    """
    ignored = _run(POLICY_IGNORE)
    flattened = _run(POLICY_FLATTEN)
    assert (
        ignored.ending_equity - flattened.ending_equity
        == pytest.approx(flattened.gap_report.blind_pnl_excluded_usd)
    )


def test_the_forced_trades_are_labelled_and_priced_like_any_other_taker_order():
    result = _run(POLICY_FLATTEN, cost_model=FixedCostModel(bps_expected=5.0))
    log = result.trade_log

    origins = list(log["origin"])
    assert origins == [ORIGIN_STRATEGY, ORIGIN_GAP_FLATTEN, ORIGIN_GAP_REENTER]
    forced = log[log["origin"] != ORIGIN_STRATEGY]
    assert (forced["bps_expected"] == 5.0).all()
    assert (forced["cost_usd"] > 0).all()
    assert result.gap_report.forced_cost_usd == pytest.approx(forced["cost_usd"].sum())
    # The strategy asked for one order and got one order. The Engine's own
    # crossings must not inflate what the strategy is credited with.
    assert result.submitted_orders == 1
    assert result.filled_orders == 1
    assert result.fill_rate == 1.0


def test_the_forced_crossings_cost_money():
    """Flattening is not a free undo — it pays the spread, twice.

    RULES §3 permits costs becoming more conservative freely, and two forced
    taker crossings is what a live system with a dead feed would actually
    have paid.
    """
    free = _run(POLICY_FLATTEN)
    charged = _run(POLICY_FLATTEN, cost_model=FixedCostModel(bps_expected=5.0))
    assert charged.ending_equity < free.ending_equity


def test_the_position_is_restored_so_the_strategy_intent_survives():
    """Flatten-and-re-enter, not flatten-and-abandon.

    A strategy that thinks it is long stays long: the Engine removes the
    blind P&L, not the exposure. Abandoning the position instead would make
    every post-gap decision a different decision, which is a larger and far
    less visible distortion than the one being fixed.
    """
    result = _run(POLICY_FLATTEN)
    assert result.trade_log["origin"].tolist().count(ORIGIN_GAP_REENTER) == 1
    signed = result.trade_log["size"] * result.trade_log["side"].map(
        {"buy": 1.0, "sell": -1.0}
    )
    assert signed.sum() == pytest.approx(1.0)


def test_refuse_rejects_a_gapped_stream_outright():
    with pytest.raises(GapRefusedError, match="recorder gap"):
        _run(POLICY_REFUSE)


def test_refuse_accepts_a_clean_stream():
    events = _trades_stream([0, 1, 2, 3])
    result = Engine(
        events, _BuyOnceStrategy(), zero_cost_model, gap_policy=POLICY_REFUSE
    ).run()
    assert result.gap_report.n_gaps == 0
    assert result.gap_report.summary() == "recorder gaps: none"


def test_every_policy_agrees_on_a_stream_with_no_gaps():
    """The fix must change nothing where there was nothing wrong.

    Confirmed at scale on the committed fixture too: over its longest
    gap-free stretch (11 h 27 m, 391 decisions) the flatten and ignore
    policies produce bit-identical equity curves and an identical
    lookahead ladder.
    """
    results = {}
    for policy in (POLICY_IGNORE, POLICY_FLATTEN, POLICY_REFUSE):
        engine = Engine(
            _trades_stream([0, 1, 2, 3, 4]),
            _BuyOnceStrategy(),
            FixedCostModel(),
            starting_cash=1_000.0,
            gap_policy=policy,
        )
        results[policy] = engine.run()
    curves = [r.equity_curve for r in results.values()]
    for other in curves[1:]:
        pd.testing.assert_frame_equal(curves[0], other)
    assert {r.gap_report.n_gaps for r in results.values()} == {0}


def test_an_unknown_policy_is_rejected_at_construction():
    with pytest.raises(ValueError, match="gap_policy must be one of"):
        Engine(_trades_stream([0, 1]), _BuyOnceStrategy(), zero_cost_model,
               gap_policy="pretend-it-did-not-happen")


def test_working_orders_are_pulled_when_the_feed_dies():
    """A resting quote must not survive a blackout.

    Under a fill model that matches on "did a trade reach my price?", a
    limit order left working through the outage would be filled in full by
    the first post-gap print — booking the entire blackout move as price
    improvement on an order nobody could have managed. The fill layer's half
    of the same defect.
    """
    events = _blackout_stream()

    class _RestOnce:
        def __init__(self):
            self.done = False

        def __call__(self, ctx):
            if self.done:
                return None
            self.done = True
            return [
                Order(
                    asset=B.ASSET,
                    side=Side.BUY,
                    size=1.0,
                    known_ts=ctx.known_ts,
                    order_type=OrderType.LIMIT,
                    limit_price=PRE_GAP_PRICE - 50.0,
                )
            ]

    engine = Engine(
        events,
        _RestOnce(),
        zero_cost_model,
        starting_cash=1_000.0,
        gap_policy=POLICY_FLATTEN,
        fill_model=QueueFillModel(),
        book_tracker=BookTracker(),
    )
    result = engine.run()
    assert result.gap_report.cancelled_orders == 1
    assert result.trade_log.empty
    assert result.ending_equity == pytest.approx(result.starting_cash)


def test_ignore_leaves_working_orders_alone():
    """Only the acting policy acts. ``ignore`` still reports the gap."""
    events = _blackout_stream()

    class _RestOnce:
        def __init__(self):
            self.done = False

        def __call__(self, ctx):
            if self.done:
                return None
            self.done = True
            return [
                Order(
                    asset=B.ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts,
                    order_type=OrderType.LIMIT, limit_price=PRE_GAP_PRICE - 50.0,
                )
            ]

    result = Engine(
        events, _RestOnce(), zero_cost_model, starting_cash=1_000.0,
        gap_policy=POLICY_IGNORE, fill_model=QueueFillModel(),
    ).run()
    assert result.gap_report.cancelled_orders == 0
    assert result.gap_report.n_gaps == 1


def test_the_report_states_how_much_of_the_span_was_actually_recorded():
    result = _run(POLICY_FLATTEN)
    report = result.gap_report
    assert report.span == pd.Timedelta(seconds=GAP_SECONDS + 2)
    assert report.recorded_fraction == pytest.approx(2 / (GAP_SECONDS + 2))
    assert "blind" in report.summary()
    assert "blind P&L excluded" in report.summary()


def test_a_run_with_no_position_open_flattens_nothing():
    events = _blackout_stream()
    result = Engine(
        events, lambda ctx: None, zero_cost_model, gap_policy=POLICY_FLATTEN
    ).run()
    assert result.gap_report.n_gaps == 1
    assert result.gap_report.flattened_legs == 0
    assert result.trade_log.empty
