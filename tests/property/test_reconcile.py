"""Reconciliation accounting invariants (SPEC §12).

The dangerous failure in a reconciler is not a wrong discrepancy — somebody
reads that and investigates. It is a *dropped* one: a fill that appears on
neither the matched list nor the discrepancy list, and so is silently declared
fine. SPEC §12 turns a clean report into permission to keep trading ("any
mismatch alerts and halts new orders"), so an under-count of discrepancies is an
over-grant of that permission.

Every property here is therefore a conservation law: what goes in comes out,
categorised, exactly once.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from reconcile.fills import reconcile_fills  # noqa: E402
from reconcile.positions import compute_position, reconcile_positions  # noqa: E402
from reconcile.reconcile import reconcile  # noqa: E402
from reconcile.records import FillRecord  # noqa: E402
from reconcile.report import DiscrepancyCategory  # noqa: E402

pytestmark = pytest.mark.property

SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]

fill_ids = st.text(alphabet="abc123", min_size=1, max_size=3)
symbols = st.sampled_from(SYMBOLS)
sides = st.sampled_from(["buy", "sell"])
amounts = st.decimals(
    min_value=Decimal("0.01"),
    max_value=Decimal("1000"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)


def fills(min_size=0, max_size=6, unique_ids=False):
    record = st.builds(
        FillRecord,
        venue_fill_id=fill_ids,
        symbol=symbols,
        side=sides,
        qty=amounts,
        price=amounts,
    )
    kwargs = {"min_size": min_size, "max_size": max_size}
    if unique_ids:
        kwargs["unique_by"] = lambda fill: fill.venue_fill_id
    return st.lists(record, **kwargs).map(tuple)


positions = st.dictionaries(
    symbols,
    st.decimals(
        min_value=Decimal("-1000"), max_value=Decimal("1000"), places=2,
        allow_nan=False, allow_infinity=False,
    ),
    max_size=3,
)


def _compared(fill):
    """The fields ``reconcile_fills`` actually compares today: qty and price."""
    return (fill.qty, fill.price)


def _identity(fill):
    """The fields ``reconcile/fills.py`` and ``records.py`` DOCUMENT as compared.

    Both module docstrings say "symbol/side/qty/price are compared, never used
    for matching". Only qty and price are — see the strict xfail at the bottom
    of this file and the finding written up in the pull request.
    """
    return (fill.symbol, fill.side, fill.qty, fill.price)


# ----------------------------------------------------------- categorisation


@given(ours=fills(), venues=fills())
def test_every_discrepancy_falls_in_exactly_one_category(ours, venues):
    """The category totals sum to the discrepancy count — no discrepancy is
    uncategorised, none is double-counted, and none carries a category outside
    the declared five."""
    report = reconcile(ours, venues)
    total = sum(len(report.by_category(c)) for c in DiscrepancyCategory)
    assert total == len(report.discrepancies)
    assert len(report.discrepancies) == len(report.fill_discrepancies) + len(
        report.position_discrepancies
    )
    for discrepancy in report.discrepancies:
        assert discrepancy.category in set(DiscrepancyCategory)
        assert discrepancy.detail.strip(), "a discrepancy that does not say what is wrong"


@given(ours=fills(), venues=fills())
def test_every_fill_id_is_accounted_for_exactly_once(ours, venues):
    """The conservation law: each id is either clean or flagged, never neither.

    "Clean" is defined here, independently of the reconciler: an id is clean iff
    it appears exactly once on each side and the compared fields agree. Anything
    else — absent on one side, duplicated on either, or disagreeing — must
    produce at least one discrepancy filed under that id.

    ``_compared`` is qty and price, which is what the reconciler really checks.
    The gap between that and ``_identity`` is a live defect, pinned by
    ``test_a_side_or_symbol_flip_is_reported`` at the bottom of this file; using
    the honest field set here keeps this property about the accounting law
    rather than re-reporting that one finding in every failure message.
    """
    report = reconcile(ours, venues)

    ours_by_id = Counter(f.venue_fill_id for f in ours)
    venues_by_id = Counter(f.venue_fill_id for f in venues)
    all_ids = set(ours_by_id) | set(venues_by_id)

    flagged = {d.key for d in report.fill_discrepancies}
    assert flagged <= all_ids, f"invented keys: {flagged - all_ids}"

    for fill_id in all_ids:
        mine = [f for f in ours if f.venue_fill_id == fill_id]
        theirs = [f for f in venues if f.venue_fill_id == fill_id]
        matched = (
            len(mine) == 1 and len(theirs) == 1 and _compared(mine[0]) == _compared(theirs[0])
        )
        if matched:
            assert fill_id not in flagged, f"{fill_id!r} matched exactly but was flagged"
        else:
            assert fill_id in flagged, f"{fill_id!r} did not match but was not flagged"


@given(ours=fills(), venues=fills())
def test_clean_and_halt_trading_are_exactly_the_absence_of_discrepancies(ours, venues):
    """SPEC §12: any mismatch halts new orders. Not "any serious mismatch"."""
    report = reconcile(ours, venues)
    assert report.clean is (len(report.discrepancies) == 0)
    assert report.halt_trading is (not report.clean)
    as_dict = report.to_dict()
    assert as_dict["halt_trading"] == report.halt_trading
    assert len(as_dict["fill_discrepancies"]) == len(report.fill_discrepancies)
    assert len(as_dict["position_discrepancies"]) == len(report.position_discrepancies)


@given(statement=fills(unique_ids=True))
def test_a_statement_reconciled_against_itself_is_clean(statement):
    """The identity case. A reconciler that flags matching statements would be
    ignored within a week, which is the same outcome as one that flags nothing.
    """
    report = reconcile(statement, statement)
    assert report.clean, [d.detail for d in report.discrepancies]
    assert not report.halt_trading


@given(ours=fills(), venues=fills())
def test_swapping_the_two_sides_mirrors_the_report(ours, venues):
    """Reconciliation is symmetric up to the name of the side that is missing.

    An asymmetry here would mean the reconciler trusts one statement more than
    the other, which is exactly the assumption it exists to avoid making.
    """
    forward = reconcile(ours, venues)
    backward = reconcile(venues, ours)

    def count(report, category):
        return len(report.by_category(category))

    assert count(forward, DiscrepancyCategory.MISSING_ON_OUR_SIDE) == count(
        backward, DiscrepancyCategory.MISSING_ON_THEIR_SIDE
    )
    assert count(forward, DiscrepancyCategory.MISSING_ON_THEIR_SIDE) == count(
        backward, DiscrepancyCategory.MISSING_ON_OUR_SIDE
    )
    for category in (
        DiscrepancyCategory.QUANTITY_MISMATCH,
        DiscrepancyCategory.PRICE_MISMATCH,
        DiscrepancyCategory.DUPLICATE,
    ):
        assert count(forward, category) == count(backward, category)
    assert forward.clean == backward.clean


# -------------------------------------------------------------- positions


@given(statement=fills())
def test_computed_positions_conserve_signed_quantity(statement):
    """Netting loses no quantity: the sum over symbols equals the sum over fills.

    Exact ``Decimal`` arithmetic is the reason this can be an equality rather
    than a tolerance — SPEC §12 requires it, and a float sum here would make
    this property untestable and the reconciler untrustworthy at the same time.
    """
    computed = compute_position(statement)
    assert sum(computed.values(), Decimal("0")) == sum(
        (f.signed_qty for f in statement), Decimal("0")
    )
    for symbol in set(f.symbol for f in statement):
        expected = sum(
            (f.signed_qty for f in statement if f.symbol == symbol), Decimal("0")
        )
        assert computed[symbol] == expected
    assert set(computed) == set(f.symbol for f in statement)


@given(ours=positions, venues=positions)
def test_each_symbol_produces_at_most_one_position_discrepancy(ours, venues):
    """One symbol, one verdict. A symbol reported twice would double-count the
    break and make the report's own totals unreadable."""
    discrepancies = reconcile_positions(ours, venues)
    keys = [d.key for d in discrepancies]
    assert len(keys) == len(set(keys))
    assert set(keys) <= set(ours) | set(venues)


