"""Warden / revival invariants over ALL readings and windows (SPEC §9).

``tests/property/test_lifecycle.py`` already generates *paths* through the
status machine and pins the Graveyard's terminality. This module covers the
other half of SPEC §9 — the Cryochamber's one sanctioned way back out — which is
quantified over things a walk cannot reach: the readings snapshot the Warden
evaluates against, and the data window a revival re-runs on.

The stakes are not symmetric with the rest of the lifecycle. "Predicate trips →
alert + automatic re-entry to Arena" is the only edge in the whole system that
puts a dead strategy back in front of capital without a human deciding to, and
re-entry increments the trial counter — the number RULES §7 makes irreversible
and that raises every other tribute's DSR bar. A Warden that trips on garbage
does not merely revive one tribute; it spends a trial nobody chose to spend.

``lifecycle.predicates`` is explicit that the fail-loud posture is deliberate:
"A missing reading is a data problem, not 'not tripped': defaulting it to False
would let an incomplete Cornucopia/Observatory snapshot look identical to a
genuinely-untripped predicate." The properties below take that sentence at its
word and ask whether it survives every shape an incomplete snapshot takes.
"""
from __future__ import annotations

import datetime as _dt
import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import assume, example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from lifecycle.cryo import CryoRecord  # noqa: E402
from lifecycle.graveyard import DeathRecord  # noqa: E402
from lifecycle.predicates import (  # noqa: E402
    MissingReadingError,
    RevivalPredicate,
    UnknownOperatorError,
    evaluate_predicate,
)
from lifecycle.revival import RevivalError, revive, validate_revival_window  # noqa: E402
from lifecycle.taxonomy import CRYOCHAMBER_CAUSES  # noqa: E402
from lifecycle.warden import evaluate_cryo_record, warden_run  # noqa: E402

pytestmark = pytest.mark.property

OPERATORS = ("<", "<=", ">", ">=", "==", "!=")

metrics = st.sampled_from(["maker_fee_tier", "spread_bps", "funding_rate", "adv_usd"])
thresholds = st.floats(
    min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False
)
readings_values = st.floats(
    min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False
)
tribute_ids = st.text(alphabet="ABCDEFGHIJ-0123456789", min_size=1, max_size=8)


@st.composite
def predicates(draw):
    return RevivalPredicate(
        metric=draw(metrics), op=draw(st.sampled_from(OPERATORS)), value=draw(thresholds)
    )


@st.composite
def cryo_records(draw, max_predicates=4):
    return CryoRecord(
        tribute_id=draw(tribute_ids),
        frozen=draw(st.dates()).isoformat(),
        reasons=tuple(
            draw(
                st.lists(
                    st.sampled_from(sorted(CRYOCHAMBER_CAUSES)),
                    min_size=1,
                    max_size=3,
                    unique=True,
                )
            )
        ),
        predicates=tuple(
            draw(st.lists(predicates(), min_size=1, max_size=max_predicates))
        ),
    )


def _full_readings(record, value_strategy, draw):
    return {p.metric: draw(value_strategy) for p in record.predicates}


@st.composite
def records_with_readings(draw, value_strategy=readings_values):
    record = draw(cryo_records())
    return record, _full_readings(record, value_strategy, draw)


def _oracle(predicate, readings):
    """Independent re-derivation of ``evaluate_predicate``'s answer.

    Written from the manifest's own grammar (``metric op value``) rather than by
    calling the module — a property that checks a function against itself checks
    nothing. If this table and ``lifecycle.predicates._OPS`` ever disagree, one
    of them transcribed the manifest wrong and the test says which input
    separates them.
    """
    left = readings[predicate.metric]
    right = predicate.value
    return {
        "<": left < right,
        "<=": left <= right,
        ">": left > right,
        ">=": left >= right,
        "==": left == right,
        "!=": left != right,
    }[predicate.op]


# ---------------------------------------------------------------- predicates


@given(predicate=predicates(), reading=readings_values)
def test_a_predicate_always_answers_what_its_grammar_says(predicate, reading):
    """``metric op value``, evaluated against an independent operator table."""
    readings = {predicate.metric: reading}
    assert evaluate_predicate(predicate, readings) is _oracle(predicate, readings)


