"""Aggregate parsed ledger rows by category and month, exact-arithmetic."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from bursar.parser import LedgerRow


@dataclass(frozen=True)
class CategoryMonthTotal:
    month: str  # YYYY-MM
    category: str
    total_usd: Decimal
    row_count: int
    has_estimate: bool  # True if any contributing row was an estimate, not invoiced


def aggregate_rows(rows: "list[LedgerRow]") -> "list[CategoryMonthTotal]":
    """Sum ``amount_usd`` per (month, category), in exact Decimal arithmetic.

    Returns totals sorted by month then category, for deterministic output.
    """
    buckets: "dict[tuple[str, str], list[LedgerRow]]" = {}
    for row in rows:
        key = (row.month, row.category)
        buckets.setdefault(key, []).append(row)

    totals = []
    for (month, category), bucket_rows in buckets.items():
        total = sum((r.amount_usd for r in bucket_rows), Decimal("0"))
        totals.append(
            CategoryMonthTotal(
                month=month,
                category=category,
                total_usd=total,
                row_count=len(bucket_rows),
                has_estimate=any(r.is_estimate for r in bucket_rows),
            )
        )

    totals.sort(key=lambda t: (t.month, t.category))
    return totals


def monthly_totals_for_category(
    totals: "list[CategoryMonthTotal]", category: str
) -> "dict[str, Decimal]":
    """Map month -> total_usd for a single category, e.g. the D-012 ``llm_api`` feed."""
    return {t.month: t.total_usd for t in totals if t.category == category}
