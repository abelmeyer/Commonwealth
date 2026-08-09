from decimal import Decimal

from bursar.aggregate import aggregate_rows, monthly_totals_for_category
from bursar.parser import LedgerRow


def _row(month, category, amount, day="01", is_estimate=False):
    return LedgerRow(
        source_file="fake.md",
        line_no=1,
        date=f"{month}-{day}",
        month=month,
        category=category,
        amount_usd=Decimal(amount),
        is_estimate=is_estimate,
        notes="",
    )


def test_aggregate_sums_exactly_by_month_and_category():
    rows = [
        _row("2026-08", "llm_api", "15.10"),
        _row("2026-08", "llm_api", "0.90"),
        _row("2026-08", "infra", "6"),
        _row("2026-09", "llm_api", "100"),
    ]
    totals = aggregate_rows(rows)

    by_key = {(t.month, t.category): t for t in totals}
    assert by_key[("2026-08", "llm_api")].total_usd == Decimal("16.00")
    assert by_key[("2026-08", "llm_api")].row_count == 2
    assert by_key[("2026-08", "infra")].total_usd == Decimal("6")
    assert by_key[("2026-09", "llm_api")].total_usd == Decimal("100")


def test_aggregate_is_sorted_by_month_then_category():
    rows = [
        _row("2026-09", "llm_api", "1"),
        _row("2026-08", "infra", "1"),
        _row("2026-08", "llm_api", "1"),
    ]
    totals = aggregate_rows(rows)
    assert [(t.month, t.category) for t in totals] == [
        ("2026-08", "infra"),
        ("2026-08", "llm_api"),
        ("2026-09", "llm_api"),
    ]


def test_has_estimate_true_if_any_contributing_row_is_estimate():
    rows = [
        _row("2026-08", "llm_api", "10", is_estimate=True),
        _row("2026-08", "llm_api", "5", is_estimate=False),
    ]
    totals = aggregate_rows(rows)
    assert totals[0].has_estimate is True


def test_has_estimate_false_when_all_invoiced():
    rows = [_row("2026-08", "llm_api", "10", is_estimate=False)]
    totals = aggregate_rows(rows)
    assert totals[0].has_estimate is False


def test_empty_rows_yields_empty_totals():
    assert aggregate_rows([]) == []


def test_monthly_totals_for_category_filters_and_maps():
    rows = [
        _row("2026-08", "llm_api", "16"),
        _row("2026-08", "infra", "6"),
        _row("2026-09", "llm_api", "100"),
    ]
    totals = aggregate_rows(rows)
    llm = monthly_totals_for_category(totals, "llm_api")
    assert llm == {"2026-08": Decimal("16"), "2026-09": Decimal("100")}