@given(predicate=predicates(), readings=st.dictionaries(metrics, readings_values, max_size=4))
def test_a_missing_reading_always_raises_rather_than_answering(predicate, readings):
    """No snapshot gap is ever answered as "not tripped".

    This is the module's own stated contract, quantified: an incomplete
    Cornucopia/Observatory snapshot must be distinguishable from a genuinely
    untripped predicate, in every shape the gap comes in — including a readings
    map that has *some* of the metrics but not this one.
    """
    assume(predicate.metric not in readings)
    with pytest.raises(MissingReadingError):
        evaluate_predicate(predicate, readings)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFECT (reported, not fixed by this track): a NaN reading is answered silently "
        "instead of raising, and for the `!=` operator it answers TRUE. "
        "lifecycle.predicates guards a MISSING key (MissingReadingError) on the stated "
        "ground that an incomplete snapshot must never look like a genuinely-untripped "
        "predicate — but NaN is how this repo's own analytics spell 'cannot be computed' "
        "(factors.exposures returns NaN for insufficient history by documented design, "
        "factors.covariance.idiosyncratic_variance returns NaN for an under-observed "
        "asset, costs.adverse.markout_summary returns NaN for a fill it cannot price). "
        "Feed one of those into readings and every comparison is False except `!=`, "
        "which is True: a predicate written `funding_rate != 0` on a metric that failed "
        "to compute reads as SATISFIED. Since evaluate_cryo_record trips on "
        "`not unsatisfied`, a record whose predicates are all `!=` auto-trips on missing "
        "data, and SPEC §9's trip path is automatic re-entry to the Arena — which "
        "increments the RULES §7 trial counter irreversibly. The other five operators "
        "fail the opposite way: they answer False, which is exactly the silent 'stalling "
        "a revival that should have happened' the MissingReadingError docstring says "
        "this module refuses to do. Fix is a design call for the owner of lifecycle/ "
        "(reject non-finite readings, or a NaN-specific error); this track owns "
        "tests/property/ only."
    ),
)
@given(predicate=predicates(), junk=st.sampled_from([float("nan")]))
@example(
    predicate=RevivalPredicate(metric="funding_rate", op="!=", value=0.0),
    junk=float("nan"),
)
def test_an_unmeasurable_reading_is_never_silently_answered(predicate, junk):
    """A NaN reading is a data problem, exactly like a missing one, and must raise.

    Every comparison against NaN is False except ``!=``, which is True. So a NaN
    does not merely degrade the answer — it picks one, and which one it picks
    depends on an operator the tribute's author chose for unrelated reasons.
    """
    with pytest.raises((MissingReadingError, ValueError)):
        evaluate_predicate(predicate, {predicate.metric: junk})


@given(metric=metrics, op=st.text(max_size=3), value=thresholds)
def test_an_operator_outside_the_manifest_grammar_is_always_refused(metric, op, value):
    """A predicate the manifest schema cannot express never constructs.

    ``cryo.revival_predicates`` is machine-checkable precisely because its
    operator set is closed. A free-text operator that fell through to a default
    would make a revival condition that no reader can verify.
    """
    assume(op not in OPERATORS)
    with pytest.raises(UnknownOperatorError):
        RevivalPredicate(metric=metric, op=op, value=value)


# ------------------------------------------------------------------- warden


@given(pair=records_with_readings())
@settings(max_examples=50)
def test_a_verdict_trips_exactly_when_every_predicate_holds(pair):
    """ALL predicates, never ANY — and the two sets partition the record's own list.

    SPEC §7's worked example freezes a tribute on two conditions that must clear
    together (the fee tier AND the spread). An ``any`` here would thaw a
    fee-sensitive strategy on a spread improvement alone, into the exact market
    that killed it. The partition assertion is what stops a predicate from being
    dropped from both buckets and quietly excluded from the conjunction.
    """
    record, readings = pair
    verdict = evaluate_cryo_record(record, readings)
    expected = [_oracle(p, readings) for p in record.predicates]

    assert verdict.tripped is all(expected)
    assert len(verdict.satisfied) + len(verdict.unsatisfied) == len(record.predicates)
    assert sorted(map(repr, verdict.satisfied + verdict.unsatisfied)) == sorted(
        map(repr, record.predicates)
    )
    assert verdict.tribute_id == record.tribute_id


