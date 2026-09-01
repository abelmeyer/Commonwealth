"""T-0002 -> Arena -> costs, end to end on real recorded data (the rehearsal).

Every piece of this path was merged and unit-tested; the assembly had never
been run before 2026-08-11. These tests are the re-runnable form of that
rehearsal: they drive the real ``tributes.OrderFlowImbalanceStrategy``
through the real ``arena`` engine over ``fixtures/real/`` with the real
``costs.aggregate`` stack, and then try to catch the run cheating.

Read-only. Nothing here registers, counts a trial, logs to MLflow, or writes
anywhere; the only I/O is reading the committed parquet fixtures. See
``harness.py`` for the standing caveat about looking at a slate hypothesis'
P&L before it is registered.

Skips cleanly (D-088: CI installs neither ``pyarrow`` nor the fixtures) —
run it by hand:

    python -m pytest tests/arena_smoke -q
    python tests/arena_smoke/run_smoke.py        # the full-fixture report

Observed on the whole fixture, 2026-08-11 (recorded here so a future session
can tell a regression from a re-measurement; these are properties of the
WIRING, not claims about H2):

    symbol   orders  net USD      cost USD    gross USD  oracle bound
    BTC-USD     626  -193,075.48  194,860.78   1,785.30    11,009.40
    ETH-USD     241   -2,054.57     2,083.71      29.14       294.69
    SOL-USD     179      -53.54        55.91       2.37        10.84

starting cash 1,000,000; size 1.0 asset unit/order; urgency 1.0.
"""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow")

from costs.calibrate_io import DEFAULT_FIXTURES_DIR  # noqa: E402

if not DEFAULT_FIXTURES_DIR.exists():
    pytest.skip(
        f"fixtures/real/ not present at {DEFAULT_FIXTURES_DIR}", allow_module_level=True
    )

import pandas as pd  # noqa: E402

from arena.engine import Engine, _time_of_day  # noqa: E402
from arena.fills import QueueFillModel  # noqa: E402
from arena.orders import Side  # noqa: E402
from costs.aggregate import cost as costs_cost  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tests.arena_smoke import harness as H  # noqa: E402

# BTC-USD's first hour of trade data: ~2,900 events and ~58 orders, under a
# second. Big enough that nothing below is vacuously true, small enough to
# run in a normal test session. The full-fixture numbers come from
# ``run_smoke.py``, not from here.
SYMBOL = "BTC-USD"
WINDOW = pd.Timedelta(minutes=60)


@pytest.fixture(scope="module")
def stream():
    return H.build_stream(SYMBOL, window=WINDOW)


@pytest.fixture(scope="module")
def live(stream):
    events, _ = stream
    return H.run_live(events, SYMBOL)


# ---------------------------------------------------------------------------
# 1. Does it run at all?
# ---------------------------------------------------------------------------


def test_t0002_runs_end_to_end_over_real_data(stream, live):
    events, frames = stream
    result, rec = live

    assert len(events) > 1_000
    assert result.submitted_orders >= 10, "window produced too few orders to test anything"
    assert len(result.trade_log) == result.submitted_orders  # market orders always fill
    assert result.fill_rate == 1.0
    assert len(result.equity_curve) == len(events)
    assert result.equity_curve["known_ts"].is_monotonic_increasing
    assert result.total_notional > 0
    assert result.turnover > 0
    # The strategy that ran is the registered one, not a copy.
    assert type(rec.inner).__module__ == "tributes.microstructure.order_flow_imbalance"


def test_trade_log_has_the_spec_6_columns(live):
    result, _ = live
    for col in ("known_ts", "asset", "side", "size", "ref_price", "price",
                "notional", "bps_expected", "bps_std", "cost_usd", "fill_model"):
        assert col in result.trade_log.columns
    assert (result.trade_log["asset"] == SYMBOL).all()
    assert (result.trade_log["order_type"] == "market").all()


# ---------------------------------------------------------------------------
# 2. Is the cost model actually applied? (checked, not assumed)
# ---------------------------------------------------------------------------


def test_every_fill_is_priced_by_the_real_cost_stack(live):
    """Recompute ``costs.aggregate.cost`` by hand for every fill and match it."""
    result, _ = live
    assert not result.trade_log.empty
    for row in result.trade_log.to_dict("records"):
        notional = row["size"] * row["ref_price"]
        hour = int(_time_of_day(row["known_ts"]) * 24)
        expected = costs_cost(SYMBOL, notional, H.URGENCY, hour)
        assert row["bps_expected"] == pytest.approx(expected.bps_expected)
        assert row["bps_std"] == pytest.approx(expected.bps_std)
        assert row["bps_expected"] > 0, "a zero-cost fill would mean the stack is bypassed"
        # Buys pay up, sells receive less — the slippage is in the price.
        sign = 1 if row["side"] == "buy" else -1
        assert row["price"] == pytest.approx(
            row["ref_price"] * (1 + sign * row["bps_expected"] / 1e4)
        )
        assert row["cost_usd"] == pytest.approx(
            abs(expected.bps_expected) / 1e4 * row["size"] * row["ref_price"]
        )


