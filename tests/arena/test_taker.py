"""Taker fills against the recorded L2 book (D-122 defect 2, RULES §3 D1).

RULES §3's D1 clause binds slippage to "recorded-L2 fill simulation — never
a flat assumption". Before this the Arena's market fills were priced
entirely by ``costs.aggregate.cost``, whose spread term is a constant on a
flat time-of-day multiplier: two fills of the same size in the same hour
cost the same bps whatever the book looked like.

Two properties carry the whole design and are tested hardest here:

1. **the walk is the shared one.** What ``arena.taker`` executes is
   ``costs.taker.simulate_taker_fill``, the same function ``execution/`` and
   ``bench/`` use — not an Arena copy of it that could drift.
2. **the ratchet only ever charges more.** A book that reads cheaper than
   the modelled half-spread changes nothing. That is RULES §3's direction
   rule, and on today's recorded data it is also RULES Amendment 5's
   requirement: the ``book_l2`` stream is depth-capped with missing
   removals (D-114), so its reconstruction reads far too tight, and letting
   it lower a fill price would re-adopt through the back door exactly what
   Amendment 5 rescinded.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.book import BookTracker
from arena.engine import Engine
from arena.events import build_event_stream
from arena.orders import Order, Side
from arena.taker import (
    STATUS_CROSSED,
    STATUS_NO_BOOK,
    STATUS_NO_PARAMS,
    STATUS_ONE_SIDED,
    STATUS_PARTIAL,
    STATUS_WALKED,
    BookWalkTaker,
    UnwalkableBookError,
)
from costs.aggregate import AssetCostParams
from costs.taker import simulate_taker_fill
from cornucopia.recorder import schemas as S

from tests.arena import books as B
from tests.arena.fakes import FixedCostModel

ASSET = B.ASSET

#: A deliberately WIDE book: the top ask sits 100 bps above the mid, so
#: walking it costs far more than any plausible flat half-spread and the
#: ratchet has something real to bite on. Sizes are chosen so that a 1.5-unit
#: order must eat two levels.
WIDE_TICK = [
    ("bid", 99.0, 10.0),
    ("ask", 101.0, 1.0),
    ("ask", 102.0, 1.0),
    ("ask", 103.0, 10.0),
]

#: A tight book: crossing costs ~5 bps against a modelled half-spread of
#: 50 bps, so the ratchet must do nothing at all.
TIGHT_TICK = [
    ("bid", 99.9, 10.0),
    ("ask", 100.1, 10.0),
]

WIDE_PARAMS = {
    ASSET: AssetCostParams(
        venue="kraken",
        spread_bps_median=1.0,  # half-spread 0.5 bps — far tighter than the walk
        spread_bps_std=1.0,
        sigma_daily=0.02,
        adv_usd=1e9,
    )
}
TIGHT_PARAMS = {
    ASSET: AssetCostParams(
        venue="kraken",
        spread_bps_median=100.0,  # half-spread 50 bps — far wider than the walk
        spread_bps_std=1.0,
        sigma_daily=0.02,
        adv_usd=1e9,
    )
}


def _tracker(levels, *, seconds: float = 0.0) -> BookTracker:
    """A BookTracker fed one committed tick of ``levels``."""
    frame = B.book_frame([(seconds, levels), (seconds + 1, levels)])
    tracker = BookTracker()
    for event in build_event_stream({S.CHANNEL_BOOK: frame}):
        tracker.observe(event)
    return tracker


def _order(side: Side = Side.BUY, size: float = 1.0) -> Order:
    return Order(asset=ASSET, side=side, size=size, known_ts=B.t(0), urgency=1.0)


# ---------------------------------------------------------------------------
# The walk is the shared implementation, not a copy
# ---------------------------------------------------------------------------


def test_the_walk_reproduces_costs_taker_on_the_same_ladder():
    """Byte-for-byte the same answer as ``costs.taker.simulate_taker_fill``.

    If this ever diverges it means a second walk has appeared somewhere,
    which is the reimplementation CLAUDE.md's one-shared-package rule
    exists to prevent — and the thing that would let the Arena's fills and
    the live router's fills quietly disagree about the same book.
    """
    ts = B.t(1)
    taker = BookWalkTaker(_tracker(WIDE_TICK), params=WIDE_PARAMS)
    result = taker.walk(_order(size=1.5), 1.5, 100.0, ts)

    frame = B.book_frame([(1, WIDE_TICK)])
    reference = simulate_taker_fill(frame, side="buy", size=1.5, decision_ts=ts)

    assert result.slippage_bps == pytest.approx(reference.slippage_bps)
    assert result.levels_walked == reference.levels_walked
    assert result.filled_size == pytest.approx(reference.filled_size)


def test_walking_a_wide_book_charges_more_than_the_flat_constant():
    taker = BookWalkTaker(_tracker(WIDE_TICK), params=WIDE_PARAMS)
    result = taker.walk(_order(size=1.5), 1.5, 100.0, B.t(1))

    # mid 100, VWAP of 1.0@101 + 0.5@102 = 101.333..., i.e. +133.33 bps.
    assert result.status == STATUS_WALKED
    assert result.slippage_bps == pytest.approx(133.3333, rel=1e-4)
    assert result.modelled_half_spread_bps == pytest.approx(0.5)
    assert result.excess_bps == pytest.approx(133.3333 - 0.5, rel=1e-4)
    assert result.usable


def test_walking_a_tight_book_never_lowers_the_charge():
    """RULES §3's ratchet, and RULES Amendment 5's requirement, in one line.

    The recorded book on BTC-USD and ETH-USD reconstructs ~38x tighter than
    the pre-registered spread guess because removals are missing (D-114).
    A model that let the walk set the price would therefore make every
    backtest cheaper on the strength of a known-broken feed. The excess is
    floored at zero so that cannot happen — no amendment needed, and none
    obtainable by pointing at a P&L.
    """
    taker = BookWalkTaker(_tracker(TIGHT_TICK), params=TIGHT_PARAMS)
    result = taker.walk(_order(), 1.0, 100.0, B.t(1))

    assert result.status == STATUS_WALKED
    assert result.slippage_bps == pytest.approx(10.0, rel=1e-6)
    assert result.modelled_half_spread_bps == pytest.approx(50.0)
    assert result.excess_bps == 0.0
    assert taker.report().walk_cheaper_than_model == 1
    assert taker.report().ratcheted_fills == 0


def test_a_sell_walks_the_bids():
    taker = BookWalkTaker(_tracker(WIDE_TICK), params=WIDE_PARAMS)
    result = taker.walk(_order(side=Side.SELL), 1.0, 100.0, B.t(1))
    # mid 100, best bid 99 -> +100 bps of cost for a seller.
    assert result.slippage_bps == pytest.approx(100.0, rel=1e-6)
    assert result.excess_bps > 0


def test_depth_short_of_the_order_is_flagged_and_still_usable():
    """``costs.taker`` reports the shortfall rather than assuming a fill.

    Its slippage is then a LOWER bound on the true cost, which a ratchet
    that only ever charges more may still use: the worst it can do is
    under-charge back towards the parametric estimate.
    """
    shallow = [("bid", 99.0, 10.0), ("ask", 101.0, 0.25)]
    taker = BookWalkTaker(_tracker(shallow), params=WIDE_PARAMS)
    result = taker.walk(_order(size=1.0), 1.0, 100.0, B.t(1))
    assert result.status == STATUS_PARTIAL
    assert result.unfilled_size == pytest.approx(0.75)
    assert result.usable


# ---------------------------------------------------------------------------
# The book that cannot price a fill
# ---------------------------------------------------------------------------


def test_a_crossed_reconstruction_never_prices_a_fill():
    """The D-114 pathology: best bid through best ask.

    A depth-capped feed that drops removals accumulates stale levels until
    the reconstruction crosses. Its mid is meaningless and its ladder would
    price a fill better than any real one, so it is refused outright — and
    counted, so a run cannot look compliant by quietly discarding the fills
    it could not price.
    """
    crossed = [("bid", 102.0, 5.0), ("ask", 101.0, 5.0)]
    taker = BookWalkTaker(_tracker(crossed), params=WIDE_PARAMS)
    result = taker.walk(_order(), 1.0, 100.0, B.t(1))
    assert result.status == STATUS_CROSSED
    assert result.excess_bps == 0.0
    assert not result.usable
    assert taker.report().by_status == {STATUS_CROSSED: 1}
    assert not taker.report().d1_compliant


def test_no_book_at_all_is_reported_not_guessed():
    taker = BookWalkTaker(BookTracker(), params=WIDE_PARAMS)
    result = taker.walk(_order(), 1.0, 100.0, B.t(1))
    assert result.status == STATUS_NO_BOOK
    assert result.excess_bps == 0.0


def test_a_one_sided_book_is_distinguished_from_no_book_at_all():
    """"Fix the recorder" and "fix the reader" are different findings.

    A book with levels on one side only is what a reconstruction that is
    LOSING levels produces — and it is what ``arena.book.BookTracker``
    produces on every fill over ``fixtures/real/``
    (``tests/arena/test_book_reconstruction_divergence.py``). Collapsing it
    into ``no_book`` would have blamed the recorder for the reader's
    contract mismatch.
    """
    taker = BookWalkTaker(_tracker([("ask", 101.0, 5.0)]), params=WIDE_PARAMS)
    result = taker.walk(_order(), 1.0, 100.0, B.t(1))
    assert result.status == STATUS_ONE_SIDED
    assert not result.usable
    assert taker.report().by_status == {STATUS_ONE_SIDED: 1}


def test_an_asset_with_no_calibrated_spread_has_nothing_to_ratchet_against():
    taker = BookWalkTaker(_tracker(WIDE_TICK), params={})
    assert taker.walk(_order(), 1.0, 100.0, B.t(1)).status == STATUS_NO_PARAMS


def test_strict_mode_refuses_rather_than_falling_back():
    """The setting a fully D1-compliant run would use.

    It is not the default because today's recorded book cannot satisfy it —
    the committed ``book_l2`` fixtures start ~1.2 days after their trades
    and cover ~1.7 h of ~19 h of tape, so strict mode refuses essentially
    every fill. A run that reports its own non-compliance loudly is more
    useful than no run at all; the choice is about what the data can
    support, not about any result.
    """
    taker = BookWalkTaker(BookTracker(), params=WIDE_PARAMS, strict=True)
    with pytest.raises(UnwalkableBookError, match="RULES"):
        taker.walk(_order(), 1.0, 100.0, B.t(1))


def test_the_report_states_coverage_and_compliance():
    taker = BookWalkTaker(_tracker(WIDE_TICK), params=WIDE_PARAMS)
    taker.walk(_order(), 1.0, 100.0, B.t(1))
    report = taker.report()
    assert report.attempted == 1
    assert report.walked == 1
    assert report.coverage == pytest.approx(1.0)
    assert report.d1_compliant
    assert "D1-COMPLIANT" in report.summary()

    blind = BookWalkTaker(BookTracker(), params=WIDE_PARAMS)
    blind.walk(_order(), 1.0, 100.0, B.t(1))
    blind.walk(_order(), 1.0, 100.0, B.t(1))
    assert blind.report().coverage == 0.0
    assert not blind.report().d1_compliant
    assert "NOT D1-compliant" in blind.report().summary()


# ---------------------------------------------------------------------------
# Through the Engine
# ---------------------------------------------------------------------------


def _engine_with(levels, params, *, strict: bool = False) -> Engine:
    """One book tick, then one trade that the strategy takes."""
    events = build_event_stream(
        {
            S.CHANNEL_BOOK: B.book_frame([(0, levels), (1, levels)]),
            S.CHANNEL_TRADES: B.trade_frame([(2, "buy", 100.0, 1.0)]),
        }
    )
    book = BookTracker()
    fired = []

    def strategy(ctx):
        if ctx.event.channel != S.CHANNEL_TRADES or fired:
            return None
        fired.append(1)
        return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]

    return Engine(
        events,
        strategy,
        FixedCostModel(bps_expected=2.0, bps_std=1.0),
        starting_cash=10_000.0,
        book_tracker=book,
        taker_model=BookWalkTaker(book, params=params, strict=strict),
    )


def test_the_engine_charges_the_walk_excess_and_records_it_on_the_fill():
    result = _engine_with(WIDE_TICK, WIDE_PARAMS).run()
    row = result.trade_log.iloc[0]

    assert row["walk_status"] == STATUS_WALKED
    assert row["walk_slippage_bps"] == pytest.approx(100.0, rel=1e-6)
    assert row["walk_excess_bps"] == pytest.approx(99.5, rel=1e-6)
    # 2.0 bps of parametric cost + 99.5 bps the recorded ladder says it
    # actually costs to cross.
    assert row["bps_expected"] == pytest.approx(101.5, rel=1e-6)
    assert row["price"] == pytest.approx(row["ref_price"] * (1 + 101.5 / 1e4))
    assert result.book_walk.d1_compliant


def test_a_run_with_no_walkable_book_says_so_in_its_result():
    """The honest output when the data cannot support D1.

    Measured on the committed fixture through ``make_production_engine``:
    0 of 632 BTC-USD taker fills, 0 of 251 ETH-USD and 0 of 183 SOL-USD
    could be walked. That is a fact about the recording, and the run now
    carries it instead of quietly pricing every fill off a constant.
    """
    events = build_event_stream(
        {S.CHANNEL_TRADES: B.trade_frame([(0, "buy", 100.0, 1.0), (1, "buy", 100.0, 1.0)])}
    )
    book = BookTracker()
    fired = []

    def strategy(ctx):
        if fired:
            return None
        fired.append(1)
        return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]

    result = Engine(
        events, strategy, FixedCostModel(bps_expected=2.0),
        starting_cash=10_000.0, book_tracker=book,
        taker_model=BookWalkTaker(book, params=WIDE_PARAMS),
    ).run()

    assert result.book_walk.coverage == 0.0
    assert not result.book_walk.d1_compliant
    assert result.trade_log.iloc[0]["walk_status"] == STATUS_NO_BOOK
    # …and the fill is priced exactly as it was before this track existed.
    assert result.trade_log.iloc[0]["bps_expected"] == pytest.approx(2.0)


def test_without_a_taker_model_nothing_changes():
    """Every pre-D-122 caller keeps its numbers to the last bit."""
    events = build_event_stream(
        {S.CHANNEL_TRADES: B.trade_frame([(0, "buy", 100.0, 1.0), (1, "buy", 100.0, 1.0)])}
    )
    fired = []

    def strategy(ctx):
        if fired:
            return None
        fired.append(1)
        return [Order(asset=ASSET, side=Side.BUY, size=1.0, known_ts=ctx.known_ts)]

    result = Engine(
        events, strategy, FixedCostModel(bps_expected=2.0), starting_cash=10_000.0
    ).run()
    assert result.book_walk is None
    assert result.trade_log.iloc[0]["walk_status"] is None
    assert result.trade_log.iloc[0]["bps_expected"] == pytest.approx(2.0)