@given(pair=records_with_readings())
@settings(max_examples=50)
def test_a_tripped_verdict_always_rests_on_at_least_one_satisfied_condition(pair):
    """``tripped`` is never vacuously true.

    ``evaluate_cryo_record`` computes ``tripped = not unsatisfied``, which is
    True for an EMPTY predicate list. Today that is unreachable because
    ``CryoRecord`` refuses a freeze with no thaw condition — so this property is
    really about the coupling between the two modules: relax the constructor and
    every empty-predicate record starts auto-reviving, and the Warden's own code
    would still look correct in isolation.
    """
    record, readings = pair
    verdict = evaluate_cryo_record(record, readings)
    if verdict.tripped:
        assert len(verdict.satisfied) >= 1
        assert not verdict.unsatisfied


@given(
    records=st.lists(cryo_records(), min_size=1, max_size=4),
    reading=readings_values,
)
@settings(max_examples=30)
def test_the_nightly_run_is_a_pure_function_of_one_shared_snapshot(records, reading):
    """Every record sees the SAME readings, and two runs agree exactly.

    The Warden runs once per night over the whole Cryochamber. If each record
    were evaluated against its own fetch, a metric outage would surface as one
    tribute quietly skipped rather than as a loud failure across every record
    that references it — and a nightly job that is not reproducible cannot be
    audited after it revives something.
    """
    readings = {
        p.metric: reading for record in records for p in record.predicates
    }
    first = warden_run(records, readings)
    second = warden_run(records, readings)
    assert len(first) == len(records)
    assert [(v.tribute_id, v.tripped) for v in first] == [
        (v.tribute_id, v.tripped) for v in second
    ]
    for verdict, record in zip(first, records):
        assert verdict.tribute_id == record.tribute_id


@given(
    tribute_id=tribute_ids,
    frozen=st.dates().map(lambda d: d.isoformat()),
    reasons=st.lists(st.sampled_from(sorted(CRYOCHAMBER_CAUSES)), min_size=1, max_size=2),
)
def test_a_freeze_with_no_thaw_condition_can_never_be_recorded(tribute_id, frozen, reasons):
    """Every Cryochamber record carries at least one revival predicate.

    A freeze with no predicate is a permanent death filed in the wrong place: it
    can never thaw, so it has the Graveyard's semantics without the Graveyard's
    taxonomy, its Prosecutor memo, or its visibility. (And, per the property
    above, it would trip vacuously if the Warden ever saw one.)
    """
    with pytest.raises(ValueError):
        CryoRecord(
            tribute_id=tribute_id, frozen=frozen, reasons=tuple(reasons), predicates=()
        )


# ------------------------------------------------------------------ revival


@given(
    frozen=st.dates(),
    start=st.dates(),
    end=st.dates(),
)
def test_a_revival_window_is_accepted_exactly_when_it_contains_the_death_period(
    frozen, start, end
):
    """``data_start <= frozen <= data_end``, re-derived independently.

    SPEC §9 requires the re-run gauntlet to see the conditions that killed the
    tribute. A window that starts after the freeze re-tests the strategy only in
    the regime it was thawed for — which is the single most flattering sample
    that could be chosen, and would be chosen by accident every time somebody
    passed "the last 90 days".
    """
    should_pass = start <= frozen <= end and start <= end
    if should_pass:
        validate_revival_window(frozen.isoformat(), start.isoformat(), end.isoformat())
    else:
        with pytest.raises(RevivalError):
            validate_revival_window(frozen.isoformat(), start.isoformat(), end.isoformat())


@given(
    frozen=st.dates().map(lambda d: d.isoformat()),
    start=st.text(max_size=12),
    end=st.dates().map(lambda d: d.isoformat()),
)
def test_a_window_that_is_not_a_date_is_never_treated_as_one(frozen, start, end):
    """A malformed window raises rather than degrading into a comparison of strings.

    ISO dates happen to compare correctly as strings, which is exactly why this
    is worth pinning: a rewrite that dropped the parse would keep passing every
    well-formed example and start accepting ``"last-quarter"`` as a start date.
    """

    def is_iso(value):
        try:
            _dt.date.fromisoformat(value)
        except (TypeError, ValueError):
            return False
        return True

    assume(not is_iso(start))
    with pytest.raises(RevivalError):
        validate_revival_window(frozen, start, end)


