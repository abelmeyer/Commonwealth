"""The pod optimizer (SPEC §11): maximize αᵀw − λ·wᵀΣw − c(|w − w_prev|).

SPEC §11, verbatim: "**Pod optimizer (cvxpy):** maximize αᵀw − λ·wᵀΣw −
c(|w−w_prev|), s.t. factor-exposure bands, per-name limits, gross/net caps.
c(·) = Arena cost model. Turnover penalty is where TC is won."

**Where this sits.** One level BELOW :func:`allocator.allocate`. The allocator
decides how much of the book each victor pod gets, from live evidence only;
this optimizer decides how a single pod arranges its own weights across the
NAMES it trades. The two never share inputs: nothing this module produces or
consumes can reach the pod-level capital stages, and nothing here accepts a
performance statistic — ``tests/allocator/test_live_only_api.py`` scans this
module's signatures with the same banned-parameter pattern as the rest of the
package.

**What α is, and is not.** ``alphas`` is the pod strategy's own forward view
per name — the α in SPEC §11's objective, which cannot be written without it.
It is a model input (like a covariance), not a performance record: it says
"what I expect next", never "how I did". The live-evidence gate exists to stop
realized performance from sizing capital across pods, and α at the name level
inside one pod is neither realized nor cross-pod. Σ at the name level is
likewise a model input — the Barra-lite factor covariance (SPEC §11, Track BA)
— accepted as a plain matrix exactly as :func:`allocator.risk_parity_weights`
already accepts one.

**The turnover penalty is not optional and not parameterizable in bps.** The
``turnover`` argument must be a :class:`~allocator.turnover.TurnoverPenalty`
built by sampling ``costs.aggregate`` — identity-checked, factory-only. This
is the charter's "priced by costs.aggregate, not a made-up bps" as a type
constraint rather than a review comment. The penalty enters the program as the
maximum over chord lines (exact at the sampled knots, an over-estimate between
them — the conservative side), and the result reports both the charged penalty
and the cost model's own value at the solution so the gap is visible.

**Long-short.** Pod books short names naturally, so weights are signed and the
constraints are the SPEC's: per-name limits ``|w_i| ≤ max_name_weight``, gross
``Σ|w_i| ≤ gross_cap``, net ``net_min ≤ Σw_i ≤ net_max``, and factor-exposure
bands ``lower_f ≤ Σ_i B_if·w_i ≤ upper_f``.

cvxpy is imported lazily via :mod:`allocator.cvar`'s helper, so ``import
allocator`` (and this module) succeeds without it; only solving needs it
(D-031/D-088 — the cvxpy tests skip in CI and are run by hand).
"""
from __future__ import annotations

import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

import numpy as np

from allocator.cvar import _require_cvxpy, _solve
from allocator.errors import PolicyError
from allocator.risk_parity import validate_covariance
from allocator.turnover import TurnoverPenalty


