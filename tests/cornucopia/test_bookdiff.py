"""The recorded book stream must be reconstructable. D-114's defect, closed.

The claim under test is not "the recorder writes plausible rows". It is:

    folding every row emitted through callback k, with the reader's own
    last-write-wins semantics, yields EXACTLY the top-N book at callback k,
    for every k.

That is what the shipped recorder violated. It wrote the venue's ``book.delta``
verbatim, and a depth-capped cryptofeed feed omits the removal for any price it
had already truncated away — so a reader accumulated every price ever quoted and
returned stale extremes as the touch (BTC-USD: 3 levels a side at a snapshot,
1,596 bids / 1,448 asks and a −40 bps spread 25 minutes later).

The load-bearing test here is ``test_reconstruction_matches_the_true_top_n_at_every_step``
and its sibling ``test_the_shipped_venue_delta_path_fails_the_same_stream``: the
same synthetic stream, one path passes and the other visibly rots. A fix that
only looks right would pass the first and NOT fail the second.

The reader used is the real one, ``costs.book.book_state`` — reconstruction is
only fixed if the code that actually consumes this data is fixed. It is imported
lazily inside the tests so this module still collects if ``costs`` grows a heavy
dependency.
"""
from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from cornucopia.recorder.bookdiff import ASK, BID, BookDiffer, top_levels

EVENT_EPOCH = 1_700_000_000.0
LATENCY = 0.5  # plausible feed latency, seconds


def make_callback(bids, asks, *, receipt, delta_present=True, event=None,
                  venue="KRAKEN", symbol="BTC-USD"):
    """A duck-typed cryptofeed ``OrderBook`` callback object.

    ``delta_present=False`` marks a venue snapshot (cryptofeed sets
    ``book.delta = None`` on subscribe and on every reconnect). The delta's
    *contents* are deliberately never read by the recorder any more — that is
    the entire point of D-114 — so a bare sentinel is enough.
    """
    return SimpleNamespace(
        exchange=venue,
        symbol=symbol,
        timestamp=receipt - LATENCY if event is None else event,
        delta={"bid": [], "ask": []} if delta_present else None,
        book=SimpleNamespace(bids=dict(bids), asks=dict(asks)),
    )


def fold(rows):
    """The reader's semantics, in miniature: restart at the last snapshot batch,
    then price-keyed last-write-wins with size 0 as removal. Mirrors
    ``costs.book.book_state``; the real reader is exercised separately."""
    book = {BID: {}, ASK: {}}
    snapshot_ts = None
    for row in rows:
        if row[S.IS_SNAPSHOT] and row[S.KNOWN_TS] != snapshot_ts:
            book = {BID: {}, ASK: {}}
            snapshot_ts = row[S.KNOWN_TS]
        if row[S.SIZE] > 0:
            book[row[S.SIDE]][row[S.PRICE]] = row[S.SIZE]
        else:
            book[row[S.SIDE]].pop(row[S.PRICE], None)
    return book


def churning_stream(n_steps=200, depth=3, width=6):
    """A book whose price grid walks, so levels enter and LEAVE the top-N window.

    This is the regime the shipped recorder could not survive. The mid takes a
    deterministic biased walk (up 7 steps in 10, so it reverses often but goes
    somewhere), and the book is ``width`` levels a side on a one-cent grid around
    it. Over 200 steps well over a hundred distinct prices pass through a
    ``depth``-level window, and a stream that cannot say "this level is gone"
    ends up holding all of them — which is the real BTC-USD failure in
    miniature: 3 levels a side at the snapshot, 1,596 bids 25 minutes later.
    """
    states = []
    mid = 100.0
    for i in range(n_steps):
        mid = round(mid + (0.01 if (i * 7) % 10 < 7 else -0.01), 4)
        bids = {round(mid - 0.01 * (j + 1), 4): 1.0 + j for j in range(width)}
        asks = {round(mid + 0.01 * (j + 1), 4): 2.0 + j for j in range(width)}
        states.append((bids, asks))
    assert depth < width, "the window must be narrower than the book to be exercised"
    return states