class _CountingRegistry:
    """A stand-in trial registry: records the call, counts monotonically."""

    def __init__(self):
        self.calls = []

    def register_trial(self, **kwargs):
        self.calls.append(kwargs)
        return f"run-{len(self.calls)}"

    def trial_count(self, **_):
        return len(self.calls)


@given(record=cryo_records(), span=st.integers(min_value=0, max_value=400))
@settings(max_examples=40)
def test_every_revival_is_registered_as_a_trial_before_it_re_enters_the_arena(record, span):
    """A revival that reaches ``in_arena`` has always spent a trial, kind='revival'.

    SPEC §9: "Revival is re-entry, not resurrection: increments the trial counter
    (raises everyone's DSR bar, including its own)." The counter is what makes
    revival honest — a strategy allowed to re-enter for free could be thawed
    repeatedly until one run cleared the gauntlet, which is multiple testing
    with the multiplicity hidden. So the registration is not a side effect of
    re-entry; it is the price of it, and no path may reach the new status
    without paying.
    """
    frozen = _dt.date.fromisoformat(record.frozen)
    registry = _CountingRegistry()
    result = revive(
        record,
        family="carry",
        district="D1",
        git_sha="deadbeef",
        data_start=(frozen - _dt.timedelta(days=span)).isoformat(),
        data_end=(frozen + _dt.timedelta(days=span)).isoformat(),
        registry=registry,
    )
    assert result.new_status == "in_arena"
    assert result.tribute_id == record.tribute_id
    assert len(registry.calls) == 1
    assert registry.calls[0]["kind"] == "revival"
    assert registry.calls[0]["tribute_id"] == record.tribute_id
    assert result.trial_count == 1


@given(record=cryo_records(), gap=st.integers(min_value=1, max_value=400))
@settings(max_examples=40)
def test_a_revival_on_a_window_that_skips_the_death_period_spends_no_trial(record, gap):
    """A refused revival moves the trial counter in neither direction.

    The counter is sacred (RULES §7) in both directions: a refusal that had
    already registered would inflate N for a gauntlet that never ran, and every
    other tribute's DSR bar would rise for nothing.
    """
    frozen = _dt.date.fromisoformat(record.frozen)
    registry = _CountingRegistry()
    with pytest.raises(RevivalError):
        revive(
            record,
            family="carry",
            district="D1",
            git_sha="deadbeef",
            data_start=(frozen + _dt.timedelta(days=gap)).isoformat(),
            data_end=(frozen + _dt.timedelta(days=gap + 30)).isoformat(),
            registry=registry,
        )
    assert registry.calls == []


@given(
    tribute_id=tribute_ids,
    date=st.dates().map(lambda d: d.isoformat()),
    cause=st.sampled_from(["lookahead", "failed_holdout", "pbo", "irreproducible"]),
)
def test_a_graveyard_record_can_never_be_walked_through_the_revival_path(
    tribute_id, date, cause
):
    """Permanent death has no thaw: ``revive`` refuses a ``DeathRecord`` outright.

    SPEC §9's "never revived" is enforced structurally in ``lifecycle.states``
    (the Graveyard has zero outgoing transitions), and
    ``tests/property/test_lifecycle.py`` proves that over walks. This closes the
    other door: ``revive`` is duck-typed on its record argument, so the question
    is whether a permanent-death record could be *carried* through the one
    sanctioned re-entry function without ever touching the status machine.
    """
    dead = DeathRecord(tribute_id=tribute_id, date=date, cause=cause)
    registry = _CountingRegistry()
    with pytest.raises((AttributeError, TypeError, RevivalError, ValueError)):
        revive(
            dead,
            family="carry",
            district="D1",
            git_sha="deadbeef",
            data_start=date,
            data_end=date,
            registry=registry,
        )
    assert registry.calls == []


@given(pair=records_with_readings())
@settings(max_examples=30)
def test_no_verdict_is_ever_produced_from_a_reading_the_record_did_not_name(pair):
    """The Warden reads exactly the metrics its predicates reference, and no others.

    Extra readings in the nightly snapshot — the normal case, since one snapshot
    serves the whole Cryochamber — must not change any verdict. A record that
    responded to a metric it never declared would be revivable on a condition
    nobody wrote in its manifest.
    """
    record, readings = pair
    noise = dict(readings)
    noise["unrelated_metric"] = math.pi
    noise["another_metric"] = -1.0
    assert evaluate_cryo_record(record, noise) == evaluate_cryo_record(record, readings)
