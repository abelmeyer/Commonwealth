"""Shadow performance: known answers, and the numbers deliberately absent.

Every statistic is checked against a hand-computed value on a synthetic series,
per CLAUDE.md ("tests for every Gamemaker statistic against synthetic cases
with known answers"). The Bench's statistics are not Gamemaker statistics, but
the same rule applies for the same reason: an aggregate nobody has verified by
hand is an aggregate nobody can defend in a kill memo.
"""
from __future__ import annotations

import math

import pytest

from bench.errors import ShadowPerformanceError
from bench.performance import ShadowPerformance, shadow_performance

from tests.bench.conftest import INSTRUMENT, TRIBUTE, make_day

#: Hand-computed reference series. Daily P&L: +100, -50, +30, -80, +100.
#:   sum       = 100
#:   mean      = 20
#:   var(n-1)  = (80² + 70² + 10² + 100² + 80²) / 4 = 27800 / 4 = 6950
#:   stdev     = 83.36666...
#:   sharpe    = 20 / 83.36666 = 0.239904...
#:   cumulative= 100, 50, 80, 0, 100  → peak 100 throughout → max DD = -100
SERIES = (100.0, -50.0, 30.0, -80.0, 100.0)


@pytest.fixture
def reference():
    return [
        make_day(f"2026-08-{3 + index:02d}", realized_pnl=value)
        for index, value in enumerate(SERIES)
    ]


def test_the_totals_are_the_sum_of_the_days(reference):
    performance = shadow_performance(reference)

    assert performance.days == 5
    assert performance.first_date == "2026-08-03"
    assert performance.last_date == "2026-08-07"
    assert performance.cumulative_net_pnl == pytest.approx(100.0)
    assert performance.cumulative_realized_pnl == pytest.approx(100.0)


def test_the_dispersion_matches_the_hand_computation(reference):
    performance = shadow_performance(reference)

    assert performance.mean_daily_pnl == pytest.approx(20.0)
    assert performance.stdev_daily_pnl == pytest.approx(math.sqrt(6950.0))
    assert performance.sharpe_daily == pytest.approx(20.0 / math.sqrt(6950.0))


def test_the_sharpe_is_not_annualised(reference):
    """√252 on a five-day record would turn 0.24 into 3.8 and make a coin flip
    look like a discovery. The day count is on the same object so nobody has to
    go looking for the denominator."""
    performance = shadow_performance(reference)

    assert performance.sharpe_daily < 1.0
    assert performance.days == 5
    assert "UNANNUALISED" in performance.summary_line() or "unannualised" in performance.summary_line()


def test_drawdown_is_measured_from_the_running_peak_in_currency(reference):
    performance = shadow_performance(reference)

    assert performance.max_drawdown == pytest.approx(-100.0)
    assert performance.best_day == pytest.approx(100.0)
    assert performance.worst_day == pytest.approx(-80.0)


def test_the_equity_curve_is_the_cumulative_series(reference):
    performance = shadow_performance(reference)

    assert [value for _, value in performance.equity_curve] == pytest.approx([100, 50, 80, 0, 100])
    assert [date for date, _ in performance.daily_pnl] == [day.date for day in reference]


def test_flat_days_are_excluded_from_the_hit_rate_not_counted_as_losses():
    days = [
        make_day("2026-08-03", realized_pnl=10.0),
        make_day("2026-08-04", realized_pnl=0.0),
        make_day("2026-08-05", realized_pnl=-10.0),
    ]

    performance = shadow_performance(days)

    assert (performance.winning_days, performance.losing_days, performance.flat_days) == (1, 1, 1)
    assert performance.hit_rate == pytest.approx(0.5)


def test_a_single_day_has_no_dispersion_and_says_so():
    performance = shadow_performance([make_day("2026-08-03", realized_pnl=10.0)])

    assert performance.stdev_daily_pnl is None
    assert performance.sharpe_daily is None


def test_a_day_with_no_move_gives_no_sharpe_rather_than_infinity():
    days = [make_day(f"2026-08-{3 + i:02d}", realized_pnl=0.0) for i in range(3)]

    performance = shadow_performance(days)

    assert performance.stdev_daily_pnl == pytest.approx(0.0)
    assert performance.sharpe_daily is None


# ------------------------------------------------------------ completeness


def test_a_calendar_gap_is_counted_not_interpolated():
    days = [make_day("2026-08-03"), make_day("2026-08-07")]

    performance = shadow_performance(days)

    assert performance.days == 2
    assert performance.calendar_days == 5
    assert performance.missing_days == 3
    assert performance.complete is False


