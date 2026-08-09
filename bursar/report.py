"""Mission Control-consumable summary of the Ledger.

Produces plain dict/list structures (no Decimal leakage into floats, no
markdown) so ``mission_control`` can render them directly without importing
``bursar`` internals.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from bursar.aggregate import CategoryMonthTotal, aggregate_rows, monthly_totals_for_category
from bursar.gate import GateStatus, evaluate_gate
from bursar.parser import ParseError, parse_ledger_dir


def _to_str(amount: Decimal) -> str:
    return format(amount, "f")


def mission_control_summary(ledger_dir: "str | Path") -> dict:
    """Parse ``ledger_dir`` and build the full summary Mission Control needs.

    Returns a JSON-serializable dict:
      - ``rows``: category/month totals (amounts as decimal strings)
      - ``gate``: the D-012 hardware gate status
      - ``errors``: malformed log lines, reported not dropped
    """
    rows, errors = parse_ledger_dir(ledger_dir)
    totals = aggregate_rows(rows)
    llm_monthly = monthly_totals_for_category(totals, "llm_api")
    gate = evaluate_gate(llm_monthly)

    return {
        "rows": [_category_month_total_to_dict(t) for t in totals],
        "gate": _gate_status_to_dict(gate),
        "errors": [_parse_error_to_dict(e) for e in errors],
    }


def _category_month_total_to_dict(total: CategoryMonthTotal) -> dict:
    return {
        "month": total.month,
        "category": total.category,
        "total_usd": _to_str(total.total_usd),
        "row_count": total.row_count,
        "has_estimate": total.has_estimate,
    }


def _gate_status_to_dict(gate: GateStatus) -> dict:
    return {
        "latest_month": gate.latest_month,
        "monthly_run_rate_usd": _to_str(gate.monthly_run_rate_usd),
        "threshold_usd": _to_str(gate.threshold_usd),
        "consecutive_months_required": gate.consecutive_months_required,
        "consecutive_months_over_threshold": gate.consecutive_months_over_threshold,
        "gate_tripped": gate.gate_tripped,
    }


def _parse_error_to_dict(error: ParseError) -> dict:
    return {
        "source_file": error.source_file,
        "line_no": error.line_no,
        "raw_line": error.raw_line,
        "reason": error.reason,
    }
