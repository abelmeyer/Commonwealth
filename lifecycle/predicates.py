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

import operator
from dataclasses import dataclass
from typing import Callable, Mapping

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


class MissingReadingError(KeyError):
    """Raised when a predicate references a metric absent from readings.

    A missing reading is a data problem, not "not tripped": defaulting it
    to False would let an incomplete Cornucopia/Observatory snapshot look
    identical to a genuinely-untripped predicate, silently stalling a
    revival that should have happened. Fail loud instead.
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


def evaluate_predicate(predicate: RevivalPredicate, readings: Mapping[str, float]) -> bool:
    """Whether ``predicate`` currently holds against ``readings``.

    Raises ``MissingReadingError`` if ``predicate.metric`` is not present in
    ``readings`` — see the class docstring for why this is not a silent
    False.
    """
    if predicate.metric not in readings:
        raise MissingReadingError(
            f"no reading for metric {predicate.metric!r}; readings had {sorted(readings)}"
        )
    return _OPS[predicate.op](readings[predicate.metric], predicate.value)
