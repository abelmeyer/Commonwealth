"""D-012 hardware decision gate: no local-LLM box until the Ledger shows
>$100/mo LLM spend for 3 consecutive months (DECISIONS.md D-012, SPEC §15).

This module only reads already-aggregated monthly ``llm_api`` totals; it
computes the one number the gate needs (current run-rate) plus the trailing
consecutive-months-over-threshold streak, and whether the gate has tripped.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

GATE_THRESHOLD_USD = Decimal("100")
GATE_CONSECUTIVE_MONTHS = 3


@dataclass(frozen=True)
class GateStatus:
    latest_month: "str | None"
    monthly_run_rate_usd: Decimal
    threshold_usd: Decimal
    consecutive_months_required: int
    consecutive_months_over_threshold: int
    gate_tripped: bool


def evaluate_gate(
    monthly_llm_totals: "dict[str, Decimal]",
    threshold_usd: Decimal = GATE_THRESHOLD_USD,
    consecutive_months_required: int = GATE_CONSECUTIVE_MONTHS,
) -> GateStatus:
    """Evaluate the D-012 gate from a ``{month: total_usd}`` map.

    ``month`` keys must be ``YYYY-MM`` strings (that sort chronologically as
    strings). The streak counts consecutive calendar months, trailing back
    from the latest month present, that are strictly over ``threshold_usd``
    — a gap month (no log entry) breaks the streak, since it cannot be
    verified as over threshold.
    """
    if not monthly_llm_totals:
        return GateStatus(
            latest_month=None,
            monthly_run_rate_usd=Decimal("0"),
            threshold_usd=threshold_usd,
            consecutive_months_required=consecutive_months_required,
            consecutive_months_over_threshold=0,
            gate_tripped=False,
        )

    months = sorted(monthly_llm_totals)
    latest_month = months[-1]
    monthly_run_rate = monthly_llm_totals[latest_month]

    streak = 0
    for month in reversed(months):
        expected_month = _shift_month(latest_month, -streak)
        if month != expected_month:
            break
        if monthly_llm_totals[month] > threshold_usd:
            streak += 1
        else:
            break

    gate_tripped = streak >= consecutive_months_required

    return GateStatus(
        latest_month=latest_month,
        monthly_run_rate_usd=monthly_run_rate,
        threshold_usd=threshold_usd,
        consecutive_months_required=consecutive_months_required,
        consecutive_months_over_threshold=streak,
        gate_tripped=gate_tripped,
    )


def _shift_month(month: str, delta: int) -> str:
    """Shift a ``YYYY-MM`` string by ``delta`` calendar months."""
    year, mon = (int(part) for part in month.split("-"))
    index = year * 12 + (mon - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"