@given(ours=positions, venues=positions)
def test_a_position_is_flagged_exactly_when_the_two_sides_disagree(ours, venues):
    """Including the absent-side case: a symbol missing from one side is a
    disagreement unless the implied position is exactly flat."""
    discrepancies = reconcile_positions(ours, venues)
    flagged = {d.key for d in discrepancies}
    for symbol in set(ours) | set(venues):
        mine = ours.get(symbol, Decimal("0"))
        theirs = venues.get(symbol, Decimal("0"))
        assert (symbol in flagged) is (mine != theirs), (
            f"{symbol}: ours={mine} venue={theirs} flagged={symbol in flagged}"
        )


@given(statement=fills(unique_ids=True), permutation=st.randoms(use_true_random=False))
def test_the_verdict_does_not_depend_on_the_order_of_the_fills(statement, permutation):
    """A statement is a set of trades, not a sequence of them.

    Venue statements arrive in whatever order the venue felt like; if the
    reconciler's verdict depended on that order, a clean reconciliation would be
    partly luck. This also pins the two instruments together: the derived
    positions must be identical too, since they are summed from the same trades.
    """
    shuffled = list(statement)
    permutation.shuffle(shuffled)
    shuffled = tuple(shuffled)

    assert reconcile(statement, shuffled).clean
    assert reconcile(shuffled, statement).clean
    assert compute_position(shuffled) == compute_position(statement)


