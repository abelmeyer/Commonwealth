"""Typed inputs the quarterly memo consumes (SPEC §13, Track BC).

Two record shapes live here, both pure data plus the pure functions that
build them:

* :class:`TiltProposal` — one historical run of the allocator/report loop's
  regime-tilt stage. **Always a proposal.** SPEC §11 and
  ``flows.allocator_flow`` ("this loop proposes; it never applies") agree:
  nothing in this project applies a regime tilt automatically, so a memo
  built from a sequence of these is a history of proposals, never of
  applied capital moves. :func:`tilt_proposal_from_allocation` adapts an
  ``allocator.AllocationResult``-shaped object into one, duck-typed so this
  module carries no import-time dependency on ``allocator`` (a capital-logic
  package this track does not own and should not need installed just to
  render a memo).

* :class:`PredicateGauge` — one Cryochamber revival predicate (SPEC §7
  ``cryo.revival_predicates``, evaluated the way ``lifecycle.warden`` does)
  plus a continuous "how close is it to tripping" reading, for the memo's
  "predicates near tripping" section (SPEC §15). :func:`predicate_gauges`
  builds these from a ``lifecycle.cryo.CryoRecord`` and a readings snapshot,
  reusing ``lifecycle.predicates.evaluate_predicate`` as the single source
  of truth for whether a predicate has tripped rather than re-deriving
  comparison semantics here.
"""
from __future__ import annotations

import math
import numbers
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import evaluate_predicate

NEAR_TRIPPING_THRESHOLD = 0.75
"""Proximity (see :class:`PredicateGauge`) at/above which the memo flags a
predicate 'near tripping'. A display cue only, not a manifest- or
RULES-level threshold -- every gauge is shown at full precision regardless
of which side of this line it falls on."""


@dataclass(frozen=True)
class TiltProposal:
    """One allocator/report run's regime-tilt outcome — ALWAYS a proposal.

    ``tilt_weights`` are the per-pod weights after the regime-tilt stage
    (``allocator.allocate`` stage 3) and before the drawdown ladder — the
    tilt's own effect, not the final applied-if-it-were-applied weights.
    """

    as_of: str
    effective_regime: Optional[str]
    candidate_regime: Optional[str]
    rotated: bool
    reason: str
    preregistration_ref: str
    tilt_weights: Mapping[str, float]


def tilt_proposal_from_allocation(as_of: Any, result: Any) -> TiltProposal:
    """Adapt an ``allocator.AllocationResult``-shaped object into a proposal.

    Duck-typed: reads ``result.stages`` (for the stage named
    ``"regime_tilt"``), ``result.regime_decision``, and
    ``result.policy.tilt_table.preregistration_ref`` without importing
    ``allocator`` anywhere in this module. Deliberately reads ONLY the
    regime-tilt stage, never the drawdown-ladder-adjusted final weights —
    this is what keeps a memo section titled "proposals" from ever
    reporting a weight that was actually applied to capital.
    """
    tilt_stage = next((s for s in result.stages if s.name == "regime_tilt"), None)
    weights = dict(tilt_stage.weights) if tilt_stage is not None else {}
    decision = result.regime_decision
    return TiltProposal(
        as_of=str(as_of),
        effective_regime=decision.effective_regime,
        candidate_regime=decision.candidate_regime,
        rotated=bool(decision.rotated),
        reason=decision.reason,
        preregistration_ref=result.policy.tilt_table.preregistration_ref,
        tilt_weights=weights,
    )


@dataclass(frozen=True)
class PredicateGauge:
    """One revival predicate's live proximity to tripping (SPEC §9, §15).

    ``current``/``proximity`` are ``None`` when the readings snapshot the
    caller supplied has no usable value for ``metric`` — never a
    fabricated reading. ``tripped`` mirrors what
    ``lifecycle.warden.evaluate_cryo_record`` would report for this single
    predicate; revival itself requires every predicate on a tribute to
    trip simultaneously (SPEC §7), which this gauge does not decide.
    """

    tribute_id: str
    metric: str
    op: str
    threshold: float
    current: Optional[float]
    proximity: Optional[float]
    tripped: bool


def _is_missing(value: Any) -> bool:
    """True for anything that is not a finite number — "no usable reading", not "0".

    Mirrors ``lifecycle.predicates``'s measurability test exactly, and must
    keep doing so: everything this screens out is something
    ``evaluate_predicate`` refuses (``UnmeasurableReadingError``), and the
    contract of this module is that a report generator renders an explicit
    "no data" gauge instead of raising. ``None`` and NaN are the common
    cases; ±inf is a computation that blew up rather than a measurement, and
    a ``bool`` would compare as 0/1 against a threshold and gauge with total
    confidence.
    """
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return True
    try:
        return not math.isfinite(float(value))
    except (TypeError, ValueError):  # pragma: no cover - a Real that will not convert
        return True


def _proximity(threshold: float, current: float, *, tripped: bool) -> float:
    """How close ``current`` sits to tripping, in [0, 1].

    ``1.0`` only when ``tripped`` is True (supplied by the caller from
    ``evaluate_predicate``, the canonical comparison) — a live gauge must
    never claim 100% while the predicate is still open. Otherwise a
    threshold-relative distance, capped below 1.0 and floored at 0.0. Same
    shape as ``mission_control.pages.cryochamber.predicate_proximity``,
    reimplemented here free of that module's Streamlit/frontmatter-dict
    dependencies and delegating the trip decision to
    ``lifecycle.predicates`` instead of re-deriving operator semantics.
    """
    if tripped:
        return 1.0
    scale = abs(threshold) if threshold else 1.0
    distance = abs(current - threshold) / scale
    return max(0.0, min(0.99, 1.0 - min(distance, 1.0)))


def predicate_gauges(record: CryoRecord, readings: Mapping[str, float]) -> Tuple[PredicateGauge, ...]:
    """Every predicate on ``record``, gauged against ``readings``.

    Never raises on a missing or NaN reading, unlike
    ``lifecycle.predicates.evaluate_predicate`` (which raises
    ``MissingReadingError`` by design — correct for the Warden's nightly
    fail-loud job, wrong for a report generator that must still produce a
    complete memo when a metric has not been wired yet or lacks enough
    history, which is the expected state for most of the Cryochamber
    today). A gap renders as an explicit "no data" gauge instead — and a
    NaN reading is intercepted before it reaches a bare ``<=``/``>=``
    comparison, which would otherwise silently read as "not tripped"
    (Python's NaN comparisons are always False except ``!=``), exactly the
    silent-NaN-as-calm failure mode ``observatory.engine`` was built to
    avoid for its own features.
    """
    gauges = []
    for predicate in record.predicates:
        raw = readings.get(predicate.metric)
        if _is_missing(raw):
            gauges.append(
                PredicateGauge(
                    tribute_id=record.tribute_id,
                    metric=predicate.metric,
                    op=predicate.op,
                    threshold=predicate.value,
                    current=None,
                    proximity=None,
                    tripped=False,
                )
            )
            continue
        current = float(raw)
        tripped = evaluate_predicate(predicate, readings)
        gauges.append(
            PredicateGauge(
                tribute_id=record.tribute_id,
                metric=predicate.metric,
                op=predicate.op,
                threshold=predicate.value,
                current=current,
                proximity=_proximity(predicate.value, current, tripped=tripped),
                tripped=tripped,
            )
        )
    return tuple(gauges)
