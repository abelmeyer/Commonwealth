from decimal import Decimal

from reconcile import DiscrepancyCategory, FillRecord, Tolerance, reconcile_fills


def fill(venue_fill_id, symbol="BTC-USD", side="buy", qty="1", price="100"):
    return FillRecord(venue_fill_id=venue_fill_id, symbol=symbol, side=side, qty=Decimal(qty), price=Decimal(price))


def test_clean_statement_reconciles_silently():
    ours = (fill("v1"), fill("v2", qty="2", price="50"))
    venue = (fill("v1"), fill("v2", qty="2", price="50"))
    assert reconcile_fills(ours, venue) == ()


def test_missing_on_our_side():
    ours = ()
    venue = (fill("v1"),)
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.MISSING_ON_OUR_SIDE
    assert discrepancies[0].key == "v1"
    assert discrepancies[0].symbol == "BTC-USD"


def test_missing_on_their_side():
    ours = (fill("v1"),)
    venue = ()
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.MISSING_ON_THEIR_SIDE
    assert discrepancies[0].key == "v1"


def test_quantity_mismatch():
    ours = (fill("v1", qty="1"),)
    venue = (fill("v1", qty="1.5"),)
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.QUANTITY_MISMATCH
    assert "1" in discrepancies[0].detail and "1.5" in discrepancies[0].detail


def test_price_mismatch():
    ours = (fill("v1", price="100"),)
    venue = (fill("v1", price="101"),)
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.PRICE_MISMATCH


def test_both_quantity_and_price_mismatch_reported_separately():
    ours = (fill("v1", qty="1", price="100"),)
    venue = (fill("v1", qty="2", price="101"),)
    discrepancies = reconcile_fills(ours, venue)
    categories = {d.category for d in discrepancies}
    assert categories == {DiscrepancyCategory.QUANTITY_MISMATCH, DiscrepancyCategory.PRICE_MISMATCH}


def test_duplicate_on_our_side():
    ours = (fill("v1"), fill("v1"))
    venue = (fill("v1"),)
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.DUPLICATE
    assert "our record" in discrepancies[0].detail


def test_duplicate_on_venue_side():
    ours = (fill("v1"),)
    venue = (fill("v1"), fill("v1"))
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.DUPLICATE
    assert "venue statement" in discrepancies[0].detail


def test_duplicate_on_both_sides_flags_both():
    ours = (fill("v1"), fill("v1"))
    venue = (fill("v1"), fill("v1"), fill("v1"))
    discrepancies = reconcile_fills(ours, venue)
    assert len(discrepancies) == 2
    assert all(d.category is DiscrepancyCategory.DUPLICATE for d in discrepancies)


def test_all_categories_detected_together_across_multiple_fills():
    ours = (
        fill("clean"),
        fill("qty_bad", qty="1"),
        fill("price_bad", price="10"),
        fill("only_ours"),
        fill("dup_ours"),
        fill("dup_ours"),
    )
    venue = (
        fill("clean"),
        fill("qty_bad", qty="2"),
        fill("price_bad", price="20"),
        fill("only_venue"),
        fill("dup_ours"),
    )
    discrepancies = reconcile_fills(ours, venue)
    categories = {d.category for d in discrepancies}
    assert categories == {
        DiscrepancyCategory.QUANTITY_MISMATCH,
        DiscrepancyCategory.PRICE_MISMATCH,
        DiscrepancyCategory.MISSING_ON_OUR_SIDE,
        DiscrepancyCategory.MISSING_ON_THEIR_SIDE,
        DiscrepancyCategory.DUPLICATE,
    }


def test_qty_tolerance_suppresses_small_documented_difference():
    ours = (fill("v1", qty="1.000000"),)
    venue = (fill("v1", qty="1.000001"),)
    tol = Tolerance(value=Decimal("0.00001"), reason="venue statement rounds to 1e-5")
    assert reconcile_fills(ours, venue, qty_tolerance=tol) == ()
    assert reconcile_fills(ours, venue) != ()


def test_price_tolerance_suppresses_small_documented_difference():
    ours = (fill("v1", price="100.00"),)
    venue = (fill("v1", price="100.01"),)
    tol = Tolerance(value=Decimal("0.01"), reason="venue statement rounds to cent")
    assert reconcile_fills(ours, venue, price_tolerance=tol) == ()
    assert reconcile_fills(ours, venue) != ()
