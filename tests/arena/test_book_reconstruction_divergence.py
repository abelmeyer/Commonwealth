"""Two book reconstructions, one recorder contract, different answers.

**This file pins a DEFECT, not a design.** It was written while wiring the
SPEC §6 L2 walk into the Arena (D-122 defect 2) and is the reason that walk
finds nothing on real data.

``cornucopia.recorder.schemas.BOOK_SCHEMA`` documents one contract, which
``costs.book.book_state`` implements: rows flagged ``is_snapshot`` replace
the book, every later row is a delta in which the latest size for a
``(side, price)`` wins and ``size == 0`` removes the level.
``arena.book.BookTracker`` implements a different one — every row sharing a
``known_ts`` forms a tick, and a tick replaces the previous tick's levels
wholesale.

The two agree exactly on the shape ``tools.synth_market_data.generate_book``
produces (a full ladder under one timestamp per tick), which is why no test
has ever caught this. They disagree completely on the shape the real
recorder writes — one level update per timestamp — where the tick-replace
reading throws the rest of the book away on every row.

Nothing here is asserted as correct. The point is that the disagreement is
recorded, reproducible, and impossible to lose: an integrator changing
either reconstruction will land on this file.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.book import ASK, BID, BookTracker
from arena.events import build_event_stream
from costs.book import book_state
from cornucopia.recorder import schemas as S

from tests.arena import books as B

VENUE = "SYNTH"


def _delta_frame(rows):
    """A recorder-shaped delta frame: ONE level update per ``known_ts``.

    ``(seconds, side, price, size)``. The first row is the snapshot that
    opens the book, exactly as the recorder writes one on (re)connect.
    """
    out = []
    for i, (seconds, side, price, size) in enumerate(rows):
        ts = B.t(seconds)
        out.append(
            {
                S.VENUE: VENUE,
                S.SYMBOL: B.ASSET,
                S.EVENT_TS: ts,
                S.KNOWN_TS: ts,
                S.EVENT_TS_IMPUTED: False,
                S.SIDE: side,
                S.PRICE: float(price),
                S.SIZE: float(size),
                S.IS_SNAPSHOT: i == 0,
            }
        )
    return S.validate(S.CHANNEL_BOOK, pd.DataFrame(out))


#: Open with a bid, add an ask, then update each side once — four rows at
#: four timestamps, which is what ~74,000 distinct timestamps over 90,249
#: recorded BTC-USD rows actually looks like.
DELTAS = [
    (0, "bid", 99.0, 5.0),
    (1, "ask", 101.0, 4.0),
    (2, "bid", 99.5, 3.0),
    (3, "ask", 100.5, 2.0),
]


def _tracked(frame):
    tracker = BookTracker()
    for event in build_event_stream({S.CHANNEL_BOOK: frame}):
        tracker.observe(event)
    tracker.flush()
    return tracker


def test_the_two_reconstructions_disagree_on_a_recorder_shaped_delta_feed():
    """The defect, in four rows.

    ``costs.book`` accumulates the deltas into a two-sided book with two
    levels a side. ``arena.book`` treats the last row as a complete tick and
    ends holding one ask and nothing else — so no mid, no touch, no ladder
    to walk, and a queue model with nothing to queue behind.
    """
    frame = _delta_frame(DELTAS)

    reference = book_state(frame, B.t(10))
    assert reference.best_bid == pytest.approx(99.5)
    assert reference.best_ask == pytest.approx(100.5)
    assert len(reference.bids) == 2 and len(reference.asks) == 2

    tracker = _tracked(frame)
    assert tracker.levels(B.ASSET, BID) == {}
    assert tracker.levels(B.ASSET, ASK) == {100.5: 2.0}
    assert tracker.best_bid(B.ASSET) is None
    assert tracker.view().spread(B.ASSET) is None


def test_they_agree_where_every_tick_carries_the_whole_ladder():
    """Which is exactly the synthetic shape every existing test uses.

    Stated so the divergence is not mistaken for "arena.book is simply
    broken": on the data it has always been tested against it is right, and
    that is precisely why nothing caught it.
    """
    levels = [("bid", 99.0, 5.0), ("bid", 98.5, 4.0), ("ask", 101.0, 3.0), ("ask", 101.5, 2.0)]
    frame = B.book_frame([(0, levels), (1, levels)])

    reference = book_state(frame, B.t(10))
    tracker = _tracked(frame)

    assert tracker.best_bid(B.ASSET) == pytest.approx(reference.best_bid)
    assert tracker.best_ask(B.ASSET) == pytest.approx(reference.best_ask)
    assert tracker.levels(B.ASSET, BID) == {99.0: 5.0, 98.5: 4.0}


def test_a_removal_delta_is_read_the_same_way_by_both():
    """One thing they do agree on: ``size == 0`` deletes a level.

    Recorded here so a future fix can tell which behaviours it must
    preserve from the ones it must change.
    """
    frame = _delta_frame(DELTAS + [(4, "ask", 100.5, 0.0)])
    assert book_state(frame, B.t(10)).depth_at(ASK, 100.5) == 0.0
    assert _tracked(frame).size_at(B.ASSET, ASK, 100.5) == 0.0