def true_top_n(bids, asks, depth):
    return {BID: top_levels(bids, BID, depth), ASK: top_levels(asks, ASK, depth)}


# --------------------------------------------------------------------------
# The proof
# --------------------------------------------------------------------------
@pytest.mark.parametrize("depth", [1, 3, 10, None])
def test_reconstruction_matches_the_true_top_n_at_every_step(depth):
    """Fold(rows so far) == top_N(book now), for every callback. The induction:
    the first callback emits a full snapshot (base case) and each later callback
    emits exactly the changes between consecutive states (step)."""
    differ = BookDiffer(record_depth=depth, snapshot_seconds=None)
    emitted = []
    for i, (bids, asks) in enumerate(churning_stream()):
        receipt = EVENT_EPOCH + i * 0.1
        emitted.extend(differ.normalize(make_callback(bids, asks, receipt=receipt), receipt))
        assert fold(emitted) == true_top_n(bids, asks, depth), f"diverged at step {i}"


def test_the_shipped_venue_delta_path_fails_the_same_stream():
    """The defect, reproduced — so the test above is known to have teeth.

    The pre-D-114 recorder wrote the venue's delta verbatim. Emulated here as a
    depth-capped feed does it: every non-zero update the venue publishes is
    written, and the venue's size-0 removal is written ONLY when the price is
    still inside the capped window — cryptofeed's
    ``if price in self._l2_book[pair].book[side]`` guard. The emulation is
    deliberately generous to the shipped path (the guard set here is the
    *correct* top-N, where cryptofeed's own truncated book is further degraded)
    and it rots anyway.
    """
    depth = 3
    states = churning_stream()
    shipped_rows = []
    previous_full = {BID: {}, ASK: {}}
    for bids, asks in states:
        full = {BID: dict(bids), ASK: dict(asks)}
        capped = true_top_n(bids, asks, depth)
        for side in (BID, ASK):
            for price, size in full[side].items():  # every update, capped or not
                shipped_rows.append({S.SIDE: side, S.PRICE: price, S.SIZE: size,
                                     S.IS_SNAPSHOT: False, S.KNOWN_TS: 0})
            for price in set(previous_full[side]) - set(full[side]):
                if price in capped[side]:  # the guard that drops the rest
                    shipped_rows.append({S.SIDE: side, S.PRICE: price, S.SIZE: 0.0,
                                         S.IS_SNAPSHOT: False, S.KNOWN_TS: 0})
        previous_full = full

    rotted = fold(shipped_rows)
    truth = true_top_n(*states[-1], depth)
    assert len(rotted[BID]) > 10 * depth and len(rotted[ASK]) > 10 * depth, (
        "the defect did not reproduce: the shipped path must accumulate levels"
    )
    assert max(rotted[BID]) >= min(rotted[ASK]), "expected the rotted book to cross"
    # And it fails in the dangerous direction: a stale-low ask is a taker buy
    # filled better than the venue would ever have filled it. That is the
    # +4.7 bps of optimism in tests/fillsim_validation/REPORT.md.
    assert min(rotted[ASK]) < min(truth[ASK]), "expected a stale-low ask as the touch"


def test_a_level_leaving_the_window_gets_an_explicit_removal():
    """The single row the shipped recorder never wrote."""
    differ = BookDiffer(record_depth=2, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1, 98.0: 1}, {101.0: 1}, receipt=EVENT_EPOCH),
                     EVENT_EPOCH)
    # 99.5 arrives and pushes 98.0 out of the top 2.
    rows = differ.normalize(
        make_callback({99.5: 5, 99.0: 1, 98.0: 1}, {101.0: 1}, receipt=EVENT_EPOCH + 1),
        EVENT_EPOCH + 1,
    )
    removals = [r for r in rows if r[S.SIZE] == 0.0]
    assert [(r[S.SIDE], r[S.PRICE]) for r in removals] == [(BID, 98.0)]
    assert differ.recorded_state("KRAKEN", "BTC-USD")[BID] == {99.5: 5.0, 99.0: 1.0}


