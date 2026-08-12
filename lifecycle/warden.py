"""The Warden: nightly predicate evaluation over the Cryochamber (SPEC §9).

SPEC §9: "The Warden (nightly, Prefect): evaluates every cryo predicate
against Cornucopia + Observatory. Predicate trips → alert + automatic
re-entry to Arena."

This module is the pure function at the center of that job — no Prefect,
no scheduling, no alerting, no database I/O. A caller (integrator-owned
orchestration, out of this package's scope) assembles the current
``readings`` snapshot from Cornucopia/Observatory and the list of
``CryoRecord``\\ s from Supabase, calls ``warden_run``, and acts on the
verdicts (fire the alert, call ``lifecycle.revival.revive`` for anything
tripped).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence, Tuple

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate, evaluate_predicate


@dataclass(frozen=True)
class WardenVerdict:
    """One tribute's nightly predicate check.

    ``tripped`` is True only when EVERY predicate on the record holds
    (SPEC §7's worked example freezes a tribute on two conditions that must
    clear together). ``satisfied``/``unsatisfied`` partition the record's
    predicates so a caller can explain a still-frozen tribute without
    re-evaluating anything.
    """

    tribute_id: str
    tripped: bool
    satisfied: Tuple[RevivalPredicate, ...]
    unsatisfied: Tuple[RevivalPredicate, ...]


def evaluate_cryo_record(record: CryoRecord, readings: Mapping[str, float]) -> WardenVerdict:
    """The Warden's check for a single frozen tribute."""
    satisfied = []
    unsatisfied = []
    for predicate in record.predicates:
        if evaluate_predicate(predicate, readings):
            satisfied.append(predicate)
        else:
            unsatisfied.append(predicate)
    return WardenVerdict(
        tribute_id=record.tribute_id,
        tripped=not unsatisfied,
        satisfied=tuple(satisfied),
        unsatisfied=tuple(unsatisfied),
    )


def warden_run(
    records: Sequence[CryoRecord], readings: Mapping[str, float]
) -> Tuple[WardenVerdict, ...]:
    """The nightly job: evaluate every frozen tribute against one readings
    snapshot.

    Every record is evaluated against the SAME ``readings`` mapping — the
    Warden runs once per night over the whole Cryochamber, not once per
    tribute against a bespoke fetch, so a metric outage is visible as an
    ``UnusableReadingError`` for every record that references it rather than
    silently skipping just one. An outage comes in two shapes and both raise:
    the metric is absent (``MissingReadingError``) or it is present but not a
    finite number (``UnmeasurableReadingError`` — NaN is what the analytics
    return when they cannot compute, and a bare comparison would answer
    False for five operators and True for ``!=``, tripping an all-``!=``
    record straight into the Arena on no data).
    """
    return tuple(evaluate_cryo_record(record, readings) for record in records)
