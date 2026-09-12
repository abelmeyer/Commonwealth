"""Revival predicates: the machine-checkable conditions in a manifest's
``cryo.revival_predicates`` block (SPEC §7).

A predicate is ``metric op value`` — e.g. ``maker_fee_tier <= 0.0``.

**Two layers, deliberately separated.** :func:`evaluate_predicate` and
everything above it is pure: it takes a ``readings`` mapping the caller
already assembled from Cornucopia (market data) and the Observatory (regime
labels) and evaluates predicates against it. It performs no I/O and knows
nothing about where a reading came from — that keeps the Warden's nightly
job (``lifecycle.warden``) unit-testable against synthetic readings, per
CLAUDE.md's "synthetic fixtures only" scope for this package.

:class:`PredicateEvaluator` is the thin impure layer that *sources* those
readings, and it is what ``flows.warden.default_dependencies`` wires into the
nightly sweep (it satisfies ``flows.contracts.PredicateChecker``). It gathers
one snapshot per run from its :class:`ReadingSource`\\ s and hands it to
:func:`evaluate_predicate` — it re-implements no comparison and changes the
meaning of no operator. Three rules govern it, and all three exist to keep
SPEC §9's "predicate trips → automatic re-entry to Arena" from ever firing on
something we do not actually know:

1. **One snapshot per sweep.** The snapshot is assembled once, on first use,
   and frozen for the evaluator's lifetime — so every tribute in a sweep is
   judged against the same readings, exactly as ``lifecycle.warden.warden_run``
   already documents for its pure counterpart. ``flows.deploy`` builds a fresh
   evaluator per run, so "per evaluator" is "per night".
2. **The two-timestamp rule.** A reading counts only if it was *knowable* at
   the run instant: sources are asked for what they held as of ``as_of``
   (``known_by``), never for what they believe now about then. A reading
   stamped with a ``known_ts`` in the future of the run is not used.
3. **Fail closed.** A metric with no usable reading does NOT hold. This class
   never converts an unusable reading into ``False`` and never into ``True``:
   it raises (:class:`UnusableReadingError` and its subclasses), which
   ``flows.warden.sweep_once`` already isolates per tribute, records in
   ``result.failed``, and surfaces as a failed Prefect run. Loud and
   un-revived is a recoverable state; a revival spent on a guess is not — it
   burns a RULES §7 trial that raises every other tribute's DSR bar and can
   never be given back.
"""
from __future__ import annotations

import datetime as _dt
import logging
import math
import numbers
import operator
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Protocol, Sequence

log = logging.getLogger("lifecycle.predicates")

_OPS: Mapping[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}


class UnknownOperatorError(ValueError):
    """Raised for a predicate operator outside the supported set."""


class UnusableReadingError(Exception):
    """Base: the readings snapshot cannot answer this predicate.

    A *reading* is unusable in exactly two ways — it is *absent*
    (:class:`MissingReadingError`) or it is *present but not a measurement*
    (:class:`UnmeasurableReadingError`). The two are different data problems
    and get different types, but they have identical consequences for the
    Warden, so a caller that wants to treat "the snapshot could not answer"
    as one case catches this base and gets both.

    Those two subclasses keep the exception type they would have had on
    their own (``KeyError`` and ``ValueError`` respectively), so existing
    handlers and the property suite's ``pytest.raises`` clauses are
    unaffected.

    A third shape joined them when :class:`PredicateEvaluator` gave this
    module a way to *fetch* readings rather than only be handed them: the
    snapshot as a whole could not be assembled — the source was unreadable,
    or what it holds is too old to describe tonight
    (:class:`ReadingsUnavailableError`). It sits under the same base for the
    same reason: to the Warden, "we have no usable number for this metric"
    is one fact however far upstream it went wrong, and all three mean the
    predicate does not hold and must not be treated as if it did.
    """


class MissingReadingError(UnusableReadingError, KeyError):
    """Raised when a predicate references a metric absent from readings.

    A missing reading is a data problem, not "not tripped": defaulting it
    to False would let an incomplete Cornucopia/Observatory snapshot look
    identical to a genuinely-untripped predicate, silently stalling a
    revival that should have happened. Fail loud instead.
    """