def test_a_level_the_venue_deletes_outright_is_recorded_as_a_removal():
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1}, {101.0: 1, 102.0: 3}, receipt=EVENT_EPOCH),
                     EVENT_EPOCH)
    rows = differ.normalize(
        make_callback({99.0: 1}, {102.0: 3}, receipt=EVENT_EPOCH + 1), EVENT_EPOCH + 1
    )
    assert [(r[S.SIDE], r[S.PRICE], r[S.SIZE]) for r in rows] == [(ASK, 101.0, 0.0)]


def test_a_zero_size_level_in_the_venue_book_is_treated_as_absent():
    """"Absent" and "size zero" must not be two different things: a reader cannot
    tell them apart, so the recorder must not either."""
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    rows = differ.normalize(
        make_callback({99.0: 1.0, 98.0: 0.0}, {}, receipt=EVENT_EPOCH), EVENT_EPOCH
    )
    assert [r[S.PRICE] for r in rows] == [99.0]


# --------------------------------------------------------------------------
# Snapshots
# --------------------------------------------------------------------------
def test_first_callback_for_an_instrument_is_a_full_snapshot():
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    rows = differ.normalize(
        make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH, delta_present=True),
        EVENT_EPOCH,
    )
    assert all(r[S.IS_SNAPSHOT] for r in rows)
    assert len(rows) == 2


def test_a_venue_snapshot_replaces_the_state_rather_than_diffing_against_it():
    """cryptofeed sets ``delta=None`` on subscribe and on every reconnect, and a
    reconnect means the previous book is not ours any more."""
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)
    rows = differ.normalize(
        make_callback({50.0: 7}, {51.0: 8}, receipt=EVENT_EPOCH + 1, delta_present=False),
        EVENT_EPOCH + 1,
    )
    assert all(r[S.IS_SNAPSHOT] for r in rows)
    assert fold(rows) == {BID: {50.0: 7.0}, ASK: {51.0: 8.0}}


def test_snapshot_cadence_fires_on_feed_time_and_resets():
    differ = BookDiffer(record_depth=None, snapshot_seconds=10.0)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)

    at_9s = differ.normalize(
        make_callback({99.0: 1, 98.0: 4}, {101.0: 2}, receipt=EVENT_EPOCH + 9), EVENT_EPOCH + 9
    )
    assert not any(r[S.IS_SNAPSHOT] for r in at_9s)

    at_11s = differ.normalize(
        make_callback({99.0: 1, 98.0: 4}, {101.0: 2}, receipt=EVENT_EPOCH + 11), EVENT_EPOCH + 11
    )
    assert all(r[S.IS_SNAPSHOT] for r in at_11s) and len(at_11s) == 3

    at_12s = differ.normalize(
        make_callback({99.0: 1, 98.0: 4}, {101.0: 9}, receipt=EVENT_EPOCH + 12), EVENT_EPOCH + 12
    )
    assert not any(r[S.IS_SNAPSHOT] for r in at_12s), "cadence must reset after firing"


def test_cadence_uses_feed_time_not_wall_time(monkeypatch):
    """Replaying a recorded stream must produce the same rows on any machine at
    any speed; a wall clock in here would make the recorder nondeterministic."""
    import time as time_module

    monkeypatch.setattr(time_module, "time", lambda: 0.0)
    differ = BookDiffer(record_depth=None, snapshot_seconds=10.0)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)
    rows = differ.normalize(
        make_callback({99.0: 3}, {101.0: 2}, receipt=EVENT_EPOCH + 100), EVENT_EPOCH + 100
    )
    assert all(r[S.IS_SNAPSHOT] for r in rows)


def test_an_empty_book_does_not_burn_the_cadence_on_a_contentless_snapshot():
    """A snapshot with no rows is invisible to a reader; emitting one and
    resetting the timer would silently skip a real snapshot interval."""
    differ = BookDiffer(record_depth=None, snapshot_seconds=10.0)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)
    empty = differ.normalize(make_callback({}, {}, receipt=EVENT_EPOCH + 11), EVENT_EPOCH + 11)
    assert [(r[S.SIDE], r[S.PRICE], r[S.SIZE]) for r in empty] == [
        (BID, 99.0, 0.0), (ASK, 101.0, 0.0)
    ]
    back = differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH + 12),
                            EVENT_EPOCH + 12)
    assert all(r[S.IS_SNAPSHOT] for r in back)


