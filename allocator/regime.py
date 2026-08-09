"""Regime-tilt hooks with hysteresis — interface-only (SPEC §11, deliverable 5).

SPEC §11: "Regime rotation (pre-registered, with hysteresis): Observatory
regime must persist ≥ N days (default 5) before tilts apply; rotation frequency
capped (≤ 1 structural rotation / 2 weeks); tilt table written in RULES.md
before going live."

The Observatory (SPEC §13) has not landed, so this module ships the *mechanism*
and none of the *numbers*. Concretely:

* The hysteresis state machine is complete and fully tested here. It is a pure
  function of a regime-label history, so it can be pinned against synthetic
  sequences today without an Observatory to produce real ones.
* The tilt table is an empty, inert default (:meth:`RegimeTiltTable.neutral`),
  which returns a multiplier of exactly 1.0 for every pod. The allocator
  therefore runs end-to-end today with regime tilts as a no-op.
* A tilt table with actual multipliers cannot be applied without a
  ``preregistration_ref`` pointing at the RULES.md amendment that declared it.
  Constructing one without that reference raises
  :class:`~allocator.errors.PreRegistrationError`.

That last point is the one worth being stubborn about. A regime tilt is a free
parameter with a very high capacity to fit the past — "we would have been
underweight that pod in the high-vol regime" is available for free after any
drawdown. Pre-registration is what separates a tilt from a post-hoc excuse, and
the check belongs in the code that applies the tilt, not in a reviewer's memory.

**Why hysteresis at all.** Without it, a regime label that flickers between two
values on consecutive days would rebalance the whole book every day, paying the
turnover cost of a structural rotation for noise. The persistence requirement
says a new regime must hold for N days before anything moves; the rotation cap
says that even a genuinely persistent new regime cannot move the book more than
once a fortnight.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

from allocator.errors import PolicyError, PreRegistrationError

DEFAULT_PERSISTENCE_DAYS = 5
DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS = 14


class RegimeObservation:
    """One Observatory reading: a discrete regime label plus its confidence.

    Mirrors SPEC §13's stated output ("a discrete regime label + confidence").
    The allocator treats the label as opaque — the Observatory owns the
    vocabulary, and hard-coding a regime taxonomy here would mean two places to
    change when it grows.
    """

    __slots__ = ("as_of", "label", "confidence")

    def __init__(self, as_of: _dt.date, label: str, confidence: float = 1.0) -> None:
        if not isinstance(as_of, _dt.date) or isinstance(as_of, _dt.datetime):
            raise PolicyError(f"as_of must be a datetime.date, got {type(as_of).__name__}")
        if not isinstance(label, str) or not label.strip():
            raise PolicyError("regime label must be a non-empty string")
        try:
            conf = float(confidence)
        except (TypeError, ValueError) as exc:
            raise PolicyError(f"confidence must be a real number, got {confidence!r}") from exc
        if not math.isfinite(conf) or not 0.0 <= conf <= 1.0:
            raise PolicyError(f"confidence must lie in [0, 1], got {confidence!r}")
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "label", label.strip())
        object.__setattr__(self, "confidence", conf)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("RegimeObservation is immutable")

    def __repr__(self) -> str:
        return (
            f"RegimeObservation(as_of={self.as_of!r}, label={self.label!r}, "
            f"confidence={self.confidence!r})"
        )


class HysteresisPolicy:
    """Pre-registered hysteresis parameters (SPEC §11 defaults: 5 days, 14 days)."""

    __slots__ = ("persistence_days", "min_days_between_rotations", "min_confidence")

    def __init__(
        self,
        persistence_days: int = DEFAULT_PERSISTENCE_DAYS,
        min_days_between_rotations: int = DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS,
        min_confidence: float = 0.0,
    ) -> None:
        for name, value in (
            ("persistence_days", persistence_days),
            ("min_days_between_rotations", min_days_between_rotations),
        ):
            if not isinstance(value, int) or isinstance(value, bool):
                raise PolicyError(f"{name} must be an int, got {type(value).__name__}")
        if persistence_days < 1:
            raise PolicyError(f"persistence_days must be at least 1, got {persistence_days}")
        if min_days_between_rotations < 0:
            raise PolicyError(
                f"min_days_between_rotations must be non-negative, got {min_days_between_rotations}"
            )
        conf = float(min_confidence)
        if not math.isfinite(conf) or not 0.0 <= conf <= 1.0:
            raise PolicyError(f"min_confidence must lie in [0, 1], got {min_confidence!r}")
        object.__setattr__(self, "persistence_days", persistence_days)
        object.__setattr__(self, "min_days_between_rotations", min_days_between_rotations)
        object.__setattr__(self, "min_confidence", conf)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("HysteresisPolicy is immutable")

    def __repr__(self) -> str:
        return (
            f"HysteresisPolicy(persistence_days={self.persistence_days}, "
            f"min_days_between_rotations={self.min_days_between_rotations}, "
            f"min_confidence={self.min_confidence})"
        )


class RegimeTiltTable:
    """A pre-registered map from regime label to per-pod weight multipliers.

    Empty by default. A table with any actual multiplier requires a
    ``preregistration_ref`` — the RULES.md amendment that declared it before it
    was allowed to move capital (SPEC §11).
    """

    __slots__ = ("preregistration_ref", "_tilts")

    def __init__(
        self,
        preregistration_ref: str,
        tilts: "Optional[Mapping[str, Mapping[str, float]]]" = None,
    ) -> None:
        table = {} if tilts is None else {
            str(regime): {str(pod): float(mult) for pod, mult in per_pod.items()}
            for regime, per_pod in tilts.items()
        }
        has_tilts = any(per_pod for per_pod in table.values())
        if has_tilts and (not isinstance(preregistration_ref, str) or not preregistration_ref.strip()):
            raise PreRegistrationError(
                "a regime tilt table with multipliers requires a preregistration_ref naming "
                "the RULES.md amendment that declared it (SPEC §11: 'tilt table written in "
                "RULES.md before going live'). A tilt invented after a drawdown is not a "
                "regime model."
            )
        for regime, per_pod in table.items():
            for pod, mult in per_pod.items():
                if not math.isfinite(mult):
                    raise PolicyError(f"tilt for {regime!r}/{pod!r} must be finite, got {mult!r}")
                if mult <= 0.0:
                    raise PolicyError(
                        f"tilt for {regime!r}/{pod!r} must be strictly positive, got {mult!r}; "
                        "zeroing a pod is a benching decision and belongs to the drawdown ladder"
                    )
        object.__setattr__(self, "preregistration_ref", str(preregistration_ref).strip())
        object.__setattr__(self, "_tilts", table)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("RegimeTiltTable is immutable")

    @classmethod
    def neutral(cls) -> "RegimeTiltTable":
        """The shipped default: no tilts, every multiplier exactly 1.0.

        This is what "interface-only until the Observatory lands" means in
        practice — the pipeline runs, the hook is wired, and nothing tilts.
        """
        return cls(preregistration_ref="none: neutral table, no tilts applied", tilts=None)

    @property
    def is_neutral(self) -> bool:
        return not any(per_pod for per_pod in self._tilts.values())

    @property
    def regimes(self) -> "Tuple[str, ...]":
        return tuple(sorted(self._tilts))

    def multipliers_for(
        self, regime: "Optional[str]", pod_ids: "Sequence[str]"
    ) -> "Dict[str, float]":
        """Per-pod multipliers for ``regime``; 1.0 for anything not tilted.

        An unknown regime label is *not* an error — it yields the neutral
        vector. The Observatory may emit a label this table has never seen, and
        the safe response to "we have no pre-registered view on this regime" is
        to do nothing, not to refuse to allocate.
        """
        per_pod = self._tilts.get(regime, {}) if regime is not None else {}
        return {pod: float(per_pod.get(pod, 1.0)) for pod in pod_ids}

    def __repr__(self) -> str:
        return (
            f"RegimeTiltTable(preregistration_ref={self.preregistration_ref!r}, "
            f"regimes={self.regimes!r}, is_neutral={self.is_neutral})"
        )


class RegimeDecision:
    """What the hysteresis gate concluded, and why."""

    __slots__ = ("effective_regime", "candidate_regime", "rotated", "reason", "persisted_days")

    def __init__(
        self,
        effective_regime: "Optional[str]",
        candidate_regime: "Optional[str]",
        rotated: bool,
        reason: str,
        persisted_days: int,
    ) -> None:
        self.effective_regime = effective_regime
        self.candidate_regime = candidate_regime
        self.rotated = rotated
        self.reason = reason
        self.persisted_days = persisted_days

    def __repr__(self) -> str:
        return (
            f"RegimeDecision(effective_regime={self.effective_regime!r}, "
            f"candidate_regime={self.candidate_regime!r}, rotated={self.rotated}, "
            f"persisted_days={self.persisted_days}, reason={self.reason!r})"
        )


def _run_length_days(
    history: "Tuple[RegimeObservation, ...]", label: str, min_confidence: float
) -> int:
    """Calendar days the trailing unbroken run of ``label`` has covered.

    Counted as a calendar span (last date − first date of the run, + 1), not as
    a count of observations, so a missed Observatory reading does not silently
    shorten a regime that in fact persisted. An observation below
    ``min_confidence`` breaks the run: a low-confidence reading is not evidence
    the regime held.
    """
    run_start = None
    for obs in reversed(history):
        if obs.label != label or obs.confidence < min_confidence:
            break
        run_start = obs.as_of
    if run_start is None:
        return 0
    return (history[-1].as_of - run_start).days + 1


def resolve_regime(
    history: "Sequence[RegimeObservation]",
    policy: "Optional[HysteresisPolicy]" = None,
    current_regime: "Optional[str]" = None,
    last_rotation_on: "Optional[_dt.date]" = None,
) -> RegimeDecision:
    """Apply SPEC §11 hysteresis to an Observatory regime history.

    ``current_regime`` is the regime the book is *currently positioned for*
    (``None`` before the first rotation); ``last_rotation_on`` is when that
    positioning last changed. Both are caller-held state — this function is
    pure, so the same history always yields the same decision and the whole
    gate is testable without a database.
    """
    active = HysteresisPolicy() if policy is None else policy
    if type(active) is not HysteresisPolicy:
        raise PolicyError(f"policy must be a HysteresisPolicy, got {type(active).__name__}")

    observations = tuple(history)
    for obs in observations:
        if type(obs) is not RegimeObservation:
            raise PolicyError(
                f"regime history must contain RegimeObservation instances, got "
                f"{type(obs).__name__}"
            )
    for prev, nxt in zip(observations, observations[1:]):
        if nxt.as_of <= prev.as_of:
            raise PolicyError(
                "regime history must be strictly increasing in as_of; "
                f"{prev.as_of} is followed by {nxt.as_of}"
            )
    if last_rotation_on is not None and (
        not isinstance(last_rotation_on, _dt.date) or isinstance(last_rotation_on, _dt.datetime)
    ):
        raise PolicyError("last_rotation_on must be a datetime.date or None")

    if not observations:
        return RegimeDecision(
            effective_regime=current_regime,
            candidate_regime=None,
            rotated=False,
            reason="no Observatory readings; holding current positioning",
            persisted_days=0,
        )

    latest = observations[-1]
    if latest.confidence < active.min_confidence:
        return RegimeDecision(
            effective_regime=current_regime,
            candidate_regime=None,
            rotated=False,
            reason=(
                f"latest reading {latest.label!r} has confidence {latest.confidence:.3f} "
                f"below the {active.min_confidence:.3f} floor; holding current positioning"
            ),
            persisted_days=0,
        )

    candidate = latest.label
    persisted = _run_length_days(observations, candidate, active.min_confidence)

    if candidate == current_regime:
        return RegimeDecision(
            effective_regime=current_regime,
            candidate_regime=candidate,
            rotated=False,
            reason=f"regime {candidate!r} unchanged; no rotation needed",
            persisted_days=persisted,
        )

    if persisted < active.persistence_days:
        return RegimeDecision(
            effective_regime=current_regime,
            candidate_regime=candidate,
            rotated=False,
            reason=(
                f"regime {candidate!r} has persisted {persisted}/{active.persistence_days} "
                "days; holding current positioning"
            ),
            persisted_days=persisted,
        )

    if last_rotation_on is not None:
        days_since = (latest.as_of - last_rotation_on).days
        if days_since < active.min_days_between_rotations:
            return RegimeDecision(
                effective_regime=current_regime,
                candidate_regime=candidate,
                rotated=False,
                reason=(
                    f"regime {candidate!r} qualifies but the rotation cap binds: "
                    f"{days_since}/{active.min_days_between_rotations} days since the last "
                    "structural rotation"
                ),
                persisted_days=persisted,
            )

    return RegimeDecision(
        effective_regime=candidate,
        candidate_regime=candidate,
        rotated=True,
        reason=(
            f"rotating to {candidate!r}: persisted {persisted} days "
            f"(>= {active.persistence_days}) and the rotation cap is clear"
        ),
        persisted_days=persisted,
    )


def tilt_multipliers(
    table: RegimeTiltTable, decision: RegimeDecision, pod_ids: "Sequence[str]"
) -> "Dict[str, float]":
    """Per-pod tilt multipliers implied by a hysteresis decision.

    Tilts follow the *effective* regime — what the book is positioned for after
    hysteresis — never the raw latest label. That is the entire point of the
    gate: a candidate regime that has not earned a rotation must not tilt.
    """
    if type(table) is not RegimeTiltTable:
        raise PolicyError(f"table must be a RegimeTiltTable, got {type(table).__name__}")
    if type(decision) is not RegimeDecision:
        raise PolicyError(f"decision must be a RegimeDecision, got {type(decision).__name__}")
    return table.multipliers_for(decision.effective_regime, pod_ids)
