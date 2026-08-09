"""The allocator: per-pod live performance + regime label -> target weights (SPEC §11).

Track AB, BUILD-ONLY. This package is **capital logic** and therefore a D-037
carve-out: it does not merge without the operator's explicit approval.

**What it is.** The allocation mathematics, one level above the pod optimizers:
risk parity across victor pods, a scenario-based mean-CVaR variant with the
mandated MV-vs-CVaR counterfactual, live-performance scaling, the Millennium-
style drawdown ladder, and regime-tilt hooks with hysteresis.

**What it is not, structurally and permanently.** No order placement, no
exchange access, no execution imports, no filesystem, no network, no risk-config
reads. This package imports nothing outside the standard library, numpy,
(lazily) cvxpy, and — lazily, and for exactly one purpose — ``costs``, the
Arena cost aggregate that SPEC §11 mandates as the pod optimizer's turnover
penalty ("c(·) = Arena cost model"; Track BB). ``costs.aggregate`` is pure
arithmetic over its own parameter table — no I/O, no venue access — and it is
the ONLY repository package this one may touch.
``tests/allocator/test_no_capital_access.py`` proves all of it by parsing every
module's AST and scanning its source, the way ``mission_control`` proves itself
read-only, and plants a violation in a throwaway copy to prove the guard can
actually fail. Turning weights into orders is a separate, human-approved step
that lives outside this package (CLAUDE.md: "Only the allocator + human
approval move capital" — this is the arithmetic half of that sentence).

**Live-only, by type.** SPEC §11 requires scaling on live performance and never
on backtest performance. That is enforced structurally, not by convention:
there is no parameter on any public callable in this package that accepts a
Sharpe ratio, an information ratio, or a return series. Performance enters only
as :class:`LiveTrackRecord` — factory-only, non-subclassable, immutable, and
requiring an exchange reconciliation stamp per observation — and every
statistic is computed here from those observations. See
:mod:`allocator.performance` for the full argument and its honest limits.

Worked example::

    import datetime as dt
    from allocator import (
        AllocationPolicy, LiveReturnObservation, allocate, live_track_record,
    )

    obs = [
        LiveReturnObservation(dt.date(2026, 1, 1) + dt.timedelta(days=i), r, f"recon-{i}")
        for i, r in enumerate(returns)
    ]
    pod = live_track_record("pod-alpha", obs)
    result = allocate([pod, other_pod], policy=AllocationPolicy())
    print(result.explain())
    print(result.weights, result.cash_weight)
"""
from __future__ import annotations

from allocator.allocate import AllocationResult, StageWeights, allocate
from allocator.counterfactual import (
    CounterfactualLine,
    DynamicVsStatic,
    compare_dynamic_vs_static,
    walk_forward_weights,
)
from allocator.covariance import (
    annualise_covariance,
    correlation_from_covariance,
    ledoit_wolf_covariance,
    pod_covariance,
    sample_covariance,
)
from allocator.errors import (
    AllocatorError,
    ConvergenceError,
    InsufficientLiveTrackError,
    NotLiveEvidenceError,
    PolicyError,
    PreRegistrationError,
    SolverError,
    UndefinedStatisticError,
)
from allocator.ladder import (
    BENCH_THRESHOLD,
    HALVE_THRESHOLD,
    LADDER_PRECISION,
    RUNG_MULTIPLIERS,
    LadderOutcome,
    LadderRung,
    apply_ladder,
    ladder_multiplier,
    ladder_rung,
    quantise_drawdown,
)
from allocator.performance import (
    DEFAULT_PERIODS_PER_YEAR,
    LiveReturnObservation,
    LiveScenarioSet,
    LiveTrackRecord,
    drawdowns_from_live,
    live_track_record,
    require_live_track_records,
    scenarios_from_live,
)
from allocator.pod import (
    FactorExposureBands,
    PodOptimization,
    pod_optimizer_weights,
)
from allocator.policy import (
    METHOD_MEAN_CVAR,
    METHOD_MEAN_VARIANCE,
    METHOD_RISK_PARITY,
    METHODS,
    AllocationPolicy,
)
from allocator.regime import (
    DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS,
    DEFAULT_PERSISTENCE_DAYS,
    HysteresisPolicy,
    RegimeDecision,
    RegimeObservation,
    RegimeTiltTable,
    resolve_regime,
    tilt_multipliers,
)
from allocator.risk_parity import (
    inverse_volatility_weights,
    relative_risk_contributions,
    risk_contributions,
    risk_parity_weights,
    validate_covariance,
)
from allocator.rotation import (
    FAMILY_CARRY,
    FAMILY_MOMENTUM,
    FAMILY_REVERSAL,
    REGIME_CHOP_LOW_TREND,
    REGIME_RISK_ON_LOW_VOL,
    REGIME_STRESS_DELEVERAGING,
    RotationPath,
    RotationRow,
    RotationStep,
    RotationTable,
    rules_rotation_table,
    simulate_rotation,
)
from allocator.scaling import (
    PerformanceScale,
    ScalingPolicy,
    as_multiplier_map,
    performance_multiplier,
    performance_multipliers,
)
from allocator.turnover import (
    TurnoverPenalty,
    turnover_penalty_from_cost_model,
)