# --------------------------------------------------------------------------
# Quiet by default
# --------------------------------------------------------------------------
def test_an_unchanged_book_writes_nothing():
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)
    assert differ.normalize(
        make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH + 1), EVENT_EPOCH + 1
    ) == []


def test_churn_below_the_recorded_window_writes_nothing():
    """Deep-book churn outside the recorded depth costs zero rows — this is where
    the storage that the beyond-window adds used to waste comes back."""
    differ = BookDiffer(record_depth=2, snapshot_seconds=None)
    differ.normalize(
        make_callback({99.0: 1, 98.0: 1, 97.0: 1}, {101.0: 1}, receipt=EVENT_EPOCH), EVENT_EPOCH
    )
    rows = differ.normalize(
        make_callback({99.0: 1, 98.0: 1, 97.0: 555, 96.0: 9}, {101.0: 1},
                      receipt=EVENT_EPOCH + 1),
        EVENT_EPOCH + 1,
    )
    assert rows == []


# --------------------------------------------------------------------------
# Contracts: schema, two timestamps, isolation
# --------------------------------------------------------------------------
def test_every_emitted_batch_satisfies_the_book_schema():
    differ = BookDiffer(record_depth=3, snapshot_seconds=5.0)
    for i, (bids, asks) in enumerate(churning_stream(n_steps=40)):
        receipt = EVENT_EPOCH + i * 0.5
        rows = differ.normalize(make_callback(bids, asks, receipt=receipt), receipt)
        if rows:
            S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))


def test_synthesised_removals_carry_this_callbacks_two_timestamps():
    """A removal the recorder computed is knowable NOW, at this callback's
    receipt time. Backdating it to when the level "really" left would be
    lookahead; using the venue clock alone would break the two-timestamp rule."""
    differ = BookDiffer(record_depth=1, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1}, {}, receipt=EVENT_EPOCH, event=EVENT_EPOCH - 1),
                     EVENT_EPOCH)
    receipt = EVENT_EPOCH + 4
    rows = differ.normalize(
        make_callback({99.5: 2}, {}, receipt=receipt, event=receipt - 0.25), receipt
    )
    removal = next(r for r in rows if r[S.SIZE] == 0.0)
    assert removal[S.KNOWN_TS] == pd.Timestamp(receipt, unit="s", tz="UTC")
    assert removal[S.EVENT_TS] == pd.Timestamp(receipt - 0.25, unit="s", tz="UTC")
    assert removal[S.EVENT_TS_IMPUTED] is False
    assert removal[S.EVENT_TS] <= removal[S.KNOWN_TS]


def test_missing_venue_timestamp_is_imputed_explicitly_on_every_row():
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    book = make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH)
    book.timestamp = None
    rows = differ.normalize(book, EVENT_EPOCH)
    assert rows and all(r[S.EVENT_TS_IMPUTED] is True for r in rows)
    assert all(r[S.EVENT_TS] == r[S.KNOWN_TS] for r in rows)


def test_instruments_and_venues_do_not_share_state():
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    a = differ.normalize(
        make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH, symbol="BTC-USD"), EVENT_EPOCH
    )
    b = differ.normalize(
        make_callback({7.0: 1}, {8.0: 2}, receipt=EVENT_EPOCH, symbol="SOL-USD"), EVENT_EPOCH
    )
    assert all(r[S.IS_SNAPSHOT] for r in a + b), "each instrument needs its own base case"
    assert differ.recorded_state("KRAKEN", "BTC-USD")[BID] == {99.0: 1.0}
    assert differ.recorded_state("KRAKEN", "SOL-USD")[BID] == {7.0: 1.0}
    assert differ.recorded_state("BYBIT", "BTC-USD") == {BID: {}, ASK: {}}


def test_record_depth_keeps_the_best_levels_not_an_arbitrary_slice():
    differ = BookDiffer(record_depth=2, snapshot_seconds=None)
    rows = differ.normalize(
        make_callback({97.0: 1, 99.0: 2, 98.0: 3}, {103.0: 1, 101.0: 2, 102.0: 3},
                      receipt=EVENT_EPOCH),
        EVENT_EPOCH,
    )
    state = fold(rows)
    assert sorted(state[BID]) == [98.0, 99.0]
    assert sorted(state[ASK]) == [101.0, 102.0]


