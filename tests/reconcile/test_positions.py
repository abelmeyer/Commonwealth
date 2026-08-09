from decimal import Decimal

from reconcile import DiscrepancyCategory, FillRecord, Tolerance, compute_position, reconcile_positions


def fill(venue_fill_id, symbol="BTC-USD", side="buy", qty="1", price="100"):
    return FillRecord(venue_fill_id=venue_fill_id, symbol=symbol, side=side, qty=Decimal(qty), price=Decimal(price))


def test_compute_position_nets_buys_and_sells():
    fills = (
        fill("1", side="buy", qty="3"),
        fill("2", side="sell", qty="1"),
        fill("3", symbol="ETH-USD", side="buy", qty="5"),
    )
    position = compute_position(fills)
    assert position == {"BTC-USD": Decimal("2"), "ETH-USD": Decimal("5")}


def test_clean_positions_reconcile_silently():
    ours = {"BTC-USD": Decimal("2")}
    venue = {"BTC-USD": Decimal("2")}
    assert reconcile_positions(ours, venue) == ()


def test_missing_on_our_side_when_venue_has_nonzero_unknown_symbol():
    ours = {}
    venue = {"BTC-USD": Decimal("1")}
    discrepancies = reconcile_positions(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.MISSING_ON_OUR_SIDE
    assert discrepancies[0].key == "BTC-USD"


def test_missing_on_their_side_when_we_have_nonzero_unknown_symbol():
    ours = {"BTC-USD": Decimal("1")}
    venue = {}
    discrepancies = reconcile_positions(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.MISSING_ON_THEIR_SIDE


def test_absent_symbol_defaulting_to_flat_is_not_a_discrepancy():
    ours = {"BTC-USD": Decimal("0")}
    venue = {}
    assert reconcile_positions(ours, venue) == ()


def test_quantity_mismatch_for_shared_symbol():
    ours = {"BTC-USD": Decimal("2")}
    venue = {"BTC-USD": Decimal("2.5")}
    discrepancies = reconcile_positions(ours, venue)
    assert len(discrepancies) == 1
    assert discrepancies[0].category is DiscrepancyCategory.QUANTITY_MISMATCH
    assert discrepancies[0].key == "BTC-USD"


def test_position_tolerance_suppresses_small_documented_difference():
    ours = {"BTC-USD": Decimal("2.000000")}
    venue = {"BTC-USD": Decimal("2.000001")}
    tol = Tolerance(value=Decimal("0.00001"), reason="dust from venue funding accrual rounding")
    assert reconcile_positions(ours, venue, tolerance=tol) == ()
    assert reconcile_positions(ours, venue) != ()
