"""Revival predicate evaluation: a pure function over injected readings
(SPEC §7 ``cryo.revival_predicates``, SPEC §9 Warden)."""
from __future__ import annotations

import pytest

from lifecycle.predicates import (
    MissingReadingError,
    RevivalPredicate,
    UnknownOperatorError,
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
