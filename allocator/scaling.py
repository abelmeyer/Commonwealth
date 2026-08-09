"""Scaling on LIVE risk-adjusted performance (SPEC §11, deliverable 4).

SPEC §11: the allocator "scales with **live** (never backtest) risk-adjusted
performance". The type-level half of that guarantee lives in
:mod:`allocator.performance`; this module is the arithmetic half — how a live
track becomes a multiplier on a pod's baseline weight.

Note what this module's public function takes: a
:class:`~allocator.performance.LiveTrackRecord`. Not a Sharpe. The statistic is
computed *inside*, from settled observations, which is why there is no
signature anywhere in this package through which a backtest number could enter.

**Statistical honesty, which is the whole project's thesis applied to itself.**
A Sharpe ratio estimated from a short live track is mostly noise: its standard
error is roughly sqrt((1 + S²/2)/n), so 40 days of live data on a pod with a
true Sharpe of 0 will routinely show ±1. Sizing capital on that number
unshrunk means chasing the pod that got lucky last month. Two defences, both
pre-registered as policy rather than tuned per pod:

1. **A hard minimum track.** Below :attr:`ScalingPolicy.min_observations`, the
   multiplier is exactly 1.0 — the pod is held at its risk-parity baseline
   weight. Not scaled down (it has done nothing wrong), not scaled up (it has
   proved nothing).

2. **Shrinkage toward neutral by track length.** Above the minimum, the excess
   Sharpe is multiplied by ``n / (n + shrinkage_observations)``, so a 60-day
   track with the default 120-day constant gets a third of the tilt a very long
   track would get for the same measured number, and the tilt approaches full
   strength only as the evidence does.

Then a clipped linear map into ``[min_multiplier, max_multiplier]``. Bounded on
both sides on purpose: an unbounded map lets one pod's good quarter consume the
book, and a multiplier that can reach 0 would be a benching decision taken by
the performance stage, where it would be silently renormalised away rather than
released to cash. Benching belongs to the ladder (:mod:`allocator.ladder`),
which is the only stage permitted to zero a pod.
"""
from __future__ import annotations

import math
from typing import Dict, Optional, Sequence, Tuple

from allocator.errors import (
    InsufficientLiveTrackError,
    PolicyError,
    UndefinedStatisticError,
)
from allocator.performance import LiveTrackRecord, require_live_track_records


class ScalingPolicy:
    """Pre-registered parameters for the live-performance scaling stage.

    Immutable, validated on construction, and carried on
    :class:`~allocator.policy.AllocationPolicy` so a run's scaling behaviour is
    fully described by one object that can be logged alongside its output.
    """

    __slots__ = (
        "min_observations",
        "shrinkage_observations",
        "neutral_sharpe",
        "sensitivity",
        "min_multiplier",
        "max_multiplier",
    )

    def __init__(
        self,
        min_observations: int = 60,
        shrinkage_observations: int = 120,
        neutral_sharpe: float = 0.0,
        sensitivity: float = 0.25,
        min_multiplier: float = 0.5,
        max_multiplier: float = 1.5,
    ) -> None:
        if not isinstance(min_observations, int) or isinstance(min_observations, bool):
            raise PolicyError("min_observations must be an int")
        if min_observations < 2:
            raise PolicyError(
                f"min_observations must be at least 2 (a Sharpe needs two points), "
                f"got {min_observations}"
            )
        if not isinstance(shrinkage_observations, int) or isinstance(shrinkage_observations, bool):
            raise PolicyError("shrinkage_observations must be an int")
        if shrinkage_observations < 0:
            raise PolicyError(
                f"shrinkage_observations must be non-negative, got {shrinkage_observations}"
            )
        for name, value in (
            ("neutral_sharpe", neutral_sharpe),
            ("sensitivity", sensitivity),
            ("min_multiplier", min_multiplier),
            ("max_multiplier", max_multiplier),
        ):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise PolicyError(f"{name} must be a real number, got {value!r}")
            if not math.isfinite(float(value)):
                raise PolicyError(f"{name} must be finite, got {value!r}")
        if sensitivity < 0.0:
            raise PolicyError(
                f"sensitivity must be non-negative, got {sensitivity}; a negative value "
                "would allocate *away* from pods that are performing"
            )
        if min_multiplier <= 0.0:
            raise PolicyError(
                f"min_multiplier must be strictly positive, got {min_multiplier}; zeroing a "
                "pod is a benching decision and belongs to the drawdown ladder, where the "
                "released capital goes to cash instead of being renormalised across pods"
            )
        if min_multiplier > 1.0:
            raise PolicyError(f"min_multiplier must not exceed 1.0, got {min_multiplier}")
        if max_multiplier < 1.0:
            raise PolicyError(f"max_multiplier must be at least 1.0, got {max_multiplier}")
        object.__setattr__(self, "min_observations", min_observations)
        object.__setattr__(self, "shrinkage_observations", shrinkage_observations)
        object.__setattr__(self, "neutral_sharpe", float(neutral_sharpe))
        object.__setattr__(self, "sensitivity", float(sensitivity))
        object.__setattr__(self, "min_multiplier", float(min_multiplier))
        object.__setattr__(self, "max_multiplier", float(max_multiplier))

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("ScalingPolicy is immutable")

    @classmethod
    def neutral(cls) -> "ScalingPolicy":
        """A policy that never scales: every multiplier is exactly 1.0.

        Used by the SPEC §11 dynamic-vs-static counterfactual as the "static"
        arm, and by any operator who wants the risk-parity baseline unmodified.
        """
        return cls(sensitivity=0.0)

    def __repr__(self) -> str:
        return (
            f"ScalingPolicy(min_observations={self.min_observations}, "
            f"shrinkage_observations={self.shrinkage_observations}, "
            f"neutral_sharpe={self.neutral_sharpe}, sensitivity={self.sensitivity}, "
            f"min_multiplier={self.min_multiplier}, max_multiplier={self.max_multiplier})"
        )


