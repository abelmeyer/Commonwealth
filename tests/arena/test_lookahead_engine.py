"""Proof that the Engine cannot peek ahead (CLAUDE.md/SPEC §5/§6 two-timestamp rule).

Three independent angles, each a concrete falsifiable check rather than a
description of the design:

1. ``EventContext`` is a sealed surface — nothing reachable from it holds a
   reference to the full event list or any future data.
2. ``event_ts`` is causally inert: scrambling it while holding ``known_ts``
   fixed produces byte-identical Engine output. Since ordering, pricing, and
   fills are the only things that could leak the future, and none of them
   move when only ``event_ts`` changes, there is no path left for a leak.
3. A deliberately corrupted frame (``tools.synth_market_data``'s
   ``planted_leak`` mode, which sets ``known_ts < event_ts``) still gets
   delivered in strict ``known_ts`` order — the Engine trusts ``known_ts``
   unconditionally and never consults ``event_ts`` to decide anything,
   which is the correct division of labor (data-integrity auditing of
   ``known_ts`` itself is ``tests/lookahead``'s job, not Arena's).
"""
import dataclasses

import pandas as pd

from cornucopia.recorder import schemas as S

from arena.book import BookTracker, BookView
from arena.engine import Engine, EventContext
from arena.events import build_event_stream
from arena.orders import Order, Side
from tests.arena.fakes import FixedCostModel
from tools.synth_market_data import generate_book, generate_trades

ASSET = "BTC-USDT-PERP"


def test_event_context_is_a_sealed_surface():
    """The only fields on EventContext are the current event, its known_ts,
    a mid-price snapshot, the portfolio, and a read-only book view —
    nothing that could reach a future event exists on the object at all.

    This assertion is exact on purpose. Adding a field here is the easiest
    way to open a leak, so it should require a deliberate edit to this test
    and an argument for why the new surface cannot reach forward in time.
    """
    field_names = {f.name for f in dataclasses.fields(EventContext)}
    assert field_names == {"event", "known_ts", "mid_prices", "portfolio", "book"}


def test_the_book_view_exposes_reads_only_and_cannot_desequence_the_book():
    """``book`` (Track X) is the one field added since D-069 sealed this
    surface, and it is a view rather than the tracker for exactly that
    reason: a strategy that could call ``observe``/``flush`` could replay or
    skip ticks under the fill model reading the same tracker.

    The view holds current committed state and nothing else — no event list,
    no future rows — so the sealed-surface argument is unchanged.
    """
    view = BookTracker().view()
    for mutator in ("observe", "flush", "_accumulate", "_commit"):
        assert not hasattr(view, mutator), f"BookView must not expose {mutator}"
    assert set(BookView.__slots__) == {"_tracker"}
    assert not hasattr(view._tracker, "events")


def test_mid_price_snapshot_is_immune_to_later_mutation():
    """A strategy that stashes ctx.mid_prices must not see it change later —
    it's a snapshot dict, not a live view into engine-internal state that
    could later start reflecting a future known_ts's prices.
    """
    book = generate_book(periods=15, seed=11)
    events = build_event_stream({S.CHANNEL_BOOK: book})

    captured = []

    def strategy(ctx):
        captured.append((ctx.mid_prices, dict(ctx.mid_prices)))  # (live ref, frozen copy)
        return []

    Engine(events, strategy, FixedCostModel()).run()

    assert captured  # sanity: the strategy did run
    for live_ref, frozen_copy_at_capture_time in captured:
        assert live_ref == frozen_copy_at_capture_time


def test_event_ts_is_causally_inert():
    """Scramble event_ts (known_ts untouched) and prove Engine output is
    byte-identical — event_ts cannot influence delivery order, reference
    pricing, or fills. Ordering/pricing/fills are the entire surface through
    which a future value could leak into a decision; none of them move.
    """
    book = generate_book(periods=25, seed=3)
    trades = generate_trades(periods=25, seed=3)

    def run_with(book_df, trades_df):
        events = build_event_stream({S.CHANNEL_BOOK: book_df, S.CHANNEL_TRADES: trades_df})
        cost_model = FixedCostModel(bps_expected=7.0, bps_std=1.0)
        seen = {"done": False}

        def strategy(ctx):
            if not seen["done"] and ASSET in ctx.mid_prices:
                seen["done"] = True
                return [Order(asset=ASSET, side=Side.BUY, size=2.0, known_ts=ctx.known_ts)]
            return []

        return Engine(events, strategy, cost_model).run()

    baseline = run_with(book, trades)

    corrupted_book = book.copy()
    corrupted_trades = trades.copy()
    corrupted_book[S.EVENT_TS] = corrupted_book[S.EVENT_TS].sample(frac=1, random_state=1).to_numpy()
    corrupted_trades[S.EVENT_TS] = corrupted_trades[S.EVENT_TS].sample(frac=1, random_state=2).to_numpy()

    corrupted = run_with(corrupted_book, corrupted_trades)

    pd.testing.assert_series_equal(
        baseline.equity_curve["equity"], corrupted.equity_curve["equity"]
    )
    # order_id is a process-wide monotonic counter (arena.orders), not a
    # function of the data — exclude it; everything economically meaningful
    # about the fill must still match exactly.
    pd.testing.assert_frame_equal(
        baseline.trade_log.drop(columns=["order_id"]),
        corrupted.trade_log.drop(columns=["order_id"]),
    )


def test_planted_leak_frame_still_processes_in_strict_known_ts_order():
    """A frame with the recorder-bug-style leak (known_ts < event_ts on a
    fraction of rows) must still be delivered in strict known_ts order —
    the Engine never reads event_ts to decide anything, so this kind of
    corruption cannot desequence it. (Whether known_ts ITSELF is honest is
    a data-integrity question for tests/lookahead, out of Arena's scope.)
    """
    trades = generate_trades(periods=40, seed=5, planted_leak=True, leak_frac=0.5)
    events = build_event_stream({S.CHANNEL_TRADES: trades})

    known_ts_seq = [e.known_ts for e in events]
    assert known_ts_seq == sorted(known_ts_seq)

    # The Engine's own defense-in-depth guard must not fire on stream it built.
    engine = Engine(events, strategy=lambda ctx: [], cost_model=FixedCostModel())
    engine.run()  # would raise on any known_ts regression; must not raise here