class FactorExposureBands:
    """Pre-declared factor-exposure bands for one pod (SPEC §11).

    ``loadings`` maps each asset to its per-factor loadings; ``lower`` and
    ``upper`` bound the portfolio's exposure ``Σ_i B_if·w_i`` per factor.
    Immutable and validated on construction so the program never solves
    against half-checked bands.
    """

    __slots__ = ("factors", "_loadings", "_lower", "_upper")

    def __init__(
        self,
        loadings: "Mapping[str, Mapping[str, float]]",
        lower: "Mapping[str, float]",
        upper: "Mapping[str, float]",
    ) -> None:
        assets = dict(loadings)
        if not assets:
            raise PolicyError("factor bands need loadings for at least one asset")
        factor_names = set()
        for asset, per_factor in assets.items():
            for factor, value in dict(per_factor).items():
                if not math.isfinite(float(value)):
                    raise PolicyError(
                        f"loading for {asset!r}/{factor!r} must be finite, got {value!r}"
                    )
                factor_names.add(str(factor))
        lo = {str(f): float(v) for f, v in dict(lower).items()}
        hi = {str(f): float(v) for f, v in dict(upper).items()}
        if set(lo) != set(hi):
            raise PolicyError(
                f"lower and upper bands must cover the same factors; "
                f"lower has {sorted(lo)}, upper has {sorted(hi)}"
            )
        unknown = sorted(set(lo) - factor_names)
        if unknown:
            raise PolicyError(
                f"bands declared for factors with no loadings anywhere: {unknown}"
            )
        for factor in lo:
            if not math.isfinite(lo[factor]) or not math.isfinite(hi[factor]):
                raise PolicyError(f"bands for {factor!r} must be finite")
            if lo[factor] > hi[factor]:
                raise PolicyError(
                    f"band for {factor!r} is empty: lower {lo[factor]} > upper {hi[factor]}"
                )
        normalised = {
            asset: {str(f): float(v) for f, v in dict(per_factor).items()}
            for asset, per_factor in assets.items()
        }
        object.__setattr__(self, "factors", tuple(sorted(lo)))
        object.__setattr__(self, "_loadings", normalised)
        object.__setattr__(self, "_lower", lo)
        object.__setattr__(self, "_upper", hi)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("FactorExposureBands is immutable")

    def matrix(self, assets: "Sequence[str]") -> np.ndarray:
        """Loadings as an ``(n_assets, n_factors)`` array in the given asset order.

        Every optimized asset must have declared loadings — a name silently
        assumed to load 0.0 on every factor would be exempt from the bands.
        """
        missing = sorted(set(assets) - set(self._loadings))
        if missing:
            raise PolicyError(
                f"assets {missing} have no factor loadings; every optimized name must "
                "be covered by the bands or the bands are not bands"
            )
        return np.array(
            [
                [float(self._loadings[asset].get(factor, 0.0)) for factor in self.factors]
                for asset in assets
            ],
            dtype=float,
        )

    def bounds(self) -> "Tuple[np.ndarray, np.ndarray]":
        lower = np.array([self._lower[f] for f in self.factors], dtype=float)
        upper = np.array([self._upper[f] for f in self.factors], dtype=float)
        return lower, upper

    def __repr__(self) -> str:
        return f"FactorExposureBands(factors={self.factors!r}, assets={sorted(self._loadings)!r})"


class PodOptimization:
    """The solved pod program: weights plus the full accounting of the objective."""

    __slots__ = (
        "assets",
        "weights",
        "previous_weights",
        "alpha_term",
        "risk_term",
        "penalty_charged",
        "modeled_cost",
        "turnover_fractions",
        "gross",
        "net",
        "solver",
        "status",
    )

    def __init__(
        self,
        assets: "Tuple[str, ...]",
        weights: "Mapping[str, float]",
        previous_weights: "Mapping[str, float]",
        alpha_term: float,
        risk_term: float,
        penalty_charged: float,
        modeled_cost: float,
        turnover_fractions: "Mapping[str, float]",
        gross: float,
        net: float,
        solver: str,
        status: str,
    ) -> None:
        self.assets = assets
        self.weights = dict(weights)
        self.previous_weights = dict(previous_weights)
        self.alpha_term = alpha_term
        self.risk_term = risk_term
        self.penalty_charged = penalty_charged
        self.modeled_cost = modeled_cost
        self.turnover_fractions = dict(turnover_fractions)
        self.gross = gross
        self.net = net
        self.solver = solver
        self.status = status

    @property
    def total_turnover(self) -> float:
        """One-way turnover, Σ|w − w_prev|, as a fraction of NAV."""
        return float(sum(self.turnover_fractions.values()))

    @property
    def objective(self) -> float:
        """αᵀw − λ·wᵀΣw − c(|w−w_prev|), as the program charged it."""
        return self.alpha_term - self.risk_term - self.penalty_charged

    def weight_vector(self) -> np.ndarray:
        return np.array([self.weights[a] for a in self.assets], dtype=float)

    def explain(self) -> str:
        """Line-by-line account for the audit trail."""
        lines = [
            f"pod optimization — status={self.status}, solver={self.solver}",
            f"  alpha term {self.alpha_term:.6g}, risk term {self.risk_term:.6g}, "
            f"turnover penalty {self.penalty_charged:.6g} "
            f"(cost model at solution: {self.modeled_cost:.6g})",
            f"  gross {self.gross:.4f}, net {self.net:.4f}, "
            f"one-way turnover {self.total_turnover:.4f} of NAV",
        ]
        for asset in self.assets:
            lines.append(
                f"  {asset}: {self.previous_weights[asset]:+.4f} -> "
                f"{self.weights[asset]:+.4f} (traded {self.turnover_fractions[asset]:.4f})"
            )
        return "\n".join(lines)

    def __repr__(self) -> str:
        return (
            f"PodOptimization(status={self.status!r}, gross={self.gross:.4f}, "
            f"net={self.net:.4f}, turnover={self.total_turnover:.4f}, "
            f"objective={self.objective:.6g})"
        )


