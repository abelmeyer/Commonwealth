"""Scoring rules against closed-form answers, and the paired tests against traps.

Every statistic here has a hand-checkable value, which is the standard the
Gamemaker statistics are held to (CLAUDE.md: tests for every statistic against
synthetic cases with known answers). The interesting half of the file is the
inference: a paired test that says "significant" on five observations, or on a
sample where every difference is identical, is how a forecasting programme
convinces itself it has an edge.
"""
from __future__ import annotations

import math

import pytest

from mirofish import brier_score, calibration, log_loss, paired_comparison, skill_score
from mirofish.scoring import (
    LOG_LOSS_EPS,
    MIN_EVENTS_FOR_INFERENCE,
    was_clipped,
)


# --- Brier ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "probability,outcome,expected",
    [
        (1.0, 1, 0.0),      # perfect and certain
        (0.0, 0, 0.0),
        (0.0, 1, 1.0),      # the worst possible score
        (0.7, 1, 0.09),
        (0.3, 0, 0.09),     # symmetric
        (0.5, 1, 0.25),     # the no-information forecast
        (0.5, 0, 0.25),
    ],
)
def test_brier_known_values(probability, outcome, expected):
    assert brier_score(probability, outcome) == pytest.approx(expected)


# --- log loss -------------------------------------------------------------------


@pytest.mark.parametrize(
    "probability,outcome,expected",
    [
        (0.5, 1, math.log(2)),
        (0.5, 0, math.log(2)),
        (0.25, 1, math.log(4)),
        (0.25, 0, -math.log(0.75)),
    ],
)
def test_log_loss_known_values(probability, outcome, expected):
    assert log_loss(probability, outcome) == pytest.approx(expected)


def test_log_loss_clips_confident_wrongness_instead_of_returning_infinity():
    """One certain-and-wrong forecast must not swallow the whole aggregate —
    but the clipping is visible, because a record full of it is a record of a
    model claiming certainty."""
    value = log_loss(0.0, 1)
    assert value == pytest.approx(-math.log(LOG_LOSS_EPS))
    assert math.isfinite(value)
    assert was_clipped(0.0) and was_clipped(1.0)
    assert not was_clipped(0.5)


def test_log_loss_punishes_confident_wrongness_far_harder_than_brier():
    """The reason both rules are reported rather than one."""
    brier_gap = brier_score(0.01, 1) - brier_score(0.4, 1)
    logloss_gap = log_loss(0.01, 1) - log_loss(0.4, 1)
    assert brier_gap < 1.0
    assert logloss_gap > 3.0


@pytest.mark.parametrize("bad", [-0.1, 1.1])
def test_scores_reject_non_probabilities(bad):
    with pytest.raises(ValueError):
        brier_score(bad, 1)
    with pytest.raises(ValueError):
        log_loss(bad, 1)


def test_scores_reject_a_non_indicator_outcome():
    with pytest.raises(ValueError):
        brier_score(0.5, 2)


# --- skill ----------------------------------------------------------------------


def test_skill_score_known_values():
    assert skill_score(0.09, 0.18) == pytest.approx(0.5)   # half the error removed
    assert skill_score(0.18, 0.18) == pytest.approx(0.0)   # indistinguishable
    assert skill_score(0.36, 0.18) == pytest.approx(-1.0)  # twice the error


def test_skill_against_a_perfect_benchmark_is_undefined_not_zero():
    """A benchmark with no error leaves no error to remove; inventing a number
    there would put a meaningless value in the report."""
    assert skill_score(0.1, 0.0) is None


# --- paired comparison -----------------------------------------------------------


def constant(value, n):
    return [value] * n


def test_an_identical_forecaster_beats_nothing():
    n = 60
    result = paired_comparison(constant(0.2, n), constant(0.2, n), n_independent_events=n)
    assert result.mean_advantage == 0.0
    assert result.p_value == 1.0
    assert not result.beats_benchmark


def test_a_clearly_better_forecaster_on_enough_events_beats_the_benchmark():
    n = MIN_EVENTS_FOR_INFERENCE + 30
    forecast = [0.05 + 0.001 * i for i in range(n)]
    benchmark = [0.30 + 0.001 * i for i in range(n)]
    result = paired_comparison(forecast, benchmark, n_independent_events=n)

    assert result.mean_advantage == pytest.approx(0.25)
    assert result.ci_low > 0
    assert result.beats_benchmark
    assert result.skill == pytest.approx(1 - result.mean_forecast_score / result.mean_benchmark_score)


