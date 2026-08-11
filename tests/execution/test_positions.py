"""The position book: Arena's accounting, and the gate's view of it.

Two things are being defended here.

**Parity.** The paper adapter's P&L is the Arena's P&L because it is literally
``arena.portfolio``. The numeric tests below are pinned by hand from the fill
sequence rather than read off the implementation, so if the shared accounting
ever changes meaning, this fails here as well as in ``tests/arena`` — which is
the point: the two must not be allowed to drift apart quietly (D-005).

**Fail-closed reporting.** Every place this class could return a convenient
number instead of refusing is tested for the refusal.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from arena.portfolio import Portfolio
from execution.errors import PositionBookError
from execution.positions import PositionBook
from village.orders import PortfolioSnapshot

POD = "victor-paper"
OTHER_POD = "victor-other"
INSTRUMENT = "BTC-USD-PERP"
NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def book():
    return PositionBook(POD)


def test_a_buy_opens_a_position_at_its_fill_price(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0)

    assert book.position(INSTRUMENT) == pytest.approx(2.0)
    assert book.average_price(INSTRUMENT) == pytest.approx(100.0)
    assert book.realized_pnl == 0.0


def test_adding_to_a_position_averages_the_entry(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0)
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=110.0)

    assert book.position(INSTRUMENT) == pytest.approx(4.0)
    assert book.average_price(INSTRUMENT) == pytest.approx(105.0)
    assert book.realized_pnl == 0.0


def test_a_partial_close_realizes_only_the_closed_part(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=4.0, price=100.0)
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=1.0, price=110.0)

    assert book.position(INSTRUMENT) == pytest.approx(3.0)
    # The remaining 3 keep the original entry: a partial close does not re-mark
    # the survivors.
    assert book.average_price(INSTRUMENT) == pytest.approx(100.0)
    assert book.realized_pnl == pytest.approx(10.0)


def test_a_flip_closes_the_old_position_and_re_bases_the_new_one(book):
    """The case that catches sloppy position code: a sell bigger than the long.

    2 long at 100, sell 5 at 110 -> realize 2 * 10 = 20 on the closed part, and
    open 3 short whose entry is the fill price, not the old average.
    """
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0)
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=5.0, price=110.0)

    assert book.position(INSTRUMENT) == pytest.approx(-3.0)
    assert book.average_price(INSTRUMENT) == pytest.approx(110.0)
    assert book.realized_pnl == pytest.approx(20.0)


def test_a_short_that_falls_is_a_profit(book):
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=2.0, price=100.0)
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=90.0)

    assert book.position(INSTRUMENT) == 0.0
    assert book.realized_pnl == pytest.approx(20.0)


def test_fees_only_ever_make_the_day_worse(book):
    """RULES §3 permits cost assumptions to move in one direction. A fee that
    reduced the reported loss would be the other one."""
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=1.0, price=100.0, fee=2.0)
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=1.0, price=110.0, fee=3.0)

    assert book.fees_paid == pytest.approx(5.0)
    assert book.realized_pnl == pytest.approx(10.0 - 5.0)


def test_a_flat_instrument_is_dropped_rather_than_reported_as_zero(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=1.0, price=100.0)
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=1.0, price=100.0)

    assert book.positions() == {}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"side": "sideways", "quantity": 1.0, "price": 100.0},
        {"side": "buy", "quantity": 0.0, "price": 100.0},
        {"side": "buy", "quantity": -1.0, "price": 100.0},
        {"side": "buy", "quantity": float("nan"), "price": 100.0},
        {"side": "buy", "quantity": 1.0, "price": 0.0},
        {"side": "buy", "quantity": 1.0, "price": float("inf")},
        {"side": "buy", "quantity": 1.0, "price": 100.0, "fee": -1.0},
        {"side": "buy", "quantity": 1.0, "price": 100.0, "fee": float("nan")},
    ],
)
def test_a_fill_it_cannot_account_for_is_refused(book, kwargs):
    """A NaN size that reaches the ledger corrupts every later position
    silently. The refusal is what the adapter turns into a rejection."""
    with pytest.raises(PositionBookError):
        book.apply_fill(instrument=INSTRUMENT, **kwargs)

    assert book.positions() == {}
    assert book.realized_pnl == 0.0


# ------------------------------------------------ the gate's view of the book


def test_the_snapshot_is_what_the_gate_asked_for(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0)
    book.refresh_marks({INSTRUMENT: 105.0}, as_of=NOW)

    snapshot = book.snapshot(POD)

    assert isinstance(snapshot, PortfolioSnapshot)
    assert snapshot.pod_id == POD
    assert snapshot.as_of == NOW
    assert snapshot.positions == {INSTRUMENT: 2.0}
    assert snapshot.marks == {INSTRUMENT: 105.0}


def test_an_unmarked_book_refuses_to_produce_a_snapshot(book):
    """A book with no valuation cannot prove an exposure limit is respected.
    The gate turns this raise into ``position_source_unavailable``."""
    with pytest.raises(PositionBookError):
        book.snapshot(POD)


def test_another_pods_book_is_refused(book):
    book.refresh_marks({INSTRUMENT: 100.0}, as_of=NOW)

    with pytest.raises(PositionBookError):
        book.snapshot(OTHER_POD)


def test_refreshing_marks_replaces_rather_than_merges(book):
    """A price that stopped being published must disappear. Merging would keep
    an arbitrarily stale mark alive under a fresh ``as_of``, which is the
    staleness kill quietly defeating itself."""
    book.refresh_marks({INSTRUMENT: 100.0, "ETH-USD-PERP": 3_000.0}, as_of=NOW)
    book.refresh_marks({INSTRUMENT: 101.0}, as_of=NOW)

    assert book.marks() == {INSTRUMENT: 101.0}


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 0.0, -5.0, "100"])
def test_unusable_marks_are_dropped_not_stored(book, bad):
    book.refresh_marks({INSTRUMENT: bad}, as_of=NOW)

    assert book.marks() == {}


def test_starting_a_new_day_resets_the_loss_counter_but_not_the_book(book):
    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0, fee=1.0)
    book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=1.0, price=90.0)
    assert book.realized_pnl == pytest.approx(-11.0)

    book.start_new_day()

    assert book.realized_pnl == 0.0
    assert book.fees_paid == 0.0
    # A new day does not flatten the book.
    assert book.position(INSTRUMENT) == pytest.approx(1.0)
    assert book.average_price(INSTRUMENT) == pytest.approx(100.0)


def test_a_book_needs_a_pod():
    with pytest.raises(PositionBookError):
        PositionBook("")


# ------------------------------------------------- the public portfolio handle


def test_the_portfolio_property_is_the_ledger_this_book_delegates_to(book):
    """The accessor ``bench`` reads instead of ``book._portfolio`` (C6, D-113).

    The claim is identity, not equality: a fill applied through the book must
    be visible on the object the property returned, and vice versa. This fails
    if ``portfolio`` ever returns a copy, a snapshot, or a freshly-built
    ``Portfolio`` — each of which is the second accounting path D-005 forbids,
    and each of which would still satisfy a test that only compared numbers at
    one instant.
    """
    portfolio = book.portfolio
    assert isinstance(portfolio, Portfolio)

    book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=2.0, price=100.0)

    # Read on the handle taken BEFORE the fill: a copy would still be flat.
    assert portfolio.position(INSTRUMENT).qty == pytest.approx(2.0)
    assert portfolio.position(INSTRUMENT).avg_price == pytest.approx(100.0)
    # And the handle taken after is the same object again, not a new copy.
    assert book.portfolio is portfolio


def test_two_books_never_share_a_portfolio():
    """The flip side of the identity claim: one book, one ledger. If this ever
    passed, every pod would be accounting into the same positions."""
    assert PositionBook(POD).portfolio is not PositionBook(OTHER_POD).portfolio