def _validated_weight_map(
    name: str, mapping: "Mapping[str, float]", assets: "Tuple[str, ...]"
) -> "Dict[str, float]":
    values = dict(mapping)
    if set(values) != set(assets):
        missing = sorted(set(assets) - set(values))
        extra = sorted(set(values) - set(assets))
        raise PolicyError(
            f"{name} must cover exactly the optimized assets; missing {missing}, extra {extra}"
        )
    out = {}
    for asset in assets:
        value = float(values[asset])
        if not math.isfinite(value):
            raise PolicyError(f"{name}[{asset!r}] must be finite, got {values[asset]!r}")
        out[asset] = value
    return out


def pod_optimizer_weights(
    alphas: "Mapping[str, float]",
    sigma: "Sequence[Sequence[float]]",
    w_prev: "Mapping[str, float]",
    turnover: TurnoverPenalty,
    risk_aversion: float = 1.0,
    max_name_weight: float = 1.0,
    gross_cap: float = 1.0,
    net_range: "Tuple[float, float]" = (-1.0, 1.0),
    exposure_bands: "Optional[FactorExposureBands]" = None,
) -> PodOptimization:
    """Solve the SPEC §11 pod program for one pod's names.

    Args:
        alphas: the pod strategy's forward per-name view (the α in the SPEC
            objective), keyed by asset. Asset order is the sorted key order.
        sigma: name-level covariance in that same sorted order — the
            Barra-lite factor covariance (Track BA) or any valid covariance;
            validated exactly as :func:`allocator.risk_parity_weights`
            validates its input.
        w_prev: the pod's current weights (signed fractions of NAV). The
            turnover penalty prices ``|w − w_prev|``; there is no "ignore
            costs" mode — a zero book is ``w_prev`` of all zeros, and its
            entry cost is charged honestly.
        turnover: a :class:`~allocator.turnover.TurnoverPenalty` sampled from
            ``costs.aggregate``. Identity-checked; nothing else is accepted.
        risk_aversion: λ ≥ 0 on the variance term.
        max_name_weight: per-name limit, ``|w_i| ≤ max_name_weight``.
        gross_cap: ``Σ|w_i| ≤ gross_cap``.
        net_range: ``(net_min, net_max)`` bounds on ``Σw_i``.
        exposure_bands: optional :class:`FactorExposureBands`; when given,
            every optimized asset must carry loadings.

    Raises:
        PolicyError: on inconsistent inputs, including a turnover penalty
            whose sampled span cannot cover the largest trade the constraints
            permit (extrapolating past the last chord would UNDER-estimate a
            convex cost, so the program refuses to run there).
        SolverError: if the program does not solve to clean optimality.
    """
    if type(turnover) is not TurnoverPenalty:
        raise PolicyError(
            "turnover must be a TurnoverPenalty built by "
            "turnover_penalty_from_cost_model(...) — the penalty is priced by the Arena "
            f"cost model, never supplied as a number (SPEC §11); got {type(turnover).__name__}"
        )

    assets = tuple(sorted(str(a) for a in dict(alphas)))
    if not assets:
        raise PolicyError("at least one asset is required")
    alpha_map = _validated_weight_map("alphas", alphas, assets)
    previous = _validated_weight_map("w_prev", w_prev, assets)

    covariance = validate_covariance(sigma)
    if covariance.shape[0] != len(assets):
        raise PolicyError(
            f"sigma is {covariance.shape[0]}x{covariance.shape[0]} but there are "
            f"{len(assets)} assets; the covariance must be in sorted-asset order {assets}"
        )

    aversion = float(risk_aversion)
    if not math.isfinite(aversion) or aversion < 0.0:
        raise PolicyError(f"risk_aversion must be non-negative and finite, got {risk_aversion!r}")
    name_cap = float(max_name_weight)
    if not math.isfinite(name_cap) or name_cap <= 0.0:
        raise PolicyError(f"max_name_weight must be positive, got {max_name_weight!r}")
    gross = float(gross_cap)
    if not math.isfinite(gross) or gross <= 0.0:
        raise PolicyError(f"gross_cap must be positive, got {gross_cap!r}")
    try:
        net_min, net_max = (float(net_range[0]), float(net_range[1]))
    except (TypeError, IndexError, ValueError) as exc:
        raise PolicyError(f"net_range must be a (net_min, net_max) pair, got {net_range!r}") from exc
    if not (math.isfinite(net_min) and math.isfinite(net_max)) or net_min > net_max:
        raise PolicyError(f"net_range must be a finite (min <= max) pair, got {net_range!r}")

    missing_costs = sorted(set(assets) - set(turnover.assets))
    if missing_costs:
        raise PolicyError(
            f"the turnover penalty has no cost curve for {missing_costs}; "
            "rebuild it covering every optimized asset"
        )
    for asset in assets:
        largest_trade = min(name_cap, gross) + abs(previous[asset])
        if largest_trade > turnover.max_trade_fraction + 1e-12:
            raise PolicyError(
                f"the constraints permit trading up to {largest_trade:.4f} of NAV in "
                f"{asset!r} but the turnover penalty was sampled only to "
                f"{turnover.max_trade_fraction}; beyond the last chord the penalty "
                "UNDER-estimates the cost model, so this refuses to run. Rebuild the "
                "penalty with a larger max_trade_fraction."
            )

    if exposure_bands is not None and type(exposure_bands) is not FactorExposureBands:
        raise PolicyError(
            f"exposure_bands must be a FactorExposureBands, got {type(exposure_bands).__name__}"
        )

    cvxpy = _require_cvxpy()
    n = len(assets)
    alpha_vec = np.array([alpha_map[a] for a in assets], dtype=float)
    prev_vec = np.array([previous[a] for a in assets], dtype=float)
    # Same numerical-symmetry treatment as the mean-variance program.
    psd_sigma = 0.5 * (covariance + covariance.T)

    w = cvxpy.Variable(n)
    traded = cvxpy.abs(w - prev_vec)
    penalties = []
    constraints = [
        cvxpy.norm1(w) <= gross,
        cvxpy.sum(w) >= net_min,
        cvxpy.sum(w) <= net_max,
        cvxpy.abs(w) <= name_cap,
    ]
    for idx, asset in enumerate(assets):
        y = cvxpy.Variable()
        for slope, intercept in turnover.pieces(asset):
            constraints.append(y >= slope * traded[idx] + intercept)
        penalties.append(y)

    if exposure_bands is not None:
        loadings = exposure_bands.matrix(assets)
        lower, upper = exposure_bands.bounds()
        constraints.append(loadings.T @ w >= lower)
        constraints.append(loadings.T @ w <= upper)

    risk = aversion * cvxpy.quad_form(w, cvxpy.psd_wrap(psd_sigma))
    objective = cvxpy.Maximize(alpha_vec @ w - risk - cvxpy.sum(cvxpy.hstack(penalties)))
    problem = cvxpy.Problem(objective, constraints)
    status = _solve(cvxpy, problem, "pod optimizer")

    raw = np.asarray(w.value, dtype=float).ravel()
    # Solver dust: values economically indistinguishable from zero.
    solved = np.where(np.abs(raw) < 1e-10, 0.0, raw)
    weights = {asset: float(solved[i]) for i, asset in enumerate(assets)}
    trades = {asset: float(abs(solved[i] - prev_vec[i])) for i, asset in enumerate(assets)}
    charged = float(
        sum(turnover.evaluate(asset, trades[asset]) for asset in assets)
    )
    modeled = float(
        sum(turnover.cost_model_value(asset, trades[asset]) for asset in assets)
    )
    risk_value = float(aversion * (solved @ psd_sigma @ solved))
    return PodOptimization(
        assets=assets,
        weights=weights,
        previous_weights=previous,
        alpha_term=float(alpha_vec @ solved),
        risk_term=risk_value,
        penalty_charged=charged,
        modeled_cost=modeled,
        turnover_fractions=trades,
        gross=float(np.abs(solved).sum()),
        net=float(solved.sum()),
        solver=str(problem.solver_stats.solver_name) if problem.solver_stats else "unknown",
        status=status,
    )