def test_cost_shows_up_in_equity_exactly(stream, live):
    """The zero-cost counterfactual must differ by exactly the charged cost.

    This is the check that a backtest which *reports* costs but does not
    *apply* them would fail: identical decisions, one run priced by the real
    stack and one at zero, and the whole difference in ending equity is the
    trade log's ``cost_usd`` column.
    """
    events, _ = stream
    result, rec = live
    tape = H.tape_of(rec.decisions)
    free = H.run_tape(events, SYMBOL, tape, zero_cost=True)

    charged = float(result.trade_log["cost_usd"].sum())
    assert charged > 0
    assert free.ending_equity - result.ending_equity == pytest.approx(charged, rel=1e-9)


# ---------------------------------------------------------------------------
# 3. Two timestamps, end to end
# ---------------------------------------------------------------------------


def test_stream_is_ordered_by_known_ts_and_never_precedes_event_ts(stream):
    events, _ = stream
    ks = [e.known_ts for e in events]
    assert all(a <= b for a, b in zip(ks, ks[1:]))
    assert all(e.known_ts >= e.event_ts for e in events)


def test_engine_refuses_a_stream_that_is_not_known_ts_ordered(stream):
    events, _ = stream
    scrambled = list(events[:50])
    scrambled[10], scrambled[40] = scrambled[40], scrambled[10]
    engine = Engine(scrambled, lambda ctx: None, H.ZeroCostModel())
    with pytest.raises(ValueError, match="two-timestamp rule violation"):
        engine.run()


def test_signal_reproduces_from_known_ts_ordered_rows_alone(stream, live):
    """The end-to-end two-timestamp proof.

    An independent recomputation of T-0002's signal, written against the raw
    dataframe using ``known_ts`` ordering and nothing else — no ``event_ts``
    anywhere in it — reproduces the engine run's orders exactly, timestamp
    for timestamp and side for side. If any feature inside the engine had
    computed on ``event_ts``, or had seen a row before its ``known_ts``,
    these two lists could not agree.
    """
    _, frames = stream
    _, rec = live
    hand = H.recompute_decisions_from_frame(frames[S.CHANNEL_TRADES])
    engine_decisions = [(d.known_ts, d.side) for d in rec.decisions]
    assert hand == engine_decisions
    assert len(hand) >= 10


def test_orders_are_stamped_with_the_context_known_ts(live):
    """``RecordingStrategy`` asserts this per order; make the coverage explicit."""
    result, rec = live
    assert [d.known_ts for d in rec.decisions] == list(result.trade_log["known_ts"])


# ---------------------------------------------------------------------------
# 4. Attacking the run: would a silent disconnect show up?
# ---------------------------------------------------------------------------


def test_tape_replay_reproduces_the_live_run_exactly(stream, live):
    """Every counterfactual replays a tape, so the tape must be faithful."""
    events, _ = stream
    result, rec = live
    replay = H.run_tape(events, SYMBOL, H.tape_of(rec.decisions))
    assert replay.submitted_orders == result.submitted_orders
    assert replay.ending_equity == pytest.approx(result.ending_equity)
    cols = ["known_ts", "side", "size", "ref_price", "price", "cost_usd"]
    pd.testing.assert_frame_equal(replay.trade_log[cols], result.trade_log[cols])


def test_inverted_signal_produces_the_mirror_image_pnl(stream, live):
    """Gross P&L must negate exactly; net must differ by twice the cost.

    If flipping every side changed the P&L by anything other than its sign,
    the position ledger and the signal would not be connected the way the
    equity curve claims.
    """
    events, _ = stream
    result, rec = live
    tape = H.tape_of(rec.decisions)
    inverted = H.invert_tape(tape)

    gross = H.run_tape(events, SYMBOL, tape, zero_cost=True)
    gross_inv = H.run_tape(events, SYMBOL, inverted, zero_cost=True)
    g = gross.ending_equity - gross.starting_cash
    g_inv = gross_inv.ending_equity - gross_inv.starting_cash
    assert g != 0
    assert g_inv == pytest.approx(-g, abs=1e-6)

    net_inv = H.run_tape(events, SYMBOL, inverted)
    cost = float(result.trade_log["cost_usd"].sum())
    net = result.ending_equity - result.starting_cash
    assert (net - result.starting_cash * 0) + (
        net_inv.ending_equity - net_inv.starting_cash
    ) == pytest.approx(-2 * cost, rel=1e-6)


