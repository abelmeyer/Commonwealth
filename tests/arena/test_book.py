"""BookTracker: tick semantics, level changes, and the one-tick commit lag."""
import pandas as pd
import pytest

from cornucopia.recorder import schemas as S

from arena.book import ASK, BID, BookTracker
from tests.arena.books import ASSET, book_frame, flat_book, stream


def _events(book_ticks=None, trades=None):
    return stream(book_ticks, trades)


def test_levels_read_back_after_the_tick_completes():
    events = _events([flat_book(0), flat_book(1)])
    book = BookTracker()
    for event in events:
        book.observe(event)
    # The last tick is still open; flushing closes it.
    book.flush()
    assert book.size_at(ASSET, BID, 100.0) == 50.0
    assert book.size_at(ASSET, ASK, 101.0) == 50.0
    assert book.best_bid(ASSET) == 100.0
    assert book.best_ask(ASSET) == 101.0


def test_an_open_tick_is_not_readable_until_a_later_event_proves_it_complete():
    """The lag is deliberate and one-directional: information is recognised
    late, never early. Reading a half-assembled tick is what would let a
    strategy see a level that the rest of the tick was about to remove."""
    events = _events([flat_book(0)])
    book = BookTracker()
    book.observe(events[0])  # first row of the only tick
    assert book.size_at(ASSET, BID, 100.0) == 0.0
    book.flush()
    assert book.size_at(ASSET, BID, 100.0) == 50.0


def test_a_trade_at_a_later_ts_commits_the_book_tick_before_it():
    events = _events([flat_book(0)], [(1, "sell", 100.0, 1.0)])
    book = BookTracker()
    committed_on = None
    for event in events:
        update = book.observe(event)
        if update.committed_assets:
            committed_on = event.channel
    assert committed_on == S.CHANNEL_TRADES
    assert book.size_at(ASSET, BID, 100.0) == 50.0


def test_a_new_tick_replaces_the_previous_one_wholesale():
    events = _events([flat_book(0), flat_book(1, bid=99.0, ask=100.5)])
    book = BookTracker()
    for event in events:
        book.observe(event)
    book.flush()
    # The old 100.0 bid was not re-quoted, so it is gone — not carried along
    # as a stale level that a queue model would happily join.
    assert book.size_at(ASSET, BID, 100.0) == 0.0
    assert book.size_at(ASSET, BID, 99.0) == 50.0


def test_level_change_reports_old_and_new_size():
    events = _events(
        [flat_book(0, bid_size=50.0), flat_book(1, bid_size=20.0)]
    )
    book = BookTracker()
    changes = []
    for event in events:
        changes.extend(book.observe(event).changes)
    changes.extend(book.flush().changes)

    shrink = [c for c in changes if c.side == BID and c.price == 100.0 and c.old_size == 50.0]
    assert len(shrink) == 1
    assert shrink[0].new_size == 20.0
    assert shrink[0].decrease == pytest.approx(30.0)


def test_a_level_quoted_at_zero_is_removed_and_reported_as_a_full_decrease():
    events = _events(
        [
            flat_book(0, bid_size=40.0),
            (1, [("bid", 100.0, 0.0), ("ask", 101.0, 50.0)]),
        ]
    )
    book = BookTracker()
    changes = []
    for event in events:
        changes.extend(book.observe(event).changes)
    changes.extend(book.flush().changes)

    assert book.size_at(ASSET, BID, 100.0) == 0.0
    removal = [c for c in changes if c.side == BID and c.old_size == 40.0]
    assert removal[0].new_size == 0.0
    assert removal[0].decrease == pytest.approx(40.0)


def test_a_growing_level_reports_zero_decrease():
    events = _events([flat_book(0, bid_size=10.0), flat_book(1, bid_size=25.0)])
    book = BookTracker()
    changes = []
    for event in events:
        changes.extend(book.observe(event).changes)
    changes.extend(book.flush().changes)

    growth = [c for c in changes if c.side == BID and c.price == 100.0]
    assert growth[0].decrease == 0.0


def test_committed_assets_are_reported_even_when_no_level_changed():
    """A tick that repeats the previous one emits no LevelChange, but the
    queue model's traded-volume accounting window still just closed."""
    events = _events([flat_book(0), flat_book(1)])
    book = BookTracker()
    updates = [book.observe(e) for e in events]
    updates.append(book.flush())

    with_commit = [u for u in updates if u.committed_assets]
    assert with_commit, "the second tick must commit the first"
    second_commit = with_commit[-1]
    assert second_commit.committed_assets == (ASSET,)
    assert second_commit.changes == ()


def test_two_assets_commit_independently():
    frames = {
        S.CHANNEL_BOOK: pd.concat(
            [
                book_frame([flat_book(0), flat_book(1)], asset="A"),
                book_frame([flat_book(0, bid=200.0, ask=201.0)], asset="B"),
            ],
            ignore_index=True,
        )
    }
    from arena.events import build_event_stream

    book = BookTracker()
    for event in build_event_stream(frames):
        book.observe(event)
    book.flush()
    assert book.size_at("A", BID, 100.0) == 50.0
    assert book.size_at("B", BID, 200.0) == 50.0


def test_non_book_channels_do_not_create_levels():
    events = _events(trades=[(0, "buy", 100.0, 1.0)])
    book = BookTracker()
    for event in events:
        book.observe(event)
    book.flush()
    assert book.levels(ASSET, BID) == {}
    assert book.best_bid(ASSET) is None


def test_float_noise_in_a_price_does_not_split_a_level():
    noisy = 100.0 + 1e-13
    events = _events([(0, [("bid", noisy, 30.0), ("ask", 101.0, 5.0)])])
    book = BookTracker()
    for event in events:
        book.observe(event)
    book.flush()
    assert book.size_at(ASSET, BID, 100.0) == 30.0