@given(statement=fills(unique_ids=True), extra=fills(min_size=1, max_size=3))
def test_a_trade_on_only_one_side_is_always_caught(statement, extra):
    """The core reconciliation failure: one side has a trade the other does not.

    Asserted in both directions — a reconciler that only noticed *our* missing
    trades would never catch a venue booking a fill we never sent.
    """
    known_ids = {f.venue_fill_id for f in statement}
    unmatched = tuple(f for f in extra if f.venue_fill_id not in known_ids)
    if not unmatched:
        return

    ours_extra = reconcile(statement + unmatched, statement)
    theirs_extra = reconcile(statement, statement + unmatched)
    assert not ours_extra.clean and ours_extra.halt_trading
    assert not theirs_extra.clean and theirs_extra.halt_trading


# ------------------------------------------------------- the open finding


SIDE_AND_SYMBOL_UNCHECKED = (
    "FOUND BY THIS SUITE, NOT YET FIXED: reconcile_fills compares only qty and "
    "price. A fill booked as a BUY on our side and a SELL on the venue's — same "
    "venue_fill_id, same qty, same price — reconciles clean, and so does one "
    "booked against a different symbol. Both modules document the opposite "
    "('symbol/side/qty/price are compared'). A side flip is a 2x position error "
    "and there is no DiscrepancyCategory to report it in, so fixing it is a "
    "design call for the owner of reconcile/ — Track AM owns tests/property "
    "only and does not edit packages. Strict xfail: this flips to a FAILING "
    "XPASS the moment it is fixed, which is the reminder to delete it."
)


@pytest.mark.xfail(strict=True, reason=SIDE_AND_SYMBOL_UNCHECKED)
@given(
    fill_id=fill_ids,
    symbol=symbols,
    other_symbol=symbols,
    side=sides,
    qty=amounts,
    price=amounts,
)
def test_a_side_or_symbol_flip_is_reported(fill_id, symbol, other_symbol, side, qty, price):
    """The same trade, booked differently on the two sides, must not reconcile.

    SPEC §12 makes a clean report the permission to keep trading ("any mismatch
    alerts and halts new orders"). This is a mismatch that does not alert: with
    stated positions supplied — the case the ``reconcile`` docstring calls out
    as what a venue statement commonly gives — nothing derives the position from
    the fills, so nothing else catches it either.
    """
    ours = (FillRecord(fill_id, symbol, side, qty, price),)
    flipped_side = "sell" if side == "buy" else "buy"
    theirs = (FillRecord(fill_id, other_symbol, flipped_side, qty, price),)

    assert _identity(ours[0]) != _identity(theirs[0])
    assert reconcile_fills(ours, theirs), "a side/symbol flip produced no discrepancy"