def test_zero_signal_produces_zero_turnover_and_zero_cost(stream):
    events, _ = stream
    flat = H.run_tape(events, SYMBOL, {})
    assert flat.submitted_orders == 0
    assert flat.trade_log.empty
    assert flat.total_notional == 0.0
    assert flat.turnover == 0.0
    assert flat.ending_equity == flat.starting_cash


def test_perfect_foresight_hits_the_theoretical_maximum(stream, live):
    """The decisive wiring test.

    Same trade times as the live run, direction read off the future price.
    Its gross P&L must equal the sum of absolute reference-price moves over
    those intervals — the most any strategy could extract on that schedule
    at one unit of exposure. If a run that knows the answer does not collect
    exactly that, the equity curve is not a function of the strategy's
    direction and no other number in this file means anything.
    """
    events, _ = stream
    _, rec = live
    prices = H.event_reference_prices(events, SYMBOL)
    bound = float(np.nansum(np.abs(np.diff(prices[[d.index for d in rec.decisions]]))))
    assert bound > 0

    oracle = H.run_targets(
        events, SYMBOL, H.oracle_targets(rec.decisions, prices), zero_cost=True
    )
    anti = H.run_targets(
        events, SYMBOL, H.oracle_targets(rec.decisions, prices, sign=-1.0), zero_cost=True
    )
    assert oracle.ending_equity - oracle.starting_cash == pytest.approx(bound, rel=1e-9)
    assert anti.ending_equity - anti.starting_cash == pytest.approx(-bound, rel=1e-9)


@pytest.mark.xfail(
    strict=True,
    reason="PR #124 disposition 1: the full fixture is gap-contaminated — a 10s "
    "shift moves which side is held across a 50h blackout, so the lookahead "
    "ladder is not monotone on it. The gap-free-segment variant above carries "
    "the invariant. Re-scope to a gap-free window when the post-recorder-fix "
    "tape has one long enough; strict so the fixture healing flips this loudly.",
)
def test_lookahead_improves_the_gross_result_on_the_full_fixture():
    """Let the signal cheat and the P&L must get better. (~40s: full fixture.)

    Acting on the signal Δ *before* it was knowable should help, and help by
    a lot: OFI trades with flow whose impact has already printed, so peeking
    back over it collects the very move that generated the signal. If a
    deliberate leak changed nothing, the strategy would not be reading its
    own signal; if the honest run were already as good as the cheating run,
    the leak would already be present.

    **This check needs the whole fixture and is stated that way on purpose.**
    On the 60-minute window the other tests use (58 orders) it does not
    resolve — measured 2026-08-11, honest +194.40 vs +10s lookahead +193.10,
    a tie inside the noise. It is not evidence of a leak; it is 58
    observations. On the full BTC fixture (626 orders) the ladder is
    unambiguous: honest +1,785.30, +1s +3,253.15, +10s +3,766.75,
    +60s +2,754.50, +300s -461.45, with the delayed controls *below* honest
    (-10s +1,074.35, -60s +991.85). Decay with distance and a losing control
    are the signature of a real, small, short-horizon effect and of no
    pre-existing leak.

    The honest run is NOT re-tuned to make this pass. If a future change
    makes it fail, that is a finding, not a reason to widen the window.
    """
    events, _ = H.build_stream(SYMBOL)
    _, rec = H.run_live(events, SYMBOL)
    known_ts = np.array([e.known_ts.value for e in events], dtype="datetime64[ns]")

    honest = H.run_tape(events, SYMBOL, H.tape_of(rec.decisions), zero_cost=True)
    honest_pnl = honest.ending_equity - honest.starting_cash

    cheat = H.run_tape(
        events,
        SYMBOL,
        H.shift_tape(rec.decisions, known_ts, pd.Timedelta("10s")),
        zero_cost=True,
    )
    cheat_pnl = cheat.ending_equity - cheat.starting_cash
    assert cheat_pnl > honest_pnl, (
        f"a 10s lookahead did not beat the honest run ({cheat_pnl} vs {honest_pnl}) — "
        "either the engine is not responding to signal timing, or the honest run "
        "already contains the leak"
    )

    control = H.run_tape(
        events,
        SYMBOL,
        H.shift_tape(rec.decisions, known_ts, -pd.Timedelta("10s")),
        zero_cost=True,
    )
    control_pnl = control.ending_equity - control.starting_cash
    assert control_pnl < cheat_pnl, (
        "acting 10s LATE did as well as acting 10s early — the engine is not "
        "responding to signal timing at all"
    )


