"""``lifecycle.predicates.PredicateEvaluator`` — the Warden's real predicate
checker (D-155), against synthetic readings with known answers.

The property under test throughout is **fail closed**: a predicate whose
reading cannot be obtained does not hold, and the evaluator never invents an
answer. Because SPEC §9's trip path is an automatic re-entry to the Arena that
spends a RULES §7 trial, "returned True without a measured number behind it"
is the one outcome this class may never produce — so the suite ends with a
test that sweeps every failure mode at once and asserts none of them returns
True.

No network, no Supabase, no MLflow, no credentials: every source here is a
fake or a journal built in ``tmp_path``.
"""
from __future__ import annotations

import datetime as _dt

import pytest

from lifecycle.predicates import (
    DEFAULT_MAX_READING_AGE,
    MissingReadingError,
    PredicateEvaluator,
    ReadingsUnavailableError,
    RevivalPredicate,
    UnknownOperatorError,
    UnmeasurableReadingError,
    UnusableReadingError,
    predicate_from_mapping,
)

RUN_AT = _dt.datetime(2026, 9, 12, 4, 0, tzinfo=_dt.timezone.utc)

FEE = {"metric": "maker_fee_tier", "op": "<=", "value": 0.0}
SPREAD = {"metric": "median_spread_bps_30d", "op": "<", "value": 4.0}


def fixed_clock(at=RUN_AT):
    return lambda: at


class StaticSource:
    """A readings source that hands back exactly what it was given."""

    def __init__(self, readings, *, name="static"):
        self._readings = dict(readings)
        self.name = name
        self.asked: "list[_dt.datetime]" = []

    def readings(self, *, known_by):
        self.asked.append(known_by)
        return dict(self._readings)

    def describe(self):
        return f"static source {self.name!r}"


class BrokenSource:
    """A source that is down — the outage shape a nightly job actually meets."""

    def __init__(self, exc=None):
        self._exc = exc or ReadingsUnavailableError("simulated observatory outage")

    def readings(self, *, known_by):
        raise self._exc

    def describe(self):
        return "broken source"


def evaluator(readings, **kwargs):
    kwargs.setdefault("clock", fixed_clock())
    return PredicateEvaluator([StaticSource(readings)], **kwargs)


# -- a predicate that holds ---------------------------------------------------


def test_a_predicate_whose_reading_satisfies_it_holds():
    checker = evaluator({"maker_fee_tier": -0.01})
    assert checker.holds("T-0042", FEE) is True


def test_a_predicate_whose_reading_does_not_satisfy_it_simply_does_not_hold():
    """The ordinary negative: a real number on the wrong side of the threshold
    is ``False``, not an error. Only *unusable* readings raise."""
    checker = evaluator({"maker_fee_tier": 0.25})
    assert checker.holds("T-0042", FEE) is False


@pytest.mark.parametrize(
    "op, reading, expected",
    [
        ("<", 3.9, True),
        ("<", 4.0, False),
        ("<=", 4.0, True),
        (">", 4.1, True),
        (">", 4.0, False),
        (">=", 4.0, True),
        ("==", 4.0, True),
        ("!=", 4.0, False),
    ],
)
def test_every_operator_keeps_the_meaning_evaluate_predicate_gives_it(op, reading, expected):
    """The evaluator delegates the comparison and changes no operator's meaning
    — the boundary cases are the ones worth pinning."""
    checker = evaluator({"median_spread_bps_30d": reading})
    predicate = {"metric": "median_spread_bps_30d", "op": op, "value": 4.0}
    assert checker.holds("T-0042", predicate) is expected


def test_all_of_a_records_predicates_can_be_answered_from_one_snapshot():
    checker = evaluator({"maker_fee_tier": -0.01, "median_spread_bps_30d": 3.5})
    assert [checker.holds("T-0042", p) for p in (FEE, SPREAD)] == [True, True]


# -- the missing reading (the safety-relevant case) ---------------------------


def test_a_missing_reading_raises_and_does_not_hold():
    checker = evaluator({"median_spread_bps_30d": 3.5})  # no maker_fee_tier
    with pytest.raises(MissingReadingError):
        checker.holds("T-0042", FEE)


