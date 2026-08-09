from decimal import Decimal

from reconcile import FillRecord, reconcile


def fill(venue_fill_id, symbol="BTC-USD", side="buy", qty="1", price="100"):
    return FillRecord(venue_fill_id=venue_fill_id, symbol=symbol, side=side, qty=Decimal(qty), price=Decimal(price))


def test_clean_fills_and_derived_positions_reconcile_silently():
    ours = (fill("v1", qty="1"), fill("v2", qty="2"))
    venue = (fill("v1", qty="1"), fill("v2", qty="2"))
    report = reconcile(ours, venue)
    assert report.clean is True
    assert report.halt_trading is False


def test_fill_level_defect_surfaces_and_halts():
    ours = (fill("v1", qty="1"),)
    venue = (fill("v1", qty="2"),)
    report = reconcile(ours, venue)
    assert report.halt_trading is True
    assert len(report.fill_discrepancies) == 1
    # net positions also disagree by construction (1 vs 2), so both layers catch it
    assert len(report.position_discrepancies) == 1


def test_position_only_defect_surfaces_via_explicit_override():
    ours = (fill("v1", qty="1"),)
    venue = (fill("v1", qty="1"),)
    report = reconcile(
        ours,
        venue,
        our_positions={"BTC-USD": Decimal("1")},
        venue_positions={"BTC-USD": Decimal("1.5")},
    )
    assert report.fill_discrepancies == ()
    assert len(report.position_discrepancies) == 1
    assert report.halt_trading is True


def test_a_known_planted_defect_is_caught_end_to_end():
    ours = (
        fill("v1", qty="1", price="100"),
        fill("v2", qty="2", price="50"),
        fill("v3", qty="1", price="10"),
    )
    venue = (
        fill("v1", qty="1", price="100"),
        fill("v2", qty="2", price="55"),  # planted price defect
        # v3 missing from venue statement entirely
    )
    report = reconcile(ours, venue)
    assert report.halt_trading is True
    categories = {d.category for d in report.discrepancies}
    assert "price_mismatch" in {c.value for c in categories}
    assert "missing_on_their_side" in {c.value for c in categories}


def test_honest_statement_with_no_defect_ends_clean():
    ours = tuple(fill(f"v{i}", qty=str(i + 1), price="100") for i in range(5))
    venue = tuple(fill(f"v{i}", qty=str(i + 1), price="100") for i in range(5))
    report = reconcile(ours, venue)
    assert report.clean is True
    assert report.to_dict()["halt_trading"] is False
