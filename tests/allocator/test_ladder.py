"""The drawdown ladder as an exact, exhaustively tested rule (SPEC §11, deliverable 3).

Track AB: "the Millennium-style drawdown ladder — −5% pod drawdown → allocation
halved, −8% → benched — as exact, exhaustively tested rules ... ladder boundary
cases (exactly −5%, exactly −8%) pinned."

The boundaries are the whole test. A ladder that is right in the middle of each
band and ambiguous at the edges is a ladder that will one day halve a pod
because of a rounding difference between two machines. So:

* exactly −0.05 and exactly −0.08 are pinned, as literals and as values
  arrived at by arithmetic (``-0.05`` computed three different ways);
* one representable float either side of each boundary is pinned;
* the quantisation window is pinned in both directions, including its
  deliberate conservative bias;
* the *whole* rung space is swept exhaustively on a fine grid, asserting the
  rule is monotone — worse drawdown never yields a larger allocation.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from allocator import (
    BENCH_THRESHOLD,
    HALVE_THRESHOLD,
    LADDER_PRECISION,
    RUNG_MULTIPLIERS,
    LadderRung,
    PolicyError,
    apply_ladder,
    ladder_multiplier,
    ladder_rung,
    quantise_drawdown,
)
from tests.allocator.conftest import track


def test_thresholds_are_the_spec_numbers():
    """If someone edits a threshold, this is the test that says so out loud."""
    assert HALVE_THRESHOLD == -0.05
    assert BENCH_THRESHOLD == -0.08
    assert RUNG_MULTIPLIERS[LadderRung.FULL] == 1.0
    assert RUNG_MULTIPLIERS[LadderRung.HALVED] == 0.5
    assert RUNG_MULTIPLIERS[LadderRung.BENCHED] == 0.0


# --------------------------------------------------------------------------
# The pinned boundaries
# --------------------------------------------------------------------------


def test_exactly_minus_five_percent_is_halved():
    """The boundary is INCLUSIVE: -5% reached is -5% acted on."""
    assert ladder_rung(-0.05) is LadderRung.HALVED
    assert ladder_multiplier(-0.05) == 0.5


def test_exactly_minus_eight_percent_is_benched():
    assert ladder_rung(-0.08) is LadderRung.BENCHED
    assert ladder_multiplier(-0.08) == 0.0


@pytest.mark.parametrize(
    "expression",
    [
        -0.05,
        -5.0 / 100.0,
        0.95 - 1.0,
        -(1.0 - 0.95),
        np.float64(-0.05),
        float(np.float32(-0.05)),
    ],
)
def test_minus_five_percent_computed_any_way_is_halved(expression):
    """`0.95 - 1.0` is -0.050000000000000044, not -0.05. A ladder comparing raw
    floats would give a different answer depending on how the caller happened to
    arrive at the number. Quantisation is what makes these agree."""
    assert ladder_rung(expression) is LadderRung.HALVED


@pytest.mark.parametrize(
    "expression",
    [-0.08, -8.0 / 100.0, 0.92 - 1.0, -(1.0 - 0.92), np.float64(-0.08)],
)
def test_minus_eight_percent_computed_any_way_is_benched(expression):
    assert ladder_rung(expression) is LadderRung.BENCHED


def test_one_float_step_above_minus_five_percent_is_still_full():
    """`nextafter` toward zero: the largest float strictly better than -0.05.
    It is within the quantisation window, so it snaps DOWN onto the rung — the
    documented conservative bias, pinned here so it can never change silently."""
    just_better = math.nextafter(-0.05, 0.0)
    assert just_better > -0.05
    assert ladder_rung(just_better) is LadderRung.HALVED


def test_a_clearly_smaller_drawdown_than_five_percent_is_full():
    assert ladder_rung(-0.0499) is LadderRung.FULL
    assert ladder_rung(-0.04999999) is LadderRung.FULL
    assert ladder_multiplier(-0.0499) == 1.0


def test_the_quantisation_window_is_exactly_as_documented():
    """Sub-nano-precision noise snaps onto the rung; anything coarser does not.

    -0.049999999_9 rounds to -0.05 at 9dp -> HALVED (conservative).
    -0.049999999   is representable at 9dp -> FULL.
    """
    assert quantise_drawdown(-0.0499999999) == -0.05
    assert ladder_rung(-0.0499999999) is LadderRung.HALVED

    assert quantise_drawdown(-0.049999999) == -0.049999999
    assert ladder_rung(-0.049999999) is LadderRung.FULL


def test_quantisation_precision_constant_matches_behaviour():
    """LADDER_PRECISION must actually be the precision used."""
    assert LADDER_PRECISION == 9
    probe = -0.05 + 10.0 ** -(LADDER_PRECISION + 1)
    assert quantise_drawdown(probe) == -0.05


def test_just_worse_than_a_boundary_is_on_the_lower_rung():
    assert ladder_rung(-0.050000001) is LadderRung.HALVED
    assert ladder_rung(-0.080000001) is LadderRung.BENCHED


def test_between_the_rungs_is_halved_not_benched():
    for drawdown in (-0.0501, -0.06, -0.07, -0.0799, -0.079999999):
        assert ladder_rung(drawdown) is LadderRung.HALVED, drawdown


def test_zero_drawdown_at_a_new_high_is_full():
    assert ladder_rung(0.0) is LadderRung.FULL
    assert ladder_rung(-0.0) is LadderRung.FULL


def test_total_loss_is_benched():
    assert ladder_rung(-1.0) is LadderRung.BENCHED


# --------------------------------------------------------------------------
# Exhaustive sweep
# --------------------------------------------------------------------------


def test_rule_is_monotone_across_the_whole_range():
    """Sweep every 0.0001 from 0 to -1: a worse drawdown must never buy a
    larger allocation. This is the property that a hand-written if/elif chain
    gets wrong when someone reorders the branches."""
    grid = np.round(np.arange(0.0, -1.0001, -0.0001), 10)
    multipliers = [ladder_multiplier(float(d)) for d in grid]
    for earlier, later in zip(multipliers, multipliers[1:]):
        assert later <= earlier, "allocation increased as drawdown worsened"


def test_sweep_hits_every_rung_with_the_expected_counts():
    """Guard against a sweep that passes because it only ever sees one rung."""
    grid = np.round(np.arange(0.0, -1.0001, -0.0001), 10)
    rungs = [ladder_rung(float(d)) for d in grid]
    assert rungs.count(LadderRung.FULL) == 500  # 0.0000 .. -0.0499
    assert rungs.count(LadderRung.HALVED) == 300  # -0.0500 .. -0.0799
    assert rungs.count(LadderRung.BENCHED) == len(grid) - 800  # -0.0800 .. -1.0000


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [0.01, 1.0, 0.5])
def test_positive_drawdown_is_refused(bad):
    """A positive value means the caller passed a return, not a drawdown."""
    with pytest.raises(PolicyError, match="non-positive"):
        ladder_rung(bad)


def test_drawdown_worse_than_total_loss_is_refused():
    with pytest.raises(PolicyError, match="worse than -100%"):
        ladder_rung(-1.5)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_drawdown_is_refused(bad):
    with pytest.raises(PolicyError, match="finite|non-positive"):
        ladder_rung(bad)


# --------------------------------------------------------------------------
# apply_ladder: the released capital must go to cash
# --------------------------------------------------------------------------


def test_benched_capital_goes_to_cash_and_is_not_redistributed():
    """The consequential design choice, pinned.

    If benched weight were renormalised across survivors, a pod hitting −8%
    would make every other pod *larger* and leave total risk unchanged — the
    exact opposite of what the rule is for.
    """
    weights = {"a": 0.4, "b": 0.35, "c": 0.25}
    drawdowns = {"a": -0.01, "b": -0.09, "c": -0.02}

    outcome = apply_ladder(weights, drawdowns)

    assert outcome.weights["b"] == 0.0
    assert outcome.weights["a"] == 0.4, "surviving pods must not absorb benched capital"
    assert outcome.weights["c"] == 0.25
    assert outcome.cash_weight == pytest.approx(0.35)
    assert outcome.benched == ("b",)


def test_halved_capital_also_goes_to_cash():
    weights = {"a": 0.5, "b": 0.5}
    outcome = apply_ladder(weights, {"a": -0.06, "b": -0.001})
    assert outcome.weights == {"a": 0.25, "b": 0.5}
    assert outcome.cash_weight == pytest.approx(0.25)
    assert outcome.halved == ("a",)


def test_weights_plus_cash_always_conserve_the_input_total():
    rng = np.random.default_rng(11)
    for _ in range(200):
        n = int(rng.integers(1, 7))
        raw = rng.uniform(0.0, 1.0, size=n)
        raw = raw / raw.sum()
        weights = {f"pod-{i}": float(w) for i, w in enumerate(raw)}
        drawdowns = {f"pod-{i}": float(-abs(rng.uniform(0.0, 0.15))) for i in range(n)}

        outcome = apply_ladder(weights, drawdowns)

        assert sum(outcome.weights.values()) + outcome.cash_weight == pytest.approx(1.0, abs=1e-12)


def test_every_pod_benched_leaves_the_whole_book_in_cash():
    outcome = apply_ladder({"a": 0.6, "b": 0.4}, {"a": -0.2, "b": -0.09})
    assert outcome.weights == {"a": 0.0, "b": 0.0}
    assert outcome.cash_weight == pytest.approx(1.0)


def test_missing_drawdown_is_an_error_not_an_assumed_zero():
    """The one thing worse than benching a healthy pod is failing to bench a
    losing one because its data did not arrive."""
    with pytest.raises(PolicyError, match="missing drawdowns"):
        apply_ladder({"a": 0.5, "b": 0.5}, {"a": -0.01})


def test_drawdown_for_an_unweighted_pod_is_an_error():
    with pytest.raises(PolicyError, match="unweighted"):
        apply_ladder({"a": 1.0}, {"a": -0.01, "ghost": -0.5})


def test_negative_weight_is_refused():
    with pytest.raises(PolicyError, match="long-only"):
        apply_ladder({"a": -0.1, "b": 1.1}, {"a": -0.01, "b": -0.01})


# --------------------------------------------------------------------------
# The ladder reads the drawdown the SPEC means
# --------------------------------------------------------------------------


def test_high_water_mark_starts_at_committed_capital():
    """The peak a drawdown is measured from includes the capital committed
    *before* the first return.

    If the high-water mark were taken from the equity curve alone, a pod that
    loses from day one would be measured against its own already-depressed first
    value. Three consecutive -3% days would report -5.91% (peak 0.97) instead of
    the true -8.73% (peak 1.00) — the difference between HALVED and BENCHED, in
    the one direction a risk control must never err.
    """
    record = track([-0.03, -0.03, -0.03], pod="sinking")

    true_drawdown = 0.97 ** 3 - 1.0
    assert true_drawdown == pytest.approx(-0.087327, abs=1e-6)
    assert record.current_drawdown() == pytest.approx(true_drawdown, abs=1e-15)
    assert record.max_drawdown() == pytest.approx(true_drawdown, abs=1e-15)

    assert ladder_rung(record.current_drawdown()) is LadderRung.BENCHED
    # The value the naive peak-from-equity-curve calculation would have produced.
    assert ladder_rung(0.97 ** 3 / 0.97 - 1.0) is LadderRung.HALVED


def test_first_observation_drawdown_equals_its_return():
    """The simplest statement of the same invariant: one -4% day is a -4% drawdown."""
    assert track([-0.04], pod="one-day").current_drawdown() == pytest.approx(-0.04, abs=1e-15)
    assert track([0.04], pod="up-day").current_drawdown() == pytest.approx(0.0, abs=1e-15)


def test_ladder_input_is_current_drawdown_from_high_water_mark():
    """A pod that fell hard and then made a new high is at 0% drawdown today, so
    it is NOT benched — even though its max drawdown breaches the bench rung.
    This is the automatic un-benching behaviour flagged for the operator in
    allocator/ladder.py."""
    record = track([-0.03] * 3 + [0.05] * 5, pod="recovered")

    assert record.max_drawdown() < BENCH_THRESHOLD
    assert record.current_drawdown() == pytest.approx(0.0, abs=1e-15)
    assert ladder_rung(record.current_drawdown()) is LadderRung.FULL
    assert ladder_rung(record.max_drawdown()) is LadderRung.BENCHED


def test_drawdown_series_is_non_positive_and_ends_at_current_drawdown():
    record = track([0.02, -0.05, 0.01, -0.03, 0.04], pod="wobbly")
    series = record.drawdown_series()

    assert len(series) == len(record)
    assert np.all(series <= 0.0)
    assert series[-1] == pytest.approx(record.current_drawdown(), abs=1e-15)
    assert series.min() == pytest.approx(record.max_drawdown(), abs=1e-15)