def test_the_missing_reading_error_names_the_tribute_the_metric_and_the_as_of():
    """A failed tribute is only useful if the alert says which one and why."""
    checker = evaluator({})
    with pytest.raises(MissingReadingError) as excinfo:
        checker.holds("T-0042", FEE)
    message = str(excinfo.value)
    assert "T-0042" in message
    assert "maker_fee_tier" in message
    assert RUN_AT.isoformat() in message


def test_a_missing_reading_is_not_quietly_false():
    """The distinction the whole design turns on: ``False`` would make an
    incomplete snapshot indistinguishable from a genuinely untripped
    predicate, and a tribute could sit frozen forever with nobody alerted."""
    checker = evaluator({})
    with pytest.raises(UnusableReadingError):
        checker.holds("T-0042", FEE)


# -- the unmeasurable reading -------------------------------------------------


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_reading_raises(value):
    """NaN is how this repo's analytics spell 'cannot be computed'; ±inf is a
    computation that blew up. Neither is ranked against a threshold."""
    checker = evaluator({"maker_fee_tier": value})
    with pytest.raises(UnmeasurableReadingError):
        checker.holds("T-0042", FEE)


@pytest.mark.parametrize("value", ["cheap", None, True, {"tier": 0.0}])
def test_a_non_numeric_reading_raises(value):
    checker = evaluator({"maker_fee_tier": value})
    with pytest.raises(UnmeasurableReadingError):
        checker.holds("T-0042", FEE)


def test_a_nan_reading_does_not_auto_trip_a_not_equal_predicate():
    """The worst case in ``UnmeasurableReadingError``'s docstring, checked
    through the evaluator: ``!=`` is True against NaN for every reading on
    earth, so an all-``!=`` record would re-enter the Arena on an outage."""
    checker = evaluator({"maker_fee_tier": float("nan")})
    with pytest.raises(UnmeasurableReadingError):
        checker.holds("T-0042", {"metric": "maker_fee_tier", "op": "!=", "value": 0.0})


# -- the source being unreadable or stale -------------------------------------


def test_an_unreadable_source_raises_rather_than_answering():
    checker = PredicateEvaluator([BrokenSource()], clock=fixed_clock())
    with pytest.raises(ReadingsUnavailableError):
        checker.holds("T-0042", FEE)


def test_one_broken_source_fails_the_whole_snapshot():
    """A partial snapshot would turn an outage into a ``MissingReadingError``
    that looks like a manifest naming an unwired metric. Different fixes, so
    they stay different failures."""
    checker = PredicateEvaluator(
        [StaticSource({"maker_fee_tier": -0.01}), BrokenSource()], clock=fixed_clock()
    )
    with pytest.raises(ReadingsUnavailableError):
        checker.holds("T-0042", FEE)


def test_a_naive_clock_is_refused():
    """Without a timezone there is no honest 'knowable by' boundary to apply."""
    checker = PredicateEvaluator(
        [StaticSource({"maker_fee_tier": -0.01})],
        clock=lambda: _dt.datetime(2026, 9, 12, 4, 0),
    )
    with pytest.raises(ReadingsUnavailableError, match="naive"):
        checker.holds("T-0042", FEE)


# -- the two-timestamp rule ---------------------------------------------------


def test_sources_are_asked_only_for_what_was_knowable_at_the_run_instant():
    source = StaticSource({"maker_fee_tier": -0.01})
    checker = PredicateEvaluator([source], clock=fixed_clock())
    checker.holds("T-0042", FEE)
    assert source.asked == [RUN_AT]


def test_one_snapshot_per_sweep_even_across_many_tributes_and_predicates():
    """Every tribute in a sweep is judged against the same readings — the same
    property ``lifecycle.warden.warden_run`` gives its pure counterpart."""
    source = StaticSource({"maker_fee_tier": -0.01, "median_spread_bps_30d": 3.5})
    checker = PredicateEvaluator([source], clock=fixed_clock())
    for tribute_id in ("T-0001", "T-0002", "T-0003"):
        for predicate in (FEE, SPREAD):
            checker.holds(tribute_id, predicate)
    assert len(source.asked) == 1
    assert checker.as_of == RUN_AT


def test_refresh_takes_a_new_snapshot():
    clock_times = iter([RUN_AT, RUN_AT + _dt.timedelta(days=1)])
    source = StaticSource({"maker_fee_tier": -0.01})
    checker = PredicateEvaluator([source], clock=lambda: next(clock_times))
    checker.holds("T-0042", FEE)
    checker.refresh()
    checker.holds("T-0042", FEE)
    assert source.asked == [RUN_AT, RUN_AT + _dt.timedelta(days=1)]


