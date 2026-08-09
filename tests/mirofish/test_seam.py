"""The market benchmark, read point-in-time from the recorded book.

Every frame here is validated against the real
``cornucopia.recorder.schemas.KALSHI_BOOK_SCHEMA`` before the seam sees it, so
these tests fail if the recording contract changes underneath the harness —
which is the outcome we want, because the market benchmark is only as
trustworthy as its agreement with what the poller actually writes.

The refusals get more attention here than the happy path on purpose. Every
fallback the seam could offer instead of refusing — the last known price, a
one-sided book's single quote, 0.5 — makes the benchmark easier to beat, so
each of them is a way for this harness to flatter itself.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from mirofish import UnusableMarketQuote, quote_at
from mirofish.seam import DEFAULT_MAX_STALENESS
from tests.mirofish.fixtures import (
    CPI_TICKER,
    FED_TICKER,
    T0,
    book_frame,
    simple_book,
    snapshot_rows,
)


def test_the_mid_comes_from_both_sides_of_the_binary():
    """A NO bid of 58c is an offer to sell YES at 42c, so the YES market is 40/42."""
    quote = quote_at(simple_book(yes_bid=40, no_bid=58), CPI_TICKER, T0)
    assert quote.yes_bid_cents == 40
    assert quote.yes_ask_cents == 42
    assert quote.mid_probability == pytest.approx(0.41)
    assert quote.spread_cents == 2


def test_the_full_quote_is_kept_not_just_the_mid():
    """A 40/42 book and a 20/62 book share a mid and are not the same benchmark."""
    tight = quote_at(simple_book(yes_bid=40, no_bid=58), CPI_TICKER, T0)
    wide = quote_at(simple_book(yes_bid=20, no_bid=38), CPI_TICKER, T0)
    assert tight.mid_probability == wide.mid_probability
    assert wide.spread_cents > tight.spread_cents


def test_only_snapshots_known_at_or_before_asof_are_visible():
    """THE point-in-time filter: known_ts, not event_ts, and never the future."""
    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=((40, 10),), no_levels=((58, 10),))
    rows += snapshot_rows(
        CPI_TICKER, T0 + timedelta(minutes=2), yes_levels=((70, 10),), no_levels=((28, 10),)
    )
    book = book_frame(rows)

    early = quote_at(book, CPI_TICKER, T0 + timedelta(minutes=1))
    assert early.yes_bid_cents == 40, "the later snapshot must be invisible"

    later = quote_at(book, CPI_TICKER, T0 + timedelta(minutes=3))
    assert later.yes_bid_cents == 70


def test_levels_are_never_mixed_across_two_snapshots():
    """A book assembled from two moments is a book that never existed."""
    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=((10, 5),), no_levels=((85, 5),))
    rows += snapshot_rows(
        CPI_TICKER, T0 + timedelta(minutes=1), yes_levels=((40, 5),), no_levels=((58, 5),)
    )
    quote = quote_at(book_frame(rows), CPI_TICKER, T0 + timedelta(minutes=2))
    assert (quote.yes_bid_cents, quote.yes_ask_cents) == (40, 42)


def test_the_quote_carries_the_snapshots_own_known_ts():
    """So the record shows how old the benchmark was when the forecast was made."""
    quote = quote_at(simple_book(known_ts=T0), CPI_TICKER, T0 + timedelta(minutes=3))
    assert quote.quote_known_ts.startswith("2026-08-09T12:00:00")


def test_no_snapshot_before_asof_is_refused():
    book = simple_book(known_ts=T0 + timedelta(hours=1))
    with pytest.raises(UnusableMarketQuote) as excinfo:
        quote_at(book, CPI_TICKER, T0)
    assert "at or before" in str(excinfo.value)


def test_an_unknown_contract_is_refused():
    with pytest.raises(UnusableMarketQuote) as excinfo:
        quote_at(simple_book(), FED_TICKER, T0)
    assert "no recorded book rows" in str(excinfo.value)


def test_a_stale_snapshot_is_refused_rather_than_reused():
    """Beyond the staleness limit this is a recording gap, not latency.

    Falling back to it would benchmark the forecast against a price that had
    not been true for hours.
    """
    book = simple_book(known_ts=T0)
    asof = T0 + DEFAULT_MAX_STALENESS + timedelta(minutes=1)
    with pytest.raises(UnusableMarketQuote) as excinfo:
        quote_at(book, CPI_TICKER, asof)
    assert "staleness limit" in str(excinfo.value)

    # The same snapshot inside the window is fine.
    assert quote_at(book, CPI_TICKER, T0 + timedelta(minutes=14)).yes_bid_cents == 40


def test_a_one_sided_book_is_refused():
    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=((40, 10),), no_levels=())
    with pytest.raises(UnusableMarketQuote) as excinfo:
        quote_at(book_frame(rows), CPI_TICKER, T0)
    assert "one-sided" in str(excinfo.value)


def test_an_empty_book_is_refused():
    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=(), no_levels=())
    rows += snapshot_rows(FED_TICKER, T0, yes_levels=((30, 5),), no_levels=((65, 5),))
    with pytest.raises(UnusableMarketQuote):
        quote_at(book_frame(rows), CPI_TICKER, T0)


def test_zero_size_levels_are_not_treated_as_the_top_of_book():
    """The schema permits size >= 0; a level with nothing on it is not a price."""
    rows = snapshot_rows(
        CPI_TICKER, T0, yes_levels=((60, 0), (40, 25)), no_levels=((58, 30),)
    )
    quote = quote_at(book_frame(rows), CPI_TICKER, T0)
    assert quote.yes_bid_cents == 40
    assert quote.depth_yes == 25


def test_a_crossed_book_is_refused():
    """yes_bid 60c with a no_bid of 45c implies a 55c ask — inside the bid."""
    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=((60, 10),), no_levels=((45, 10),))
    with pytest.raises(UnusableMarketQuote) as excinfo:
        quote_at(book_frame(rows), CPI_TICKER, T0)
    assert "crossed or locked" in str(excinfo.value)


def test_depth_at_the_best_level_is_reported():
    rows = snapshot_rows(
        CPI_TICKER, T0, yes_levels=((40, 100), (40, 50), (39, 999)), no_levels=((58, 7),)
    )
    quote = quote_at(book_frame(rows), CPI_TICKER, T0)
    assert quote.depth_yes == 150
    assert quote.depth_no == 7


def test_a_naive_asof_is_refused():
    """"What timezone was that" is the question that makes pre-registration unfalsifiable."""
    from datetime import datetime

    with pytest.raises(ValueError):
        quote_at(simple_book(), CPI_TICKER, datetime(2026, 8, 9, 12, 0, 0))


def test_a_frame_that_is_not_the_recorded_contract_is_rejected():
    """Validation happens at the seam, not three functions downstream."""
    import pandas as pd
    import pandera.errors

    bogus = pd.DataFrame({"symbol": [CPI_TICKER], "price": [40]})
    with pytest.raises((pandera.errors.SchemaError, pandera.errors.SchemaErrors)):
        quote_at(bogus, CPI_TICKER, T0)
