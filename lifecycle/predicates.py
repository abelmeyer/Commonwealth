"""Revival predicates: the machine-checkable conditions in a manifest's
``cryo.revival_predicates`` block (SPEC §7).

A predicate is ``metric op value`` — e.g. ``maker_fee_tier <= 0.0``. This
module is deliberately pure: it takes a ``readings`` mapping the caller
already assembled from Cornucopia (market data) and the Observatory (regime
labels) and evaluates predicates against it. It performs no I/O and knows
nothing about where a reading came from — that keeps the Warden's nightly
job (``lifecycle.warden``) unit-testable against synthetic readings, per
CLAUDE.md's "synthetic fixtures only" scope for this package.
"""
from __future__ import annotations

import math
import numbers
import operator
from dataclasses import dataclass
from typing import Any, Callable, Mapping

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

    A reading is unusable in exactly two ways — it is *absent*
    (:class:`MissingReadingError`) or it is *present but not a measurement*
    (:class:`UnmeasurableReadingError`). The two are different data problems
    and get different types, but they have identical consequences for the
    Warden, so a caller that wants to treat "the snapshot could not answer"
    as one case catches this base and gets both.

    Both subclasses keep the exception type they would have had on their own
    (``KeyError`` and ``ValueError`` respectively), so existing handlers and
    the property suite's ``pytest.raises`` clauses are unaffected.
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