def test_the_same_advantage_on_too_few_events_beats_nothing():
    """Five lucky events are not an edge, however large the gap looks."""
    n = 5
    result = paired_comparison(
        [0.05] * n, [0.30] * n, n_independent_events=n
    )
    assert result.mean_advantage == pytest.approx(0.25)
    assert result.underpowered
    assert not result.beats_benchmark


def test_a_worse_forecaster_reports_a_negative_advantage():
    n = 60
    result = paired_comparison(constant(0.30, n), constant(0.10, n), n_independent_events=n)
    assert result.mean_advantage == pytest.approx(-0.20)
    assert not result.beats_benchmark


def test_correlated_events_are_counted_separately_from_forecasts():
    """40 forecasts across 3 events is a 3-event sample, and the test knows it.

    Several D3 contracts settle off one CPI print, so forecast count overstates
    the evidence. The event count is what the verdict reads.
    """
    result = paired_comparison([0.05] * 40, [0.30] * 40, n_independent_events=3)
    assert result.n == 40
    assert result.n_independent_events == 3
    assert result.underpowered
    assert not result.beats_benchmark


def test_an_empty_sample_is_not_an_error_and_not_a_win():
    result = paired_comparison([], [])
    assert result.n == 0
    assert result.p_value == 1.0
    assert not result.beats_benchmark


def test_a_single_observation_is_never_evidence():
    result = paired_comparison([0.01], [0.99], n_independent_events=1)
    assert result.ci_low <= 0 <= result.ci_high
    assert not result.beats_benchmark


def test_mismatched_lengths_are_refused():
    with pytest.raises(ValueError):
        paired_comparison([0.1, 0.2], [0.1])


def test_the_bootstrap_is_reproducible():
    """A seed chosen per run is a seed that can be chosen again until the
    interval looks better."""
    n = 50
    forecast = [0.1 + 0.01 * (i % 7) for i in range(n)]
    benchmark = [0.2 + 0.01 * (i % 5) for i in range(n)]
    first = paired_comparison(forecast, benchmark, n_independent_events=n)
    second = paired_comparison(forecast, benchmark, n_independent_events=n)
    assert (first.ci_low, first.ci_high) == (second.ci_low, second.ci_high)


# --- calibration -------------------------------------------------------------------


def test_a_perfectly_calibrated_forecaster_has_zero_calibration_error():
    probs = [0.5] * 100
    outcomes = [1, 0] * 50
    result = calibration(probs, outcomes)
    assert result.expected_calibration_error == pytest.approx(0.0)


def test_an_overconfident_forecaster_shows_the_gap():
    """Says 0.9, happens 50% of the time."""
    probs = [0.9] * 100
    outcomes = [1, 0] * 50
    result = calibration(probs, outcomes)
    assert result.expected_calibration_error == pytest.approx(0.4)
    assert len(result.bins) == 1
    assert result.bins[0].gap == pytest.approx(0.4)


def test_empty_bins_are_dropped_rather_than_drawn_at_zero():
    """An empty bin is an absence of evidence; reporting it as 0/0 invents a
    miscalibration that was never observed."""
    result = calibration([0.05, 0.95], [0, 1], n_bins=10)
    assert len(result.bins) == 2
    assert result.expected_calibration_error == pytest.approx(0.05)


def test_the_extremes_land_in_the_end_bins():
    result = calibration([0.0, 1.0], [0, 1], n_bins=10)
    lowers = sorted(b.lower for b in result.bins)
    assert lowers[0] == pytest.approx(0.0)
    assert lowers[-1] == pytest.approx(0.9)


def test_calibration_is_not_skill():
    """A forecaster that always says the base rate is perfectly calibrated and
    adds nothing — the reason calibration is reported next to the benchmark
    comparison and never instead of it."""
    probs = [0.3] * 100
    outcomes = [1] * 30 + [0] * 70
    assert calibration(probs, outcomes).expected_calibration_error == pytest.approx(0.0)


def test_calibration_needs_one_outcome_per_probability():
    with pytest.raises(ValueError):
        calibration([0.1, 0.2], [1])