class UnmeasurableReadingError(UnusableReadingError, ValueError):
    """Raised when a predicate's metric is present but not a finite number.

    The same data problem as a missing reading, one step later in the
    pipeline, and it is how this repo's own analytics spell "cannot be
    computed": ``factors.exposures`` returns NaN for insufficient history by
    documented design, ``factors.covariance.idiosyncratic_variance`` returns
    NaN for an under-observed asset, ``costs.adverse.markout_summary``
    returns NaN for a fill it cannot price. Feed one of those to a bare
    comparison and Python answers — every operator False except ``!=``,
    which is True — so the answer is chosen by an operator the tribute's
    author picked for unrelated reasons, not by the data.

    Both of those answers are wrong, and they are wrong in opposite
    directions. The five False-answering operators are precisely the silent
    stall :class:`MissingReadingError` exists to prevent. ``!=`` is worse:
    ``lifecycle.warden.evaluate_cryo_record`` trips when nothing is
    unsatisfied, so a record whose predicates are all ``!=`` **auto-trips on
    an outage**, and SPEC §9's trip path is an alert plus automatic re-entry
    to the Arena — which spends a RULES §7 trial, from a counter that only
    ever grows and that raises every other tribute's DSR bar.

    ±inf is refused on the same ground rather than compared: infinity is not
    a reading a Cornucopia or Observatory metric can honestly produce, so it
    is a computation that blew up, and this module's job is to notice that
    rather than to rank it against a threshold.
    """


class ReadingsUnavailableError(UnusableReadingError, RuntimeError):
    """Raised when a readings SOURCE could not answer at all.

    Distinct from the two per-reading failures above because it is one step
    further upstream: not "this metric is missing from an otherwise good
    snapshot" but "there is no snapshot". Two causes, both of them outages:

    * the source could not be read (the regime journal is absent, corrupt,
      or its hash chain does not verify), or
    * everything it holds is **stale** — older than the evaluator's
      ``max_reading_age``. A nightly job comparing a threshold against a
      reading from three weeks ago is not measuring tonight; it is guessing
      that nothing has changed since, and the whole point of the Cryochamber
      is that something might have. A stale snapshot is refused rather than
      compared, for the same reason a NaN is.

    It derives from ``RuntimeError`` (not ``KeyError``/``ValueError``) so it
    is distinguishable from a data-shape problem, and from
    ``UnusableReadingError`` so a caller that only wants to know "could the
    snapshot answer?" still catches it with one clause.
    """


@dataclass(frozen=True)
class RevivalPredicate:
    """One machine-checkable condition (SPEC §7 ``cryo.revival_predicates``).

    Mirrors the manifest field shape exactly: ``metric`` names a reading key,
    ``op`` is one of ``< <= > >= == !=``, ``value`` is the threshold.
    """

    metric: str
    op: str
    value: float

    def __post_init__(self) -> None:
        if not self.metric or not str(self.metric).strip():
            raise ValueError("metric is mandatory")
        if self.op not in _OPS:
            raise UnknownOperatorError(f"unknown operator {self.op!r}; expected one of {sorted(_OPS)}")
        # The threshold is the mirror image of the reading, and a non-finite
        # one fails identically: `metric != nan` is True for every reading on
        # earth, so a manifest could carry a revival condition that trips on
        # the first Warden run and reads as machine-checkable while doing it.
        # Refused here rather than at evaluation because a threshold is
        # authored, not measured — there is no outage that excuses it.
        if isinstance(self.value, bool) or not isinstance(self.value, numbers.Real):
            raise ValueError(
                f"threshold for {self.metric!r} must be a number, got {self.value!r}"
            )
        if not math.isfinite(float(self.value)):
            raise ValueError(
                f"threshold for {self.metric!r} must be finite, got {self.value!r}; a "
                f"non-finite threshold answers every reading the same way regardless "
                f"of the data"
            )


def _require_measurement(metric: str, reading: Any) -> None:
    """Raise unless ``reading`` is a finite number; return nothing.

    Deliberately narrow: ``bool``, ``None``, strings and other non-numbers are
    unmeasurable too, and a predicate is a numeric comparison. ``bool`` in
    particular would compare as 0/1 against a threshold and answer
    confidently. The comparison itself is then made against the ORIGINAL
    value, not a converted copy — an exact int reading must not silently
    change its answer by being rounded to a double on the way in.
    """
    # ``numbers.Real`` rather than ``(int, float)``: numpy's float32/int64
    # scalars are Real but are not Python ints or floats, and a reading that
    # arrived through pandas is a perfectly good measurement. ``bool`` is a
    # Real and is excluded by hand.
    if isinstance(reading, bool) or not isinstance(reading, numbers.Real):
        raise UnmeasurableReadingError(
            f"reading for metric {metric!r} is {reading!r} ({type(reading).__name__}), "
            f"not a number; a predicate is a numeric comparison and an unusable "
            f"reading is a data problem, never an answer"
        )
    value = float(reading)
    if not math.isfinite(value):
        raise UnmeasurableReadingError(
            f"reading for metric {metric!r} is {value!r}, not a measurement — this is "
            f"how the analytics report 'cannot be computed' (factors.exposures, "
            f"factors.covariance.idiosyncratic_variance, costs.adverse.markout_summary "
            f"all document returning NaN). Comparing it would answer False for five "
            f"operators and True for '!=', so the answer would come from the operator "
            f"rather than from the data — and an all-'!=' record would auto-trip into "
            f"the Arena on an outage, spending a RULES §7 trial"
        )


