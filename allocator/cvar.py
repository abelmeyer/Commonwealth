"""Mean-CVaR and mean-variance allocation programs (SPEC §11, D-029; deliverable 2).

SPEC §11: "a scenario-based **Mean-CVaR** allocator (cvxpy, CPU) offered
alongside the mean-variance optimizer — CVaR is scenario-based and
distribution-free, better suited to crypto fat tails. A permanent
**mean-variance vs. mean-CVaR** counterfactual is displayed in Mission Control."

**Why CVaR rather than variance.** Variance is a symmetric penalty estimated
through a covariance matrix, which is a complete description of risk only if
returns are Gaussian. Pod returns are not: they are the aggregate of leveraged
crypto strategies, and the losses that matter arrive in the tail that a
covariance matrix averages away. CVaR at level α — the mean loss *conditional
on being in the worst (1−α) of scenarios* — reads that tail directly off the
empirical scenarios, with no distributional assumption at all.

**Formulation** (Rockafellar & Uryasev 2000). For scenarios r_s and weights w,
losses are ℓ_s = −r_sᵀw, and

    CVaR_α(w) = min over ζ of  ζ + 1/(S(1−α)) · Σ_s max(ℓ_s − ζ, 0)

which is convex and, jointly in (w, ζ), linear once the positive part is
epigraph-lifted with u_s ≥ ℓ_s − ζ, u_s ≥ 0. The optimal ζ is the Value-at-Risk
at the same level, returned on the result for reporting.

``tests/allocator/test_cvar.py`` checks this epigraph formulation against an
independently written reference built on ``cvxpy.sum_largest``, which expresses
the same quantity through a different atom entirely — so agreement between them
is evidence about the formulation, not just about the solver.

**cvxpy is imported lazily**, inside the functions that need it, exactly as
``mission_control/data.py`` does with supabase (D-031). ``import allocator``
must succeed on ``requirements-dev.txt`` alone, so that the risk-parity
baseline, the ladder and the regime gate keep running in CI while these tests
skip (D-088). cvxpy lives in ``requirements-allocator.txt``.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

import numpy as np

from allocator.covariance import pod_covariance
from allocator.errors import PolicyError, SolverError
from allocator.performance import LiveScenarioSet

DEFAULT_CVAR_ALPHA = 0.95
#: Preference order for the convex solver. CLARABEL is cvxpy's modern default
#: interior-point solver; SCS is the first-order fallback that ships with it.
_SOLVER_PREFERENCE = ("CLARABEL", "ECOS", "SCS")


def _require_cvxpy() -> Any:
    """Import cvxpy on demand, with an actionable message when it is absent."""
    try:
        import cvxpy  # noqa: WPS433 - deliberate lazy import, see module docstring
    except ImportError as exc:  # pragma: no cover - exercised only without cvxpy
        raise SolverError(
            "the mean-CVaR and mean-variance programs need cvxpy, which is not installed. "
            "Install it with: pip install -r requirements-allocator.txt . The risk-parity "
            "baseline, the drawdown ladder and the regime gate do not need it and keep working."
        ) from exc
    return cvxpy


def _pick_solver(cvxpy: Any) -> "Optional[str]":
    installed = set(cvxpy.installed_solvers())
    for name in _SOLVER_PREFERENCE:
        if name in installed:
            return name
    return None


def _validated_scenarios(scenarios: LiveScenarioSet) -> np.ndarray:
    if type(scenarios) is not LiveScenarioSet:
        raise PolicyError(
            "the optimizers read a LiveScenarioSet built by allocator.scenarios_from_live(...); "
            f"got {type(scenarios).__name__}. There is no entry point that accepts a raw "
            "simulated return panel (SPEC §11)."
        )
    return np.asarray(scenarios.matrix(), dtype=float)


def _validated_alpha(alpha: float) -> float:
    value = float(alpha)
    if not math.isfinite(value) or not 0.0 < value < 1.0:
        raise PolicyError(f"cvar alpha must lie strictly in (0, 1), got {alpha!r}")
    return value


def _validated_risk_aversion(risk_aversion: "Optional[float]") -> "Optional[float]":
    """``None`` means *minimise risk outright*, which is not the same as a very
    large aversion.

    Driving ``risk_aversion`` toward infinity to approximate a minimum-risk
    portfolio scales the objective by that same factor and wrecks the solver's
    conditioning: at 1e6 CLARABEL returns ``optimal_inaccurate``, which this
    module refuses to size capital on. Dropping the mean term entirely gives the
    same portfolio from a well-scaled program, so the minimum-risk arm of the
    counterfactual is exact rather than approached.
    """
    if risk_aversion is None:
        return None
    value = float(risk_aversion)
    if not math.isfinite(value) or value < 0.0:
        raise PolicyError(
            f"risk_aversion must be non-negative and finite, or None for a pure "
            f"minimum-risk objective; got {risk_aversion!r}"
        )
    return value


def _validated_max_weight(max_weight: "Optional[float]", n_pods: int) -> "Optional[float]":
    if max_weight is None:
        return None
    value = float(max_weight)
    if not math.isfinite(value) or value <= 0.0:
        raise PolicyError(f"max_weight must be positive, got {max_weight!r}")
    if value > 1.0:
        raise PolicyError(f"max_weight must not exceed 1.0, got {max_weight!r}")
    if value * n_pods < 1.0 - 1e-12:
        raise PolicyError(
            f"max_weight {value} across {n_pods} pods cannot reach a fully invested "
            f"portfolio (max total {value * n_pods:.4f} < 1.0)"
        )
    return value


def empirical_cvar(losses: np.ndarray, alpha: float) -> float:
    """CVaR of a realised loss sample, computed directly from order statistics.

    The closed-form companion to the convex program: with S scenarios and
    k = ceil(S(1−α)) tail scenarios, this is the mean of the k largest losses
    when S(1−α) is an integer. Used for evaluating a *fixed* portfolio (the
    counterfactual table) and as the oracle the program is tested against.
    """
    sample = np.asarray(losses, dtype=float).ravel()
    if sample.size == 0:
        raise PolicyError("cannot compute CVaR of an empty loss sample")
    level = _validated_alpha(alpha)
    tail = sample.size * (1.0 - level)
    k = int(math.ceil(tail - 1e-12))
    k = max(1, min(sample.size, k))
    worst = np.sort(sample)[-k:]
    return float(np.mean(worst))


def portfolio_cvar(scenarios: LiveScenarioSet, weights: np.ndarray, alpha: float = DEFAULT_CVAR_ALPHA) -> float:
    """CVaR of a fixed weight vector under the live scenarios."""
    panel = _validated_scenarios(scenarios)
    w = np.asarray(weights, dtype=float)
    if w.shape != (panel.shape[1],):
        raise PolicyError(f"weights must have shape ({panel.shape[1]},), got {w.shape}")
    return empirical_cvar(-(panel @ w), alpha)


def portfolio_volatility(scenarios: LiveScenarioSet, weights: np.ndarray, shrink: bool = True) -> float:
    """Per-period volatility of a fixed weight vector under the live scenarios."""
    sigma = pod_covariance(scenarios, shrink=shrink)
    w = np.asarray(weights, dtype=float)
    if w.shape != (sigma.shape[0],):
        raise PolicyError(f"weights must have shape ({sigma.shape[0]},), got {w.shape}")
    return float(math.sqrt(max(0.0, float(w @ sigma @ w))))


class ProgramResult:
    """The outcome of one convex allocation program."""

    __slots__ = ("weights", "pod_ids", "objective", "expected_return", "cvar", "value_at_risk",
                 "volatility", "solver", "status", "program")

    def __init__(
        self,
        weights: np.ndarray,
        pod_ids: "Tuple[str, ...]",
        objective: float,
        expected_return: float,
        cvar: float,
        value_at_risk: "Optional[float]",
        volatility: float,
        solver: str,
        status: str,
        program: str,
    ) -> None:
        self.weights = weights
        self.pod_ids = pod_ids
        self.objective = objective
        self.expected_return = expected_return
        self.cvar = cvar
        self.value_at_risk = value_at_risk
        self.volatility = volatility
        self.solver = solver
        self.status = status
        self.program = program

    def as_map(self) -> "Dict[str, float]":
        return {pod: float(w) for pod, w in zip(self.pod_ids, self.weights)}

    def __repr__(self) -> str:
        return (
            f"ProgramResult(program={self.program!r}, status={self.status!r}, "
            f"expected_return={self.expected_return:.6g}, cvar={self.cvar:.6g}, "
            f"volatility={self.volatility:.6g})"
        )


def _solve(cvxpy: Any, problem: Any, program: str) -> str:
    solver = _pick_solver(cvxpy)
    try:
        if solver is None:  # pragma: no cover - cvxpy always ships a conic solver
            problem.solve()
        else:
            problem.solve(solver=solver)
    except Exception as exc:  # noqa: BLE001 - cvxpy raises a wide family
        raise SolverError(f"{program} failed to solve: {exc}") from exc
    if problem.status not in ("optimal", "optimal_inaccurate"):
        raise SolverError(f"{program} did not reach optimality (status: {problem.status})")
    if problem.status == "optimal_inaccurate":
        raise SolverError(
            f"{program} solved only to 'optimal_inaccurate'. This allocator does not size "
            "capital on a solution the solver itself flags as unreliable."
        )
    return str(problem.status)


def _clean_weights(raw: np.ndarray) -> np.ndarray:
    """Clip solver dust and renormalise to an exact simplex point.

    Interior-point solvers return weights like -3e-17 and a sum of 0.9999999997.
    Those are not economically distinguishable from 0 and 1, but they trip
    downstream long-only assertions and make the ladder's arithmetic drift.
    """
    w = np.asarray(raw, dtype=float).ravel()
    w = np.where(np.abs(w) < 1e-10, 0.0, w)
    w = np.maximum(w, 0.0)
    total = float(w.sum())
    if not math.isfinite(total) or total <= 0.0:
        raise SolverError("solver returned a degenerate weight vector")
    return w / total


def mean_cvar_weights(
    scenarios: LiveScenarioSet,
    alpha: float = DEFAULT_CVAR_ALPHA,
    risk_aversion: "Optional[float]" = 1.0,
    target_return: "Optional[float]" = None,
    max_weight: "Optional[float]" = None,
) -> ProgramResult:
    """Long-only mean-CVaR weights over the live scenarios.

    Maximises ``μᵀw − risk_aversion · CVaR_α(w)`` subject to ``Σw = 1``,
    ``w ≥ 0`` and, optionally, ``μᵀw ≥ target_return`` and ``w ≤ max_weight``.

    ``risk_aversion=None`` minimises CVaR outright, dropping the mean term. Use
    that for the minimum-risk arm rather than passing a huge aversion: the two
    give the same portfolio, but a large multiplier scales the objective with it
    and the solver starts returning ``optimal_inaccurate`` (which this module
    refuses to size capital on).

    ``μ`` is the sample mean of the *live* scenarios and is never an input.
    """
    cvxpy = _require_cvxpy()
    panel = _validated_scenarios(scenarios)
    level = _validated_alpha(alpha)
    s, p = panel.shape
    cap = _validated_max_weight(max_weight, p)
    aversion = _validated_risk_aversion(risk_aversion)

    mu = panel.mean(axis=0)

    w = cvxpy.Variable(p, nonneg=True)
    zeta = cvxpy.Variable()
    u = cvxpy.Variable(s, nonneg=True)

    losses = -(panel @ w)
    cvar = zeta + cvxpy.sum(u) / (s * (1.0 - level))

    constraints = [cvxpy.sum(w) == 1, u >= losses - zeta]
    if cap is not None:
        constraints.append(w <= cap)
    if target_return is not None:
        constraints.append(mu @ w >= float(target_return))

    if aversion is None:
        objective = cvxpy.Minimize(cvar)
    else:
        objective = cvxpy.Maximize(mu @ w - aversion * cvar)
    problem = cvxpy.Problem(objective, constraints)
    status = _solve(cvxpy, problem, "mean-CVaR")

    weights = _clean_weights(w.value)
    return ProgramResult(
        weights=weights,
        pod_ids=scenarios.pod_ids,
        objective=float(problem.value),
        expected_return=float(mu @ weights),
        cvar=empirical_cvar(-(panel @ weights), level),
        value_at_risk=float(zeta.value),
        volatility=portfolio_volatility(scenarios, weights),
        solver=str(problem.solver_stats.solver_name) if problem.solver_stats else "unknown",
        status=status,
        program="mean-CVaR",
    )


def mean_variance_weights(
    scenarios: LiveScenarioSet,
    risk_aversion: "Optional[float]" = 1.0,
    target_return: "Optional[float]" = None,
    max_weight: "Optional[float]" = None,
    alpha: float = DEFAULT_CVAR_ALPHA,
    shrink: bool = True,
) -> ProgramResult:
    """Long-only mean-variance weights over the same live scenarios.

    Maximises ``μᵀw − risk_aversion · wᵀΣw`` (or minimises ``wᵀΣw`` outright
    when ``risk_aversion`` is None) with Σ the Ledoit-Wolf-shrunk
    covariance (SPEC §11). ``alpha`` does not enter the objective — it is used
    only to report the resulting portfolio's CVaR, so the counterfactual can
    score both portfolios on both measures.
    """
    cvxpy = _require_cvxpy()
    panel = _validated_scenarios(scenarios)
    level = _validated_alpha(alpha)
    p = panel.shape[1]
    cap = _validated_max_weight(max_weight, p)
    aversion = _validated_risk_aversion(risk_aversion)

    mu = panel.mean(axis=0)
    sigma = pod_covariance(scenarios, shrink=shrink)
    # Numerical symmetry: cvxpy's quad_form requires a PSD matrix, and a matrix
    # that is PSD in exact arithmetic can fail the check by 1e-17 of asymmetry.
    sigma = 0.5 * (sigma + sigma.T)

    w = cvxpy.Variable(p, nonneg=True)
    constraints = [cvxpy.sum(w) == 1]
    if cap is not None:
        constraints.append(w <= cap)
    if target_return is not None:
        constraints.append(mu @ w >= float(target_return))

    variance = cvxpy.quad_form(w, cvxpy.psd_wrap(sigma))
    if aversion is None:
        objective = cvxpy.Minimize(variance)
    else:
        objective = cvxpy.Maximize(mu @ w - aversion * variance)
    problem = cvxpy.Problem(objective, constraints)
    status = _solve(cvxpy, problem, "mean-variance")

    weights = _clean_weights(w.value)
    return ProgramResult(
        weights=weights,
        pod_ids=scenarios.pod_ids,
        objective=float(problem.value),
        expected_return=float(mu @ weights),
        cvar=empirical_cvar(-(panel @ weights), level),
        value_at_risk=None,
        volatility=float(math.sqrt(max(0.0, float(weights @ sigma @ weights)))),
        solver=str(problem.solver_stats.solver_name) if problem.solver_stats else "unknown",
        status=status,
        program="mean-variance",
    )


class MVvsCVaRCounterfactual:
    """The permanent MV-vs-CVaR comparison (SPEC §11, D-029).

    Both portfolios scored on *both* risk measures. That 2×2 is the whole
    artifact: reporting only each portfolio's own objective would guarantee each
    one wins its own metric and say nothing.
    """

    __slots__ = ("mean_variance", "mean_cvar", "alpha", "target_return")

    def __init__(
        self,
        mean_variance: ProgramResult,
        mean_cvar: ProgramResult,
        alpha: float,
        target_return: "Optional[float]",
    ) -> None:
        self.mean_variance = mean_variance
        self.mean_cvar = mean_cvar
        self.alpha = alpha
        self.target_return = target_return

    @property
    def cvar_reduction(self) -> float:
        """How much tail risk the CVaR portfolio saves. Positive = CVaR wins."""
        return self.mean_variance.cvar - self.mean_cvar.cvar

    @property
    def volatility_cost(self) -> float:
        """What that tail saving costs in volatility. Positive = CVaR pays for it."""
        return self.mean_cvar.volatility - self.mean_variance.volatility

    @property
    def expected_return_difference(self) -> float:
        return self.mean_cvar.expected_return - self.mean_variance.expected_return

    def verdict(self) -> str:
        """A one-line reading of the table, including the honest null result.

        SPEC §11 on the sibling dynamic-vs-static line: "If dynamic adds
        nothing, that is the finding and it ships." Same discipline here.
        """
        scale = max(abs(self.mean_variance.cvar), abs(self.mean_cvar.cvar), 1e-12)
        if abs(self.cvar_reduction) / scale < 0.01:
            return (
                "no material difference: mean-CVaR and mean-variance produce effectively the "
                "same tail risk on this live sample (<1% apart). The variant adds nothing here."
            )
        if self.cvar_reduction > 0.0:
            return (
                f"mean-CVaR cuts tail risk by {self.cvar_reduction:.6g} "
                f"(CVaR {self.mean_variance.cvar:.6g} -> {self.mean_cvar.cvar:.6g}) "
                f"at a volatility cost of {self.volatility_cost:.6g}"
            )
        return (
            f"mean-variance holds up: its CVaR is lower by {-self.cvar_reduction:.6g} "
            "on this live sample"
        )

    def as_table(self) -> "Dict[str, Dict[str, float]]":
        """The 2×2 (plus expected return) Mission Control renders."""
        return {
            "mean_variance": {
                "expected_return": self.mean_variance.expected_return,
                "volatility": self.mean_variance.volatility,
                "cvar": self.mean_variance.cvar,
            },
            "mean_cvar": {
                "expected_return": self.mean_cvar.expected_return,
                "volatility": self.mean_cvar.volatility,
                "cvar": self.mean_cvar.cvar,
            },
        }

    def __repr__(self) -> str:
        return f"MVvsCVaRCounterfactual(alpha={self.alpha!r}, verdict={self.verdict()!r})"


def compare_mv_cvar(
    scenarios: LiveScenarioSet,
    alpha: float = DEFAULT_CVAR_ALPHA,
    risk_aversion: "Optional[float]" = None,
    target_return: "Optional[float]" = None,
    max_weight: "Optional[float]" = None,
) -> MVvsCVaRCounterfactual:
    """Solve both programs on the same live scenarios and score both on both measures.

    ``risk_aversion`` defaults to None here — each arm minimises its own risk
    measure outright. That is the well-conditioned way to ask the question the
    counterfactual exists to answer, and it removes the unit-comparability
    problem described below entirely.

    Pass ``target_return`` for the apples-to-apples comparison: at a matched
    expected return, the question "which portfolio carries less tail risk" has a
    clean answer. Without it the two programs are compared at matched
    ``risk_aversion``, which is *not* unit-comparable — variance is in squared
    return units and CVaR is in return units — so the same numeric aversion
    means different things to each program. The matched-return form is the one
    worth putting in front of an allocator committee.
    """
    mv = mean_variance_weights(
        scenarios,
        risk_aversion=risk_aversion,
        target_return=target_return,
        max_weight=max_weight,
        alpha=alpha,
    )
    cvar = mean_cvar_weights(
        scenarios,
        alpha=alpha,
        risk_aversion=risk_aversion,
        target_return=target_return,
        max_weight=max_weight,
    )
    return MVvsCVaRCounterfactual(
        mean_variance=mv, mean_cvar=cvar, alpha=_validated_alpha(alpha), target_return=target_return
    )
