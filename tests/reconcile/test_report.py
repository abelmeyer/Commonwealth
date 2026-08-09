from reconcile import Discrepancy, DiscrepancyCategory, ReconciliationReport


def make_discrepancy(category=DiscrepancyCategory.QUANTITY_MISMATCH, key="v1"):
    return Discrepancy(category=category, symbol="BTC-USD", key=key, detail="detail")


def test_empty_report_is_clean_and_does_not_halt():
    report = ReconciliationReport()
    assert report.clean is True
    assert report.halt_trading is False
    assert report.discrepancies == ()


def test_any_fill_discrepancy_halts_trading():
    report = ReconciliationReport(fill_discrepancies=(make_discrepancy(),))
    assert report.clean is False
    assert report.halt_trading is True


def test_any_position_discrepancy_halts_trading():
    report = ReconciliationReport(position_discrepancies=(make_discrepancy(),))
    assert report.clean is False
    assert report.halt_trading is True


def test_discrepancies_is_union_of_both():
    fill_d = make_discrepancy(key="fill")
    pos_d = make_discrepancy(key="pos")
    report = ReconciliationReport(fill_discrepancies=(fill_d,), position_discrepancies=(pos_d,))
    assert report.discrepancies == (fill_d, pos_d)


def test_by_category_filters():
    qty = make_discrepancy(category=DiscrepancyCategory.QUANTITY_MISMATCH, key="a")
    price = make_discrepancy(category=DiscrepancyCategory.PRICE_MISMATCH, key="b")
    report = ReconciliationReport(fill_discrepancies=(qty, price))
    assert report.by_category(DiscrepancyCategory.QUANTITY_MISMATCH) == (qty,)
    assert report.by_category(DiscrepancyCategory.DUPLICATE) == ()


def test_to_dict_is_structured_and_json_shaped():
    d = make_discrepancy()
    report = ReconciliationReport(fill_discrepancies=(d,))
    payload = report.to_dict()
    assert payload == {
        "clean": False,
        "halt_trading": True,
        "fill_discrepancies": [
            {
                "category": "quantity_mismatch",
                "symbol": "BTC-USD",
                "key": "v1",
                "detail": "detail",
            }
        ],
        "position_discrepancies": [],
    }