def test_an_unmarked_day_makes_the_record_incomplete():
    days = [
        make_day("2026-08-03"),
        make_day(
            "2026-08-04",
            positions=((INSTRUMENT, 1.0),),
            marks=(),
            unmarked_instruments=(INSTRUMENT,),
        ),
    ]

    performance = shadow_performance(days)

    assert performance.unmarked_days == 1
    assert performance.complete is False
    assert "INCOMPLETE" in performance.summary_line()


def test_a_whole_record_is_complete():
    days = [make_day("2026-08-03"), make_day("2026-08-04")]

    assert shadow_performance(days).complete is True


# ------------------------------------------------------------- order flow


def test_the_blocked_rate_counts_both_ways_an_order_fails_to_reach_the_market():
    days = [
        make_day("2026-08-03", orders_unpriceable=2, orders_filled=1),
        make_day("2026-08-04", orders_filled=0, orders_rejected=3, gate_denials=3),
    ]

    performance = shadow_performance(days)

    assert performance.orders_offered == 6
    assert performance.orders_unpriceable == 2
    assert performance.gate_denials == 3
    assert performance.blocked_rate == pytest.approx(5 / 6)


def test_a_record_where_nothing_was_offered_has_no_rate_rather_than_a_zero():
    """None means "not measurable". Zero would read as "nothing was blocked",
    which is the opposite conclusion from the same data."""
    days = [make_day("2026-08-03", orders_offered=0, orders_filled=0)]

    performance = shadow_performance(days)

    assert performance.orders_offered == 0
    assert performance.blocked_rate is None
    assert performance.fill_rate is None
    assert performance.silent_days == 1


def test_days_whose_fills_carried_no_modelled_fee_are_counted():
    days = [
        make_day("2026-08-03", fees_modelled=True, fees=5.0),
        make_day("2026-08-04", fees_modelled=False),
    ]

    performance = shadow_performance(days)

    assert performance.traded_days == 2
    assert performance.fee_modelled_traded_days == 1


# --------------------------------------------------------------- refusals


def test_an_empty_record_is_refused_rather_than_summarised_as_flat():
    with pytest.raises(ShadowPerformanceError, match="no shadow days"):
        shadow_performance([])


def test_two_tributes_cannot_be_pooled():
    days = [make_day("2026-08-03", tribute_id="T-0001"), make_day("2026-08-04", tribute_id="T-0002")]

    with pytest.raises(ShadowPerformanceError, match="more than one tribute"):
        shadow_performance(days)


def test_two_pods_cannot_be_pooled():
    days = [make_day("2026-08-03", pod_id="a"), make_day("2026-08-04", pod_id="b")]

    with pytest.raises(ShadowPerformanceError, match="more than one pod"):
        shadow_performance(days)


def test_a_repeated_date_is_refused_rather_than_collapsed():
    days = [make_day("2026-08-03", realized_pnl=-100.0), make_day("2026-08-03", realized_pnl=-100.0)]

    with pytest.raises(ShadowPerformanceError, match="repeated date"):
        shadow_performance(days)


def test_unsorted_days_are_refused_rather_than_sorted_silently():
    days = [make_day("2026-08-05"), make_day("2026-08-03")]

    with pytest.raises(ShadowPerformanceError, match="not in date order"):
        shadow_performance(days)


def test_only_shadow_days_are_accepted():
    """The RULES §9 boundary — 'benched shadow performance, not stale
    backtests' — as a type check. A backtest result object cannot be summarised
    by this function even by accident."""

    class _BacktestResult:
        sharpe = 3.2
        date = "2026-08-03"

    with pytest.raises(ShadowPerformanceError, match="ShadowDay records only"):
        shadow_performance([_BacktestResult()])


def test_the_summary_line_carries_the_caveats_not_just_the_number(reference):
    line = shadow_performance(reference).summary_line()

    assert "5d shadow" in line
    assert "unannualised" in line
    assert "fees" in line


def test_shadow_performance_is_a_value_with_no_hidden_inputs(reference):
    performance = shadow_performance(reference)

    assert isinstance(performance, ShadowPerformance)
    assert performance.tribute_id == TRIBUTE
    # Recomputing from the same days gives the same object: nothing here reads a
    # clock, a file, or anything else that could differ between two runs.
    assert shadow_performance(reference) == performance