def test_an_empty_venue_snapshot_does_not_count_as_a_base():
    """A snapshot with no rows cannot say "restart here", so a reader would keep
    folding levels the reset meant to discard. Re-base on the next callback."""
    differ = BookDiffer(record_depth=None, snapshot_seconds=None)
    differ.normalize(make_callback({99.0: 1}, {101.0: 2}, receipt=EVENT_EPOCH), EVENT_EPOCH)
    assert differ.normalize(
        make_callback({}, {}, receipt=EVENT_EPOCH + 1, delta_present=False), EVENT_EPOCH + 1
    ) == []
    rows = differ.normalize(
        make_callback({50.0: 7}, {51.0: 8}, receipt=EVENT_EPOCH + 2), EVENT_EPOCH + 2
    )
    assert all(r[S.IS_SNAPSHOT] for r in rows)
    assert fold(rows) == {BID: {50.0: 7.0}, ASK: {51.0: 8.0}}


@pytest.mark.parametrize("kwargs", [{"record_depth": 0}, {"snapshot_seconds": 0}])
def test_nonsense_configuration_is_refused_at_construction(kwargs):
    with pytest.raises(ValueError):
        BookDiffer(**kwargs)


# --------------------------------------------------------------------------
# End to end, through the reader that actually consumes this data
# --------------------------------------------------------------------------
def test_the_real_reader_reconstructs_a_coherent_book_at_every_point():
    """``costs.book.book_state`` — the reader an Arena backtest uses — must come
    back uncrossed, at or under the recorded depth, and equal to the truth.

    The shipped stream fails all three on this input: unbounded level counts and
    a crossed touch (see ``test_the_shipped_venue_delta_path_fails_the_same_stream``).
    """
    from costs.book import book_state

    depth = 3
    differ = BookDiffer(record_depth=depth, snapshot_seconds=None)
    rows, truths = [], []
    for i, (bids, asks) in enumerate(churning_stream()):
        receipt = EVENT_EPOCH + i * 0.1
        rows.extend(differ.normalize(make_callback(bids, asks, receipt=receipt), receipt))
        truths.append((pd.Timestamp(receipt, unit="s", tz="UTC"), true_top_n(bids, asks, depth)))

    df = S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))
    for asof, truth in truths:
        state = book_state(df, asof, validate=False)
        assert len(state.bids) <= depth and len(state.asks) <= depth
        assert state.best_bid is not None and state.best_ask is not None
        assert state.best_bid < state.best_ask, f"crossed book at {asof}"
        assert dict(zip(state.bids[S.PRICE], state.bids[S.SIZE])) == truth[BID]
        assert dict(zip(state.asks[S.PRICE], state.asks[S.SIZE])) == truth[ASK]


def test_the_real_reader_recovers_from_a_periodic_snapshot_alone():
    """The point of the cadence: a reader that has lost everything before the
    snapshot — a dropped write batch, a truncated read — still reconstructs."""
    from costs.book import book_state

    differ = BookDiffer(record_depth=3, snapshot_seconds=2.0)
    rows = []
    for i, (bids, asks) in enumerate(churning_stream(n_steps=100)):
        receipt = EVENT_EPOCH + i * 0.1
        rows.extend(differ.normalize(make_callback(bids, asks, receipt=receipt), receipt))

    df = S.validate(S.CHANNEL_BOOK, pd.DataFrame(rows))
    snapshots = df[df[S.IS_SNAPSHOT]]
    assert snapshots[S.KNOWN_TS].nunique() >= 4, "cadence did not produce snapshots"

    last_snap = snapshots[S.KNOWN_TS].max()
    asof = df[S.KNOWN_TS].max()
    full = book_state(df, asof, validate=False)
    truncated = book_state(df[df[S.KNOWN_TS] >= last_snap], asof, validate=False)
    assert full.bids.equals(truncated.bids) and full.asks.equals(truncated.asks)