# ---------------------------------------------------------------------------
# 5. What the run revealed about the path (regression guards on findings)
# ---------------------------------------------------------------------------


def test_exposure_never_changes_sign(live):
    """T-0002's fixed-size alternating orders can only hold ONE signed exposure.

    BUY 1 from flat -> +1; the next (necessarily opposite) signal SELLs 1 ->
    flat; the next BUYs 1 -> +1. The position oscillates between one unit and
    zero and never crosses. Whichever side the *first* signal happened to
    take decides the sign for the whole run. The manifest's exit rule says
    the opposite signal "closes the standing exposure", so this is the
    documented behaviour rather than a bug — but a hypothesis registered as
    two-sided ("OFI positively predicts short-horizon returns") is being
    evaluated one-sided, which the gauntlet should know before judging it.
    """
    result, _ = live
    pos = (result.trade_log["size"]
           * result.trade_log["side"].map({"buy": 1.0, "sell": -1.0})).cumsum()
    assert set(np.sign(pos.round(9))) <= {0.0, 1.0} or set(np.sign(pos.round(9))) <= {0.0, -1.0}
    assert pos.abs().max() == pytest.approx(H.SIZE)


def test_queue_fill_model_is_a_no_op_for_this_tribute(stream, live):
    """T-0002 submits MARKET orders only, so the fill-assumption spread is zero.

    ``arena.spread``'s whole purpose is to bound how much of a backtest's
    P&L is a fill assumption. For a pure-taker tribute the optimistic and
    conservative models agree exactly, which is correct — and worth pinning,
    because it means the 'did we actually get filled?' question is simply not
    asked for T-0002, and the only thing standing between it and reality is
    the cost model.
    """
    events, _ = stream
    result, rec = live
    queued = H.run_tape(events, SYMBOL, H.tape_of(rec.decisions), fill_model=QueueFillModel())
    assert queued.ending_equity == pytest.approx(result.ending_equity)
    assert queued.unfilled_orders == 0


def test_arena_market_fills_never_walk_the_recorded_book(live):
    """The Arena's taker slippage is parametric, not an L2 walk (SPEC §6 gap).

    SPEC §6 says taker fills walk the recorded L2 book and RULES §3 binds D1
    slippage to recorded-L2 fill simulation, "never a flat assumption".
    ``costs.taker.simulate_taker_fill`` implements exactly that and is used
    by ``execution/`` and ``bench/shadow.py`` — but the Arena's market-order
    path prices through ``costs.aggregate.cost``, whose spread term is the
    constant ``spread_bps_median`` scaled by a flat time-of-day multiplier.

    The observable consequence, pinned here: fill price depends only on
    (asset, notional, urgency, hour), so two fills of the same size in the
    same hour cost the same number of bps no matter what the book looked
    like. That is a defect for the integrator to weigh, not something this
    test suite should paper over.
    """
    import arena.costs
    import arena.fills

    for mod in (arena.costs, arena.fills):
        src = (mod.__file__ or "")
        assert "costs.taker" not in open(src, encoding="utf-8").read()

    result, _ = live
    tl = result.trade_log.copy()
    tl["hour"] = tl["known_ts"].dt.hour
    for (_, _), grp in tl.groupby(["hour", "size"]):
        if len(grp) > 1:
            spread_of_bps = grp["bps_expected"].max() - grp["bps_expected"].min()
            # Only the notional (via ref_price) can move it, and that is a
            # sqrt term — tiny. It is not reacting to the book.
            assert spread_of_bps < 1.0


def test_fixture_is_mostly_recorder_outage_and_pnl_leaks_across_it(stream, live):
    """The fixture's 81.8h span holds ~17h of data; legs cross the blackouts.

    The Engine marks equity at the next event whatever the wall-clock gap,
    so a position open across a recorder outage is credited with the whole
    price move across it. On the full fixture those few legs carry 29%
    (BTC), 60% (ETH) and 131% (SOL) of the entire gross P&L — on SOL the
    non-gap legs are net negative. Nothing in ``arena/`` or the funnel
    currently flattens or excludes across a gap.
    """
    events, _ = stream
    _, rec = live
    gaps = H.event_gaps(events)
    covered, span = H.recorded_coverage(events)
    assert covered <= span
    # Within this 60-minute window the structure must at least be measurable.
    free = H.run_tape(events, SYMBOL, H.tape_of(rec.decisions), zero_cost=True)
    total, gap_pnl, clean_pnl, n_gap, n_legs = H.gap_attribution(free, gaps)
    assert n_legs > 0
    assert total == pytest.approx(gap_pnl + clean_pnl, abs=1e-6)
