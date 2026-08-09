from decimal import Decimal

from bursar.gate import GATE_CONSECUTIVE_MONTHS, GATE_THRESHOLD_USD, evaluate_gate


def test_gate_not_tripped_with_no_data():
    status = evaluate_gate({})
    assert status.latest_month is None
    assert status.monthly_run_rate_usd == Decimal("0")
    assert status.consecutive_months_over_threshold == 0
    assert status.gate_tripped is False


def test_gate_not_tripped_below_threshold():
    status = evaluate_gate({"2026-06": Decimal("99.99")})
    assert status.monthly_run_rate_usd == Decimal("99.99")
    assert status.consecutive_months_over_threshold == 0
    assert status.gate_tripped is False


def test_gate_not_tripped_with_only_two_consecutive_months_over():
    status = evaluate_gate(
        {
            "2026-06": Decimal("150"),
            "2026-07": Decimal("150"),
        }
    )
    assert status.consecutive_months_over_threshold == 2
    assert status.gate_tripped is False


def test_gate_trips_at_exactly_three_consecutive_months_over():
    status = evaluate_gate(
        {
            "2026-06": Decimal("101"),
            "2026-07": Decimal("500"),
            "2026-08": Decimal("100.01"),
        }
    )
    assert status.latest_month == "2026-08"
    assert status.monthly_run_rate_usd == Decimal("100.01")
    assert status.consecutive_months_over_threshold == 3
    assert status.gate_tripped is True


def test_gate_streak_broken_by_a_month_at_or_below_threshold():
    status = evaluate_gate(
        {
            "2026-05": Decimal("500"),
            "2026-06": Decimal("100"),  # not strictly over threshold
            "2026-07": Decimal("500"),
            "2026-08": Decimal("500"),
        }
    )
    # streak only counts trailing back from the latest month
    assert status.consecutive_months_over_threshold == 2


def test_gate_streak_broken_by_a_missing_month_gap():
    status = evaluate_gate(
        {
            "2026-06": Decimal("500"),
            # 2026-07 missing entirely
            "2026-08": Decimal("500"),
        }
    )
    assert status.consecutive_months_over_threshold == 1


def test_gate_streak_correctly_crosses_a_year_boundary():
    status = evaluate_gate(
        {
            "2025-11": Decimal("500"),
            "2025-12": Decimal("500"),
            "2026-01": Decimal("500"),
        }
    )
    assert status.consecutive_months_over_threshold == 3
    assert status.gate_tripped is True


def test_default_threshold_and_window_match_d012():
    assert GATE_THRESHOLD_USD == Decimal("100")
    assert GATE_CONSECUTIVE_MONTHS == 3