def evaluate_predicate(predicate: RevivalPredicate, readings: Mapping[str, float]) -> bool:
    """Whether ``predicate`` currently holds against ``readings``.

    Raises ``MissingReadingError`` if ``predicate.metric`` is not present in
    ``readings``, and ``UnmeasurableReadingError`` if it is present but is
    not a finite number (NaN, ±inf, or a non-number) — see the class
    docstrings for why neither is a silent False. Both derive from
    ``UnusableReadingError``.

    A caller that must produce an answer for an incomplete snapshot rather
    than raise handles the gap itself, above this function, and says so on
    the artifact: ``observatory.memo_records.predicate_gauges`` is the worked
    example — it screens ``None``/NaN into an explicit "no data" gauge before
    calling here, which is right for a report generator and wrong for the
    Warden's nightly job.
    """
    if predicate.metric not in readings:
        raise MissingReadingError(
            f"no reading for metric {predicate.metric!r}; readings had {sorted(readings)}"
        )
    reading = readings[predicate.metric]
    _require_measurement(predicate.metric, reading)
    return _OPS[predicate.op](reading, predicate.value)


# ---------------------------------------------------------------------------
# Sourcing readings: the thin impure layer (SPEC §9, the Warden's nightly job)
# ---------------------------------------------------------------------------

DEFAULT_MAX_READING_AGE = _dt.timedelta(days=2)
"""How old the newest reading in a source may be and still describe tonight.

Two days, not one: the Warden runs nightly (``deploy/commonwealth-warden.timer``,
04:00 UTC), so one missed run — a reboot, a slow QC pass, a droplet that was
being resized — must not turn every predicate into an outage. Two consecutive
misses is no longer a hiccup, and at that point the honest answer is "we do not
know what the market looks like", not a comparison against last week's number.

Deliberately a *stated* bound rather than "whatever the file happens to hold":
without one, a source that silently stopped updating in March answers every
predicate in June with perfect confidence, and the failure is invisible
precisely because nothing raises.
"""


class ReadingSource(Protocol):
    """One place readings come from (Observatory, Cornucopia, ...).

    ``readings(known_by=...)`` returns a flat ``metric name -> number`` map of
    everything the source can say that was knowable at ``known_by`` — the
    same contract ``observatory.engine.RegimeReading.readings()`` already
    produces ("Flat metric_name -> float: the contract lifecycle.predicates
    reads"). A source that cannot answer raises
    :class:`ReadingsUnavailableError`; it must never return ``{}`` to mean
    "broken", because an empty map is indistinguishable from a source that
    truthfully knows nothing and both would silently become
    :class:`MissingReadingError` without saying which happened.
    """

    def readings(self, *, known_by: _dt.datetime) -> "Mapping[str, float]": ...

    def describe(self) -> str:
        """One line naming this source, for error messages and artifacts."""
        ...


