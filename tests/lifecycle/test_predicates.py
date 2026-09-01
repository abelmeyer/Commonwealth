"""Revival predicate evaluation: a pure function over injected readings
(SPEC §7 ``cryo.revival_predicates``, SPEC §9 Warden)."""
from __future__ import annotations

import pytest

from lifecycle.predicates import (
    MissingReadingError,
    RevivalPredicate,
    UnknownOperatorError,
    UnmeasurableReadingError,
    UnusableReadingError,
    evaluate_predicate,
)


@pytest.mark.parametrize(
    "op,reading,threshold,expected",
    [
        ("<", 1.0, 2.0, True),
        ("<", 2.0, 2.0, False),
        ("<=", 2.0, 2.0, True),
        (">", 3.0, 2.0, True),
        (">=", 2.0, 2.0, True),
        ("==", 2.0, 2.0, True),
        ("!=", 2.0, 2.0, False),
    ],
)
def test_evaluate_predicate_operators(op, reading, threshold, expected):
    predicate = RevivalPredicate(metric="m", op=op, value=threshold)
    assert evaluate_predicate(predicate, {"m": reading}) is expected


def test_manifest_worked_example_maker_fee_tier():
    """SPEC §7's exact worked example: maker_fee_tier <= 0.0."""
    predicate = RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0)
    assert evaluate_predicate(predicate, {"maker_fee_tier": -0.01}) is True
    assert evaluate_predicate(predicate, {"maker_fee_tier": 0.02}) is False


def test_manifest_worked_example_median_spread():
    """SPEC §7's other worked example: median_spread_bps_30d < 4.0."""
    predicate = RevivalPredicate(metric="median_spread_bps_30d", op="<", value=4.0)
    assert evaluate_predicate(predicate, {"median_spread_bps_30d": 3.9}) is True
    assert evaluate_predicate(predicate, {"median_spread_bps_30d": 4.0}) is False


def test_missing_reading_raises_not_silently_false():
    predicate = RevivalPredicate(metric="funding_rate", op="<", value=0.0)
    with pytest.raises(MissingReadingError):
        evaluate_predicate(predicate, {"unrelated_metric": 1.0})


@pytest.mark.parametrize("op", ["<", "<=", ">", ">=", "==", "!="])
def test_a_nan_reading_raises_for_every_operator(op):
    """NaN is how the analytics say "cannot be computed" — never an answer.

    Bare comparison answers False for five of these operators (the silent
    stall ``MissingReadingError`` exists to prevent) and True for ``!=``.
    The ``!=`` direction is the dangerous one: ``evaluate_cryo_record`` trips
    when nothing is unsatisfied, so an all-``!=`` record would auto-revive
    into the Arena on a metric outage and spend a RULES §7 trial.
    """
    predicate = RevivalPredicate(metric="funding_rate", op=op, value=0.0)
    with pytest.raises(UnmeasurableReadingError):
        evaluate_predicate(predicate, {"funding_rate": float("nan")})


@pytest.mark.parametrize("junk", [float("inf"), float("-inf"), None, "0.5", True])
def test_a_reading_that_is_not_a_finite_number_raises(junk):
    """±inf, None, a string and a bool are all "not a measurement".

    ``True`` matters as much as NaN: it compares as 1.0 and would answer a
    fee-tier predicate with total confidence.
    """
    predicate = RevivalPredicate(metric="spread_bps", op="<", value=4.0)
    with pytest.raises(UnmeasurableReadingError):
        evaluate_predicate(predicate, {"spread_bps": junk})


def test_both_unusable_reading_kinds_share_a_base():
    """A caller that treats "the snapshot could not answer" as one case can."""
    predicate = RevivalPredicate(metric="spread_bps", op="<", value=4.0)
    with pytest.raises(UnusableReadingError):
        evaluate_predicate(predicate, {})
    with pytest.raises(UnusableReadingError):
        evaluate_predicate(predicate, {"spread_bps": float("nan")})
    assert issubclass(MissingReadingError, KeyError)
    assert issubclass(UnmeasurableReadingError, ValueError)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "4.0", None])
def test_a_non_finite_threshold_is_rejected_at_construction(value):
    """The mirror image: an authored threshold has no outage to excuse it."""
    with pytest.raises(ValueError):
        RevivalPredicate(metric="spread_bps", op="!=", value=value)


def test_unknown_operator_rejected_at_construction():
    with pytest.raises(UnknownOperatorError):
        RevivalPredicate(metric="m", op="~=", value=1.0)


def test_empty_metric_rejected():
    with pytest.raises(ValueError):
        RevivalPredicate(metric="", op="<", value=1.0)


def test_predicate_is_frozen():
    predicate = RevivalPredicate(metric="m", op="<", value=1.0)
    with pytest.raises(Exception):
        predicate.value = 2.0
