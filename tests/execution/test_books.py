"""The book source: one walk, a real cutoff, and a cap that binds.

The claim this file defends is that a synthetic book is not a second, softer
simulator. If it were, every test written against a synthetic book would be
testing code that never runs in anger.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from costs.taker import simulate_taker_fill
from execution.books import (
    RecordedBookSource,
    synthetic_book_frame,
    synthetic_book_source,
)
from execution.errors import BookUnavailable

NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)
EARLIER = NOW - timedelta(seconds=1)
INSTRUMENT = "BTC-USD-PERP"

BIDS = [(49_990.0, 1.0), (49_980.0, 2.0)]
ASKS = [(50_010.0, 1.0), (50_020.0, 2.0)]


@pytest.fixture
def source():
    return synthetic_book_source(
        {INSTRUMENT: {"bids": BIDS, "asks": ASKS}}, known_ts=EARLIER
    )


def test_the_synthetic_path_is_the_recorded_walk(source):
    """The central claim of this module: the synthetic helper builds *data*,
    not a simulator. Its answer must be identical to calling the shared
    ``costs.taker`` walk on the same frame directly.

    If someone ever gives the synthetic path its own fill logic, this fails.
    """
    frame = synthetic_book_frame(INSTRUMENT, bids=BIDS, asks=ASKS, known_ts=EARLIER)
    direct = simulate_taker_fill(frame, side="buy", size=2.5, decision_ts=NOW)

    through_source = source.marketable_fill(INSTRUMENT, "buy", 2.5, NOW)

    assert through_source.filled_size == direct.filled_size
    assert through_source.vwap == direct.vwap
    assert through_source.mid == direct.mid
    assert through_source.slippage_bps == direct.slippage_bps
    assert through_source.levels_walked == direct.levels_walked
    assert through_source.worst_price == direct.worst_price


def test_the_walk_consumes_displayed_depth_only(source):
    """Depth that is not there is not filled at the last price walked. The
    remainder comes back as unfilled — the caller has to see the shortfall."""
    fill = source.marketable_fill(INSTRUMENT, "buy", 10.0, NOW)

    assert fill.filled_size == pytest.approx(3.0)
    assert fill.unfilled_size == pytest.approx(7.0)
    assert fill.vwap == pytest.approx((50_010.0 * 1.0 + 50_020.0 * 2.0) / 3.0)


def test_a_binding_limit_price_trims_the_ladder(source):
    """A buy capped below the second ask level takes the first level only."""
    fill = source.marketable_fill(INSTRUMENT, "buy", 3.0, NOW, limit_price=50_015.0)

    assert fill.filled_size == pytest.approx(1.0)
    assert fill.vwap == pytest.approx(50_010.0)
    # Measured against what was ASKED for, not the trimmed size.
    assert fill.unfilled_size == pytest.approx(2.0)


def test_a_limit_below_the_whole_book_fills_nothing(source):
    fill = source.marketable_fill(INSTRUMENT, "buy", 1.0, NOW, limit_price=49_000.0)

    assert fill.filled_size == 0.0
    assert fill.unfilled_size == pytest.approx(1.0)
    assert fill.vwap is None
    # The mid still comes back: "no fill" and "no market" are different facts.
    assert fill.mid == pytest.approx(50_000.0)


def test_a_sell_limit_trims_from_the_other_side(source):
    fill = source.marketable_fill(INSTRUMENT, "sell", 3.0, NOW, limit_price=49_985.0)

    assert fill.filled_size == pytest.approx(1.0)
    assert fill.vwap == pytest.approx(49_990.0)


def test_the_cutoff_is_known_ts_and_it_bites():
    """The two-timestamp rule, applied to execution: a book that had not yet
    arrived cannot be filled against.

    This is the test that would fail if the cutoff were ever moved to
    ``event_ts`` or dropped — the book below is stamped one second in the
    future relative to the decision.
    """
    source = synthetic_book_source(
        {INSTRUMENT: {"bids": BIDS, "asks": ASKS}}, known_ts=NOW + timedelta(seconds=1)
    )

    fill = source.marketable_fill(INSTRUMENT, "buy", 1.0, NOW)

    assert fill.filled_size == 0.0
    assert fill.mid is None
    assert source.mid(INSTRUMENT, NOW) is None
    # ...and the same book one second later is perfectly fillable, so the
    # emptiness above is the cutoff and not a broken fixture.
    assert source.marketable_fill(INSTRUMENT, "buy", 1.0, NOW + timedelta(seconds=2)).filled_size == 1.0


def test_a_missing_instrument_raises_rather_than_reading_as_an_empty_market(source):
    """``BookUnavailable`` and "the market had nothing" must never be the same
    answer; only one of them is a data outage."""
    with pytest.raises(BookUnavailable):
        source.marketable_fill("DOGE-USD-PERP", "buy", 1.0, NOW)
    with pytest.raises(BookUnavailable):
        source.mid("DOGE-USD-PERP", NOW)


def test_a_one_sided_book_has_no_mid(source):
    one_sided = synthetic_book_source(
        {INSTRUMENT: {"bids": BIDS, "asks": []}}, known_ts=EARLIER
    )

    assert one_sided.mid(INSTRUMENT, NOW) is None


@pytest.mark.parametrize("side,size", [("up", 1.0), ("buy", 0.0), ("buy", -1.0)])
def test_nonsense_requests_raise(source, side, size):
    with pytest.raises(ValueError):
        source.marketable_fill(INSTRUMENT, side, size, NOW)


def test_the_synthetic_frame_is_schema_valid_and_marks_imputation():
    """The frame goes through the canonical pandera schema on the way out, and
    an absent exchange timestamp is flagged imputed exactly as the recorder
    flags it — synthetic data that lies about its own provenance would be worse
    than none."""
    frame = synthetic_book_frame(INSTRUMENT, bids=BIDS, asks=ASKS, known_ts=EARLIER)

    assert len(frame) == len(BIDS) + len(ASKS)
    assert frame["event_ts_imputed"].all()
    assert (frame["known_ts"] == frame["event_ts"]).all()
    # And it is accepted by a source that validates on entry.
    RecordedBookSource({INSTRUMENT: frame}, validate=True)


def test_an_explicit_event_ts_is_not_marked_imputed():
    frame = synthetic_book_frame(
        INSTRUMENT,
        bids=BIDS,
        asks=ASKS,
        known_ts=NOW,
        event_ts=EARLIER,
    )

    assert not frame["event_ts_imputed"].any()
    assert (frame["event_ts"] < frame["known_ts"]).all()