class RegimeJournalReadings:
    """The Observatory half of a snapshot, read from the regime journal.

    ``observatory.regime_journal.RegimeJournal`` is the repo's append-only,
    hash-chained series of regime readings (SPEC §13) and is the *only*
    Observatory store that records **when** a reading became known — the
    engine itself is stateless, so re-running it would reconstruct a belief
    rather than report the one the system actually held. That is the whole
    reason this is the source: ``known_by`` is a real filter here, and
    honouring the two-timestamp rule is a query parameter rather than a
    promise.

    Reads the latest record whose ``known_ts <= known_by`` and returns
    ``record.reading().readings()`` — the flat map keyed by the
    ``observatory.metrics`` constants (``observatory.realized_vol``,
    ``observatory.regime_confidence``, ``observatory.regime_id``, ...), which
    are exactly the names a manifest predicate may reference.

    The journal is imported lazily, inside the read: constructing this object
    must touch nothing (D-112 — ``flows.warden.default_dependencies`` builds
    one while merely *describing* a deployment, and
    ``tests/flows/test_no_live_infrastructure.py`` proves no file is opened).
    """

    def __init__(
        self,
        journal: Any = None,
        *,
        max_age: Optional[_dt.timedelta] = DEFAULT_MAX_READING_AGE,
    ) -> None:
        self._journal = journal
        self._max_age = max_age

    def describe(self) -> str:
        path = getattr(self._journal, "path", None)
        return f"observatory regime journal ({path or 'default path, not yet opened'})"

    def _resolve_journal(self) -> Any:
        if self._journal is None:
            from observatory.regime_journal import RegimeJournal  # lazy: pandas + village

            self._journal = RegimeJournal()
        return self._journal

    def readings(self, *, known_by: _dt.datetime) -> "Mapping[str, float]":
        journal = self._resolve_journal()
        try:
            record = journal.latest(known_by=known_by)
        except Exception as exc:  # noqa: BLE001 - re-raised as our own outage type
            raise ReadingsUnavailableError(
                f"{self.describe()} could not be read: {exc!r}. No Observatory "
                f"reading means no Observatory predicate can be answered tonight"
            ) from exc

        if record is None:
            raise ReadingsUnavailableError(
                f"{self.describe()} holds no reading knowable by {known_by.isoformat()}. "
                "An empty regime series is 'no history yet' — it is not a regime, and it "
                "is emphatically not calm (observatory.regime_journal). Nothing may be "
                "revived on it"
            )

        self._require_fresh(record, known_by)
        return dict(record.reading().readings())

    def _require_fresh(self, record: Any, known_by: _dt.datetime) -> None:
        if self._max_age is None:
            return
        age = known_by - record.known_ts.to_pydatetime()
        if age > self._max_age:
            raise ReadingsUnavailableError(
                f"{self.describe()}'s newest reading became known at "
                f"{record.known_ts.isoformat()}, {age} before this run — older than the "
                f"{self._max_age} freshness bound. A threshold compared against a stale "
                "reading answers a question about the past; the Cryochamber's whole "
                "premise is that conditions change"
            )


def predicate_from_mapping(predicate: Any) -> RevivalPredicate:
    """Coerce a manifest-shaped ``{metric, op, value}`` into a predicate.

    ``flows.contracts.PredicateChecker.holds`` is handed whatever the registry
    read out of the manifest frontmatter, which is a plain dict. A
    :class:`RevivalPredicate` passes through untouched; anything else is
    validated by :class:`RevivalPredicate`'s own ``__post_init__`` (unknown
    operator, non-finite threshold, empty metric), so there is exactly one
    place in this repo that decides what a well-formed predicate is.

    A malformed predicate raises. It is never skipped and never treated as
    satisfied: "we could not understand this revival condition" is the
    strongest possible reason not to revive.
    """
    if isinstance(predicate, RevivalPredicate):
        return predicate
    if not isinstance(predicate, Mapping):
        raise ValueError(
            f"a revival predicate must be a mapping with metric/op/value (SPEC §7) "
            f"or a RevivalPredicate, got {type(predicate).__name__}: {predicate!r}"
        )
    missing = [key for key in ("metric", "op", "value") if key not in predicate]
    if missing:
        raise ValueError(
            f"revival predicate {dict(predicate)!r} is missing {missing} — SPEC §7's "
            "cryo.revival_predicates entries carry metric, op and value"
        )
    return RevivalPredicate(
        metric=predicate["metric"], op=predicate["op"], value=predicate["value"]
    )


def utc_now() -> _dt.datetime:
    """The run instant, tz-aware UTC. Injectable everywhere below."""
    return _dt.datetime.now(tz=_dt.timezone.utc)