__all__ = [
    # entry point
    "allocate",
    "AllocationResult",
    "StageWeights",
    "AllocationPolicy",
    "METHODS",
    "METHOD_RISK_PARITY",
    "METHOD_MEAN_CVAR",
    "METHOD_MEAN_VARIANCE",
    # live evidence (the only accepted performance input)
    "LiveReturnObservation",
    "LiveTrackRecord",
    "LiveScenarioSet",
    "live_track_record",
    "scenarios_from_live",
    "require_live_track_records",
    "drawdowns_from_live",
    "DEFAULT_PERIODS_PER_YEAR",
    # covariance
    "sample_covariance",
    "ledoit_wolf_covariance",
    "pod_covariance",
    "annualise_covariance",
    "correlation_from_covariance",
    # risk parity
    "risk_parity_weights",
    "risk_contributions",
    "relative_risk_contributions",
    "inverse_volatility_weights",
    "validate_covariance",
    # live-performance scaling
    "ScalingPolicy",
    "PerformanceScale",
    "performance_multiplier",
    "performance_multipliers",
    "as_multiplier_map",
    # drawdown ladder
    "LadderRung",
    "LadderOutcome",
    "RUNG_MULTIPLIERS",
    "HALVE_THRESHOLD",
    "BENCH_THRESHOLD",
    "LADDER_PRECISION",
    "ladder_rung",
    "ladder_multiplier",
    "quantise_drawdown",
    "apply_ladder",
    # regime tilts + hysteresis
    "RegimeObservation",
    "RegimeTiltTable",
    "RegimeDecision",
    "HysteresisPolicy",
    "resolve_regime",
    "tilt_multipliers",
    "DEFAULT_PERSISTENCE_DAYS",
    "DEFAULT_MIN_DAYS_BETWEEN_ROTATIONS",
    # RULES §5 rotation (gross + family tilts) with hysteresis
    "RotationRow",
    "RotationTable",
    "RotationStep",
    "RotationPath",
    "rules_rotation_table",
    "simulate_rotation",
    "REGIME_RISK_ON_LOW_VOL",
    "REGIME_STRESS_DELEVERAGING",
    "REGIME_CHOP_LOW_TREND",
    "FAMILY_CARRY",
    "FAMILY_REVERSAL",
    "FAMILY_MOMENTUM",
    # pod optimizer + cost-model turnover penalty (SPEC §11, Track BB)
    "pod_optimizer_weights",
    "PodOptimization",
    "FactorExposureBands",
    "TurnoverPenalty",
    "turnover_penalty_from_cost_model",
    # counterfactuals
    "compare_dynamic_vs_static",
    "walk_forward_weights",
    "DynamicVsStatic",
    "CounterfactualLine",
    # errors
    "AllocatorError",
    "NotLiveEvidenceError",
    "InsufficientLiveTrackError",
    "UndefinedStatisticError",
    "PolicyError",
    "PreRegistrationError",
    "SolverError",
    "ConvergenceError",
]


def __getattr__(name: str) -> object:
    """Expose the cvxpy-backed programs without importing cvxpy at package load.

    ``allocator.mean_cvar_weights`` and friends resolve on first access. Keeping
    them out of the eager import list is what lets ``import allocator`` succeed
    on ``requirements-dev.txt`` alone, so the risk-parity baseline, the ladder
    and the regime gate keep running in CI while the cvxpy tests skip
    (D-031, D-088).
    """
    cvxpy_backed = {
        "mean_cvar_weights",
        "mean_variance_weights",
        "compare_mv_cvar",
        "MVvsCVaRCounterfactual",
        "ProgramResult",
        "empirical_cvar",
        "portfolio_cvar",
        "portfolio_volatility",
        "DEFAULT_CVAR_ALPHA",
    }
    if name in cvxpy_backed:
        from allocator import cvar as _cvar

        return getattr(_cvar, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ += [
    "mean_cvar_weights",
    "mean_variance_weights",
    "compare_mv_cvar",
    "MVvsCVaRCounterfactual",
    "ProgramResult",
    "empirical_cvar",
    "portfolio_cvar",
    "portfolio_volatility",
    "DEFAULT_CVAR_ALPHA",
]