def test_as_of_is_none_before_the_first_use():
    """Construction must read nothing (D-112) — the absent as-of is the proof."""
    assert PredicateEvaluator([StaticSource({})], clock=fixed_clock()).as_of is None


# -- malformed predicates -----------------------------------------------------


def test_a_predicate_with_an_unknown_operator_raises():
    checker = evaluator({"maker_fee_tier": -0.01})
    with pytest.raises(UnknownOperatorError):
        checker.holds("T-0042", {"metric": "maker_fee_tier", "op": "=<", "value": 0.0})


@pytest.mark.parametrize(
    "predicate",
    [
        {"op": "<=", "value": 0.0},
        {"metric": "maker_fee_tier", "value": 0.0},
        {"metric": "maker_fee_tier", "op": "<="},
        "maker_fee_tier <= 0.0",
        None,
    ],
)
def test_a_malformed_predicate_raises_rather_than_being_skipped(predicate):
    """'We could not understand this revival condition' is the strongest
    possible reason not to revive."""
    checker = evaluator({"maker_fee_tier": -0.01})
    with pytest.raises(ValueError):
        checker.holds("T-0042", predicate)


def test_an_already_parsed_predicate_passes_straight_through():
    checker = evaluator({"maker_fee_tier": -0.01})
    assert checker.holds("T-0042", RevivalPredicate("maker_fee_tier", "<=", 0.0)) is True


def test_predicate_from_mapping_defers_to_revival_predicate_for_validity():
    with pytest.raises(ValueError, match="finite"):
        predicate_from_mapping({"metric": "x", "op": "<", "value": float("nan")})


# -- duplicate metrics across sources -----------------------------------------


def test_the_first_source_wins_a_duplicate_metric_and_says_so(caplog):
    first = StaticSource({"maker_fee_tier": -0.01}, name="first")
    second = StaticSource({"maker_fee_tier": 99.0}, name="second")
    checker = PredicateEvaluator([first, second], clock=fixed_clock())
    with caplog.at_level("WARNING", logger="lifecycle.predicates"):
        assert checker.holds("T-0042", FEE) is True
    assert any("more than one source" in record.message for record in caplog.records)


# -- the invariant, swept -----------------------------------------------------


BAD_SNAPSHOTS = [
    ("missing", {}),
    ("nan", {"maker_fee_tier": float("nan")}),
    ("inf", {"maker_fee_tier": float("inf")}),
    ("string", {"maker_fee_tier": "free"}),
    ("none", {"maker_fee_tier": None}),
    ("bool", {"maker_fee_tier": False}),
]


@pytest.mark.parametrize("label, readings", BAD_SNAPSHOTS, ids=[b[0] for b in BAD_SNAPSHOTS])
@pytest.mark.parametrize("op", ["<", "<=", ">", ">=", "==", "!="])
def test_no_unusable_reading_ever_holds_under_any_operator(label, readings, op):
    """The invariant, stated as a sweep: across every operator and every way a
    reading can be unusable, ``holds`` never returns True. It raises, the
    Warden records the tribute as failed, and nothing is revived."""
    checker = evaluator(readings)
    predicate = {"metric": "maker_fee_tier", "op": op, "value": 0.0}
    with pytest.raises(UnusableReadingError):
        result = checker.holds("T-0042", predicate)
        pytest.fail(f"{label}/{op} returned {result!r} instead of refusing")


@pytest.mark.parametrize("op", ["<", "<=", ">", ">=", "==", "!="])
def test_no_source_outage_ever_holds_under_any_operator(op):
    checker = PredicateEvaluator([BrokenSource()], clock=fixed_clock())
    with pytest.raises(UnusableReadingError):
        result = checker.holds("T-0042", {"metric": "maker_fee_tier", "op": op, "value": 0.0})
        pytest.fail(f"outage/{op} returned {result!r} instead of refusing")


def test_the_default_freshness_bound_is_two_nightly_runs():
    """Pinned so a change to how stale a reading may be is a deliberate edit
    with a decision behind it, not a drifting constant."""
    assert DEFAULT_MAX_READING_AGE == _dt.timedelta(days=2)