class PerformanceScale:
    """One pod's scaling decision, with the reasoning attached.

    The ``reason`` string is not decoration: an allocator that changes a pod's
    size owes the operator a one-line account of why, and "track too short:
    31/60 observations" is the difference between a reviewable decision and a
    number that appeared.
    """

    __slots__ = ("pod_id", "multiplier", "reason", "observations", "live_sharpe")

    def __init__(
        self,
        pod_id: str,
        multiplier: float,
        reason: str,
        observations: int,
        live_sharpe: "Optional[float]",
    ) -> None:
        self.pod_id = pod_id
        self.multiplier = multiplier
        self.reason = reason
        self.observations = observations
        self.live_sharpe = live_sharpe

    def __repr__(self) -> str:
        return (
            f"PerformanceScale(pod_id={self.pod_id!r}, multiplier={self.multiplier:.6f}, "
            f"reason={self.reason!r})"
        )


def performance_multiplier(
    record: LiveTrackRecord, policy: "Optional[ScalingPolicy]" = None
) -> PerformanceScale:
    """The live-performance multiplier for one pod.

    Takes a live track record — never a performance number. Returns the
    multiplier together with the evidence behind it.
    """
    if type(record) is not LiveTrackRecord:
        raise PolicyError(
            "performance scaling reads a LiveTrackRecord built by "
            f"allocator.live_track_record(...); got {type(record).__name__}"
        )
    active = ScalingPolicy() if policy is None else policy
    if type(active) is not ScalingPolicy:
        raise PolicyError(f"policy must be a ScalingPolicy, got {type(active).__name__}")

    n = len(record)
    if n < active.min_observations:
        return PerformanceScale(
            pod_id=record.pod_id,
            multiplier=1.0,
            reason=(
                f"held at baseline: live track too short to size on "
                f"({n}/{active.min_observations} observations)"
            ),
            observations=n,
            live_sharpe=None,
        )

    try:
        sharpe = record.live_sharpe()
    except (InsufficientLiveTrackError, UndefinedStatisticError) as exc:
        return PerformanceScale(
            pod_id=record.pod_id,
            multiplier=1.0,
            reason=f"held at baseline: live Sharpe undefined ({exc})",
            observations=n,
            live_sharpe=None,
        )

    shrinkage = n / (n + active.shrinkage_observations) if active.shrinkage_observations else 1.0
    excess = (sharpe - active.neutral_sharpe) * shrinkage
    raw = 1.0 + active.sensitivity * excess
    multiplier = min(active.max_multiplier, max(active.min_multiplier, raw))

    if multiplier != raw:
        bound = "max" if multiplier == active.max_multiplier else "min"
        reason = (
            f"live Sharpe {sharpe:.3f} over {n} observations, shrunk by "
            f"{shrinkage:.3f} -> raw {raw:.4f}, clipped at the {bound} multiplier "
            f"{multiplier:.4f}"
        )
    else:
        reason = (
            f"live Sharpe {sharpe:.3f} over {n} observations, shrunk by "
            f"{shrinkage:.3f} -> multiplier {multiplier:.4f}"
        )
    return PerformanceScale(
        pod_id=record.pod_id,
        multiplier=multiplier,
        reason=reason,
        observations=n,
        live_sharpe=sharpe,
    )


def performance_multipliers(
    records: "Sequence[LiveTrackRecord]", policy: "Optional[ScalingPolicy]" = None
) -> "Tuple[PerformanceScale, ...]":
    """:func:`performance_multiplier` across every pod, in the given order."""
    return tuple(
        performance_multiplier(record, policy) for record in require_live_track_records(records)
    )


def as_multiplier_map(scales: "Sequence[PerformanceScale]") -> "Dict[str, float]":
    """Flatten scaling decisions into ``{pod_id: multiplier}``."""
    return {scale.pod_id: scale.multiplier for scale in scales}
