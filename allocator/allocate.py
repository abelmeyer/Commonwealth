"""The allocation pipeline: live evidence in, target weights out (SPEC §11).

This module contains the only public entry point that produces an allocation,
and it is the only place where the ordering of the four stages is decided. The
ordering is load-bearing, so it is stated here rather than left implicit:

    1. BASELINE   risk parity over the Ledoit-Wolf covariance of live returns
                  (or the mean-CVaR / mean-variance program), summing to 1.
    2. SCALE      multiply by each pod's live-performance multiplier,
                  RENORMALISE to 1. This stage is *relative*: it decides who
                  gets more of the book, not how much book there is.
    3. TILT       multiply by the hysteresis-gated regime tilts,
                  RENORMALISE to 1. Also relative, same reasoning.
    3b. GROSS     (only when the policy carries a RULES §5 rotation table)
                  multiply every weight by the regime's absolute gross,
                  **NO RENORMALISATION**: "stress -> 60% gross" takes 40% of
                  the book off the table, so the released weight goes to cash
                  exactly as the ladder's does.
    4. LADDER     multiply by the drawdown rung (1.0 / 0.5 / 0.0),
                  **NO RENORMALISATION**. This stage is *absolute*: capital cut
                  from a drawn-down pod is released to cash, not handed to its
                  neighbours.

Stage 4 is last and un-renormalised for the reason set out at length in
:mod:`allocator.ladder`: renormalising after the ladder would mean a pod hitting
−8% causes every other pod to lever up, leaving total portfolio risk unchanged
by a rule whose only purpose is to reduce it. The invariant that encodes this —
``sum(weights) + cash_weight == 1`` — is pinned in ``tests/allocator/test_allocate.py``.

The result carries a stage-by-stage audit trail. An allocation that moves real
money should be reconstructible line by line months later, and "the risk-parity
baseline was 0.31, performance scaling took it to 0.36, the ladder halved it to
0.18" is the record that makes a post-mortem possible.

**What this module does not do**, and what no module in this package does:
place an order, hold an exchange credential, read a risk config, or write
anywhere. It computes numbers. Handing those numbers to capital is a separate,
human-approved step outside this package — CLAUDE.md: "Only the allocator +
human approval move capital", and the allocator's half of that is arithmetic.
``tests/allocator/test_no_capital_access.py`` enforces it by scanning the source.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

import numpy as np

from allocator.covariance import ledoit_wolf_covariance, pod_covariance
from allocator.errors import AllocatorError, PolicyError
from allocator.ladder import LadderRung, apply_ladder
from allocator.performance import (
    LiveScenarioSet,
    LiveTrackRecord,
    drawdowns_from_live,
    require_live_track_records,
    scenarios_from_live,
)
from allocator.policy import (
    METHOD_MEAN_CVAR,
    METHOD_MEAN_VARIANCE,
    METHOD_RISK_PARITY,
    AllocationPolicy,
)
from allocator.regime import RegimeDecision, RegimeObservation, resolve_regime, tilt_multipliers
from allocator.risk_parity import risk_parity_weights
from allocator.scaling import PerformanceScale, as_multiplier_map, performance_multipliers


class StageWeights:
    """One stage of the pipeline, recorded for the audit trail."""

    __slots__ = ("name", "weights", "note")

    def __init__(self, name: str, weights: "Mapping[str, float]", note: str) -> None:
        self.name = name
        self.weights = dict(weights)
        self.note = note

    def total(self) -> float:
        return float(sum(self.weights.values()))

    def __repr__(self) -> str:
        return f"StageWeights(name={self.name!r}, total={self.total():.6f}, note={self.note!r})"


class AllocationResult:
    """Target weights plus the complete reasoning that produced them."""

    __slots__ = (
        "pod_ids",
        "weights",
        "cash_weight",
        "rungs",
        "stages",
        "performance_scales",
        "regime_decision",
        "policy",
        "shrinkage",
        "as_of",
    )

    def __init__(
        self,
        pod_ids: "Tuple[str, ...]",
        weights: "Mapping[str, float]",
        cash_weight: float,
        rungs: "Mapping[str, LadderRung]",
        stages: "Tuple[StageWeights, ...]",
        performance_scales: "Tuple[PerformanceScale, ...]",
        regime_decision: RegimeDecision,
        policy: AllocationPolicy,
        shrinkage: "Optional[float]",
        as_of: "Optional[_dt.date]",
    ) -> None:
        self.pod_ids = pod_ids
        self.weights = dict(weights)
        self.cash_weight = cash_weight
        self.rungs = dict(rungs)
        self.stages = stages
        self.performance_scales = performance_scales
        self.regime_decision = regime_decision
        self.policy = policy
        self.shrinkage = shrinkage
        self.as_of = as_of

    @property
    def total_allocated(self) -> float:
        return float(sum(self.weights.values()))

    @property
    def benched(self) -> "Tuple[str, ...]":
        return tuple(sorted(p for p, r in self.rungs.items() if r is LadderRung.BENCHED))

    @property
    def halved(self) -> "Tuple[str, ...]":
        return tuple(sorted(p for p, r in self.rungs.items() if r is LadderRung.HALVED))

    def weight_vector(self) -> np.ndarray:
        """Final weights in ``pod_ids`` order."""
        return np.array([self.weights[pod] for pod in self.pod_ids], dtype=float)

    def explain(self) -> str:
        """A human-readable account of the run, for the PR/Ledger/Mission Control."""
        lines = [
            f"allocation as of {self.as_of} — method={self.policy.method}",
            f"  regime: {self.regime_decision.reason}",
        ]
        for stage in self.stages:
            rendered = ", ".join(
                f"{pod}={stage.weights[pod]:.4f}" for pod in self.pod_ids if pod in stage.weights
            )
            lines.append(f"  [{stage.name}] {rendered}  ({stage.note})")
        for scale in self.performance_scales:
            lines.append(f"  scaling {scale.pod_id}: {scale.reason}")
        for pod in self.pod_ids:
            lines.append(f"  ladder {pod}: {self.rungs[pod].value}")
        lines.append(
            f"  allocated {self.total_allocated:.4f}, cash {self.cash_weight:.4f}"
        )
        return "\n".join(lines)

    def __repr__(self) -> str:
        return (
            f"AllocationResult(method={self.policy.method!r}, "
            f"allocated={self.total_allocated:.4f}, cash={self.cash_weight:.4f}, "
            f"benched={self.benched!r}, halved={self.halved!r})"
        )


def _normalise(weights: "Mapping[str, float]") -> "Dict[str, float]":
    total = float(sum(weights.values()))
    if not math.isfinite(total) or total <= 0.0:
        raise AllocatorError(
            "a relative stage reduced total weight to zero; this should be unreachable "
            "because performance and tilt multipliers are both strictly positive by "
            "construction. Treat it as a bug, not as a reason to allocate nothing."
        )
    return {pod: float(w) / total for pod, w in weights.items()}


def _baseline_weights(
    scenarios: LiveScenarioSet, policy: AllocationPolicy
) -> "Tuple[Dict[str, float], Optional[float], str]":
    """Stage 1. Returns (weights, ledoit_wolf_shrinkage, note)."""
    if policy.method == METHOD_RISK_PARITY:
        if policy.shrink_covariance:
            sigma, shrinkage = ledoit_wolf_covariance(scenarios)
        else:
            sigma, shrinkage = pod_covariance(scenarios, shrink=False), None
        weights = risk_parity_weights(sigma)
        note = (
            "equal risk contribution over the live covariance"
            + (f", Ledoit-Wolf shrinkage {shrinkage:.4f}" if shrinkage is not None else "")
        )
        return dict(zip(scenarios.pod_ids, (float(w) for w in weights))), shrinkage, note

    # cvxpy-backed programs. Imported here rather than at module scope so that
    # `import allocator` succeeds without cvxpy (D-031/D-088) — the risk-parity
    # path above must keep working in CI.
    from allocator.cvar import mean_cvar_weights, mean_variance_weights

    if policy.method == METHOD_MEAN_CVAR:
        result = mean_cvar_weights(
            scenarios,
            alpha=policy.cvar_alpha,
            risk_aversion=policy.risk_aversion,
            target_return=policy.target_return,
            max_weight=policy.max_pod_weight,
        )
        note = f"mean-CVaR at alpha={policy.cvar_alpha}, risk_aversion={policy.risk_aversion}"
    elif policy.method == METHOD_MEAN_VARIANCE:
        result = mean_variance_weights(
            scenarios,
            risk_aversion=policy.risk_aversion,
            target_return=policy.target_return,
            max_weight=policy.max_pod_weight,
            alpha=policy.cvar_alpha,
            shrink=policy.shrink_covariance,
        )
        note = f"mean-variance at risk_aversion={policy.risk_aversion}"
    else:  # pragma: no cover - AllocationPolicy validates the method
        raise PolicyError(f"unhandled method {policy.method!r}")

    shrinkage = None
    if policy.shrink_covariance:
        _, shrinkage = ledoit_wolf_covariance(scenarios)
    return result.as_map(), shrinkage, note


def allocate(
    records: "Sequence[LiveTrackRecord]",
    policy: "Optional[AllocationPolicy]" = None,
    regime_history: "Sequence[RegimeObservation]" = (),
    current_regime: "Optional[str]" = None,
    last_rotation_on: "Optional[_dt.date]" = None,
    as_of: "Optional[_dt.date]" = None,
) -> AllocationResult:
    """Compute target weights for a set of victor pods from their live tracks.

    The only input describing performance is ``records``: a sequence of
    :class:`~allocator.performance.LiveTrackRecord`. There is no parameter here,
    or anywhere else in this package, that accepts a Sharpe ratio, a return
    series, or any other statistic a backtest could supply (SPEC §11,
    Track AB deliverable 4).

    ``as_of`` defaults to the last date on which every pod was jointly
    observed — derived from the data, never from a clock. A wall-clock default
    would make the same inputs produce different audit records on different
    days, and this function is pure by design.
    """
    active = AllocationPolicy() if policy is None else policy
    if type(active) is not AllocationPolicy:
        raise PolicyError(f"policy must be an AllocationPolicy, got {type(active).__name__}")

    recs = require_live_track_records(records)
    scenarios = scenarios_from_live(recs)
    pod_ids = scenarios.pod_ids
    last_observed = scenarios.known_ts[-1]
    effective_as_of = last_observed if as_of is None else as_of
    if not isinstance(effective_as_of, _dt.date) or isinstance(effective_as_of, _dt.datetime):
        raise PolicyError("as_of must be a datetime.date or None")
    if effective_as_of < last_observed:
        # Two-timestamp rule (CLAUDE.md), enforced rather than trusted. Every
        # statistic below — the covariance, each pod's live Sharpe, each pod's
        # drawdown — is computed from the records as given. Accepting an as_of
        # earlier than the last observation would stamp a decision with a date
        # at which the allocator had not yet seen the data it just used, which
        # is a look-ahead that would silently flatter any walk-forward study
        # built on this function.
        raise PolicyError(
            f"as_of {effective_as_of} precedes the last joint observation {last_observed}; "
            "the allocator reads every observation it is given, so a backdated as_of would "
            "be a look-ahead. Truncate the records to as_of instead (see "
            "allocator.counterfactual.walk_forward_weights, which does exactly this)."
        )

    stages = []

    # --- Stage 1: baseline -------------------------------------------------
    baseline, shrinkage, note = _baseline_weights(scenarios, active)
    stages.append(StageWeights("baseline", baseline, note))

    # --- Stage 2: live-performance scaling (relative) ----------------------
    scales = performance_multipliers(recs, active.scaling)
    multipliers = as_multiplier_map(scales)
    scaled = _normalise({pod: baseline[pod] * multipliers[pod] for pod in pod_ids})
    stages.append(
        StageWeights(
            "live_performance",
            scaled,
            "scaled on live risk-adjusted performance, renormalised to 1",
        )
    )

    # --- Stage 3: regime tilt with hysteresis (relative) --------------------
    decision = resolve_regime(
        regime_history,
        policy=active.hysteresis,
        current_regime=current_regime,
        last_rotation_on=last_rotation_on,
    )
    if active.rotation_table is not None:
        # RULES §5 path: family-keyed relative tilts, then an ABSOLUTE gross.
        tilts = active.rotation_table.pod_multipliers(
            decision.effective_regime, active.pod_families, pod_ids
        )
        tilted = _normalise({pod: scaled[pod] * tilts[pod] for pod in pod_ids})
        stages.append(
            StageWeights(
                "regime_tilt",
                tilted,
                f"rotation table {active.rotation_table.preregistration_ref!r}: "
                f"{decision.reason}",
            )
        )
        # --- Stage 3b: regime gross (absolute; releases to cash) ------------
        # "Stress -> 60% gross" means the whole book shrinks and the released
        # 40% goes to cash. Renormalising here would keep the book fully
        # invested through a deleveraging regime, inverting the row's purpose
        # — same reasoning as the ladder, so the same no-renormalisation rule.
        gross = active.rotation_table.gross_for(decision.effective_regime)
        released_by_gross = 1.0 - gross
        pre_ladder = {pod: w * gross for pod, w in tilted.items()}
        stages.append(
            StageWeights(
                "regime_gross",
                pre_ladder,
                f"gross {gross:.0%} for regime {decision.effective_regime!r}; "
                f"released {released_by_gross:.4f} to cash (not redistributed)",
            )
        )
    else:
        tilts = tilt_multipliers(active.tilt_table, decision, pod_ids)
        tilted = _normalise({pod: scaled[pod] * tilts[pod] for pod in pod_ids})
        stages.append(
            StageWeights(
                "regime_tilt",
                tilted,
                f"tilt table {active.tilt_table.preregistration_ref!r}: {decision.reason}",
            )
        )
        released_by_gross = 0.0
        pre_ladder = tilted

    # --- Stage 4: drawdown ladder (absolute; releases to cash) --------------
    if active.apply_ladder:
        drawdowns = drawdowns_from_live(recs)
        outcome = apply_ladder(pre_ladder, drawdowns)
        final = outcome.weights
        cash = released_by_gross + outcome.released_weight
        rungs = outcome.rungs
        stages.append(
            StageWeights(
                "drawdown_ladder",
                final,
                f"ladder released {outcome.released_weight:.4f} to cash (not redistributed)",
            )
        )
    else:
        final = dict(pre_ladder)
        cash = released_by_gross
        rungs = {pod: LadderRung.FULL for pod in pod_ids}
        stages.append(
            StageWeights(
                "drawdown_ladder",
                final,
                "ladder disabled by policy (counterfactual arm only)",
            )
        )

    return AllocationResult(
        pod_ids=pod_ids,
        weights=final,
        cash_weight=cash,
        rungs=rungs,
        stages=tuple(stages),
        performance_scales=scales,
        regime_decision=decision,
        policy=active,
        shrinkage=shrinkage,
        as_of=effective_as_of,
    )