class PredicateEvaluator:
    """Answers ``holds(tribute_id, predicate)`` for the Warden's nightly sweep.

    Satisfies ``flows.contracts.PredicateChecker``. Owns exactly one thing the
    pure layer does not: *where a reading comes from*. The comparison itself
    is always :func:`evaluate_predicate`.

    **Readings are system-wide, not per-tribute.** ``tribute_id`` is carried
    for error messages only. A metric like ``median_spread_bps_30d`` is one
    measurement of the world, and fetching it per tribute would mean two
    tributes frozen on the same condition could be judged against two
    different numbers in the same sweep — which is precisely what
    ``lifecycle.warden.warden_run``'s single-``readings``-mapping design
    already refuses ("a metric outage is visible for every record that
    references it rather than silently skipping just one").

    **Sources are consulted in order and later ones do not overwrite earlier
    ones.** A duplicate metric name across two sources is a wiring bug worth
    seeing, not a precedence puzzle worth resolving quietly, so the collision
    is logged and the first source wins.

    Nothing here catches :class:`UnusableReadingError`. The Warden sweep
    already isolates a raising tribute, records it in ``result.failed``, and
    turns the run red (``flows.warden.sweep_once`` / ``run_once``) — that is
    the visibility this class relies on instead of a return value that cannot
    express "I do not know".
    """

    def __init__(
        self,
        sources: "Optional[Sequence[ReadingSource]]" = None,
        *,
        clock: Callable[[], _dt.datetime] = utc_now,
        max_reading_age: Optional[_dt.timedelta] = DEFAULT_MAX_READING_AGE,
    ) -> None:
        self._sources = (
            tuple(sources)
            if sources is not None
            else (RegimeJournalReadings(max_age=max_reading_age),)
        )
        self._clock = clock
        self._as_of: Optional[_dt.datetime] = None
        self._snapshot: "Optional[dict[str, float]]" = None

    # -------------------------------------------------------------- snapshot

    @property
    def as_of(self) -> Optional[_dt.datetime]:
        """The instant this evaluator's snapshot was taken, or ``None`` before
        first use. Frozen with the snapshot so a sweep's answers all refer to
        one moment."""
        return self._as_of

    @property
    def sources(self) -> "tuple[ReadingSource, ...]":
        return self._sources

    def refresh(self) -> None:
        """Discard the cached snapshot so the next call re-reads every source.

        Present for a long-lived process that sweeps more than once. The
        systemd/Prefect deployments both build a fresh evaluator per run, so
        the nightly job never needs it.
        """
        self._as_of = None
        self._snapshot = None

    def snapshot(self) -> "Mapping[str, float]":
        """Every reading knowable at the run instant, assembled once.

        Raises :class:`ReadingsUnavailableError` if any source cannot answer.
        One broken source fails the whole snapshot on purpose: a partial
        snapshot is the shape in which a missing metric turns into a
        :class:`MissingReadingError` that *looks* like a manifest naming a
        metric nobody wired, and those two want different fixes.
        """
        if self._snapshot is None:
            self._as_of = self._clock()
            self._snapshot = self._assemble(self._as_of)
        return self._snapshot

    def _assemble(self, as_of: _dt.datetime) -> "dict[str, float]":
        if as_of.tzinfo is None:
            raise ReadingsUnavailableError(
                f"the Warden's clock returned a naive timestamp ({as_of!r}); the "
                "two-timestamp rule needs a tz-aware instant to ask sources what was "
                "knowable, and a local-time 'now' silently shifts that boundary"
            )
        merged: "dict[str, float]" = {}
        supplied_by: "dict[str, str]" = {}
        for source in self._sources:
            readings = source.readings(known_by=as_of)
            if readings is None:
                raise ReadingsUnavailableError(
                    f"{_describe(source)} returned None rather than readings or an error"
                )
            described = _describe(source)
            for metric, value in readings.items():
                if metric in merged:
                    log.warning(
                        "warden readings: %r supplied by more than one source (%s and %s); "
                        "keeping the first. Two sources for one metric is a wiring bug",
                        metric,
                        supplied_by[metric],
                        described,
                    )
                    continue
                merged[metric] = value
                supplied_by[metric] = described
        return merged

    # ------------------------------------------------------------ the answer

    def holds(self, tribute_id: str, predicate: Any) -> bool:
        """Whether one revival predicate currently holds. Fail-closed.

        Returns ``True`` only when a real reading was found for the metric and
        the comparison in :func:`evaluate_predicate` says so. Every other
        outcome raises — missing reading, NaN/±inf/non-number reading,
        unreadable or stale source, malformed predicate. There is no code path
        in this method that produces ``True`` without a measured number behind
        it, which is the one property SPEC §9's automatic re-entry depends on.
        """
        parsed = predicate_from_mapping(predicate)
        readings = self.snapshot()
        try:
            return evaluate_predicate(parsed, readings)
        except UnusableReadingError as exc:
            raise type(exc)(
                f"{tribute_id}: revival predicate "
                f"{parsed.metric} {parsed.op} {parsed.value} cannot be evaluated "
                f"as of {self._as_of.isoformat() if self._as_of else 'unknown'} "
                f"[{self.describe_sources()}] — {exc}. It does NOT hold; the tribute "
                "stays frozen and this sweep is recorded as failed"
            ) from exc

    def describe_sources(self) -> str:
        return "; ".join(_describe(source) for source in self._sources)


def _describe(source: Any) -> str:
    describe = getattr(source, "describe", None)
    if callable(describe):
        try:
            return str(describe())
        except Exception:  # noqa: BLE001 - a description must never fail a sweep
            pass
    return type(source).__name__
