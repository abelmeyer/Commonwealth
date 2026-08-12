"""The cost-model turnover penalty: c(|w − w_prev|) priced by ``costs.aggregate`` (SPEC §11).

SPEC §11 on the pod optimizer: "maximize αᵀw − λ·wᵀΣw − c(|w−w_prev|) ...
c(·) = Arena cost model. Turnover penalty is where TC is won." The Track BB
charter sharpens the second sentence into a rule: the turnover penalty is
priced by ``costs.aggregate``, **not a made-up bps**. This module is that rule
made structural: there is no parameter here, or in :mod:`allocator.pod`, that
accepts a bps number. Costs enter only as the Arena's own
``AssetCostParams`` table, evaluated through the Arena's own ``cost()``
aggregate — the same function, the same parameters, the same RULES §3
provenance discipline that every backtest already answers to. An optimizer
whose cost penalty could be typed in by hand would be an optimizer whose
turnover cost quietly drifts from the cost model every backtest is charged,
and the divergence would flatter exactly the strategies that trade too much.

**How the convex penalty is built.** ``cost(asset, size, urgency, tod)``
returns expected one-way execution cost in bps of notional for a *specific*
size. The optimizer needs the cost of a *variable* trade size, as a convex
function cvxpy can carry. For a trade of fraction ``x`` of the pod's NAV, the
cost in return units (fraction of NAV) is::

    c(x) = x * bps_expected(x * nav_usd) / 1e4

Under the current aggregate this is ``A·x + B·x^1.5`` (linear fees/spread plus
square-root impact) — convex and increasing. Rather than hard-coding that
functional form (which would silently break if the cost model ever changed
shape), this module SAMPLES the aggregate at a grid of trade sizes and builds
the piecewise-linear chord interpolant through the sampled points. For a
convex function the chords lie ON the curve at every knot and ABOVE it between
knots, and their slopes are non-decreasing, so the interpolant is itself
convex and equals the maximum over the chord lines — the form a convex
program consumes directly.

Two properties matter and both are enforced, not assumed:

* **Conservative direction.** The chord interpolant over-estimates the true
  cost between knots and is exact at them. Over-pricing turnover makes the
  optimizer trade *less* — it can leave alpha on the table but can never
  flatter a strategy that churns. That is the direction this project's cost
  doctrine requires (SPEC §6: an optimistic cost model is the failure nothing
  downstream can detect).
* **Convexity is verified at sampling time.** Chord slopes must be
  non-decreasing and non-negative. If a future cost model violates that, the
  factory raises rather than handing cvxpy a penalty that no longer bounds the
  model it claims to price.

**Import discipline.** ``costs`` is imported lazily, inside the factory, the
same way :mod:`allocator.cvar` imports cvxpy: ``import allocator`` stays
dependency-light, and the no-capital-access source scan whitelists ``costs``
explicitly (it is pure arithmetic over parameters — no I/O, no venue access —
and SPEC §11's "c(·) = Arena cost model" cannot be satisfied without it).
"""
from __future__ import annotations

import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

from allocator.errors import AllocatorError, PolicyError

#: Default number of sampled knots (excluding the origin). Geometric spacing
#: concentrates knots at small trade sizes, where the optimizer usually lands.
DEFAULT_KNOTS = 9

#: Default span of the sampled grid, as a fraction of NAV. 2.0 covers a full
#: flip from -100% to +100% of NAV in a single name — the largest one-step
#: trade any long-short book bounded by |w| <= 1 can order. The pod optimizer
#: verifies the span covers its own bounds and refuses to run past it, because
#: extrapolating beyond the last chord would UNDER-estimate a convex cost.
DEFAULT_MAX_TRADE_FRACTION = 2.0

#: Default urgency handed to the aggregate: 1.0 = pure taker, the most
#: expensive way to execute under the current cost model (crossing pays the
#: taker fee plus the half-spread; resting earns the half-spread back only to
#: surrender it to adverse selection under the model's deliberately
#: pessimistic default). A rebalance priced as if every order crosses is the
#: conservative reading of "what will this turnover cost".
DEFAULT_URGENCY = 1.0


def _require_cost_aggregate():
    """Import the Arena cost aggregate on demand, with an actionable message.

    Mirrors ``allocator.cvar._require_cvxpy``: the dependency is loaded inside
    the function that needs it so ``import allocator`` succeeds without it.
    """
    try:
        from costs.aggregate import (
            DEFAULT_ASSET_PARAMS,
            AssetCostParams,
            NegativeCostError,
            cost,
        )
    except ImportError as exc:  # pragma: no cover - exercised only without costs deps
        raise AllocatorError(
            "the turnover penalty is priced by the Arena cost model (costs.aggregate), "
            "which failed to import. Install the core requirements "
            "(pip install -r requirements-core.txt). There is deliberately no fallback: "
            "a turnover penalty not priced by the cost model is a made-up bps (SPEC §11)."
        ) from exc
    return cost, AssetCostParams, DEFAULT_ASSET_PARAMS, NegativeCostError


class TurnoverPenalty:
    """Per-asset convex piecewise-linear turnover costs, sampled from the Arena cost model.

    Build with :func:`turnover_penalty_from_cost_model` — there is no
    constructor path that accepts a hand-typed cost curve. Immutable once
    built. ``pieces(asset)`` exposes the chord lines for the convex program;
    :meth:`evaluate` computes the same penalty in plain arithmetic for tests
    and reporting.
    """

    __slots__ = ("_pieces", "_knots", "_params", "nav_usd", "urgency", "tod", "max_trade_fraction")

    def __init__(
        self,
        _token: object,
        pieces: "Dict[str, Tuple[Tuple[float, float], ...]]",
        knots: "Dict[str, Tuple[Tuple[float, float], ...]]",
        params: "Mapping[str, object]",
        nav_usd: float,
        urgency: float,
        tod: int,
        max_trade_fraction: float,
    ) -> None:
        if _token is not _FACTORY_TOKEN:
            raise AllocatorError(
                "TurnoverPenalty cannot be constructed directly — use "
                "turnover_penalty_from_cost_model(...), which samples costs.aggregate. "
                "A directly constructed penalty would be a made-up cost curve (SPEC §11)."
            )
        object.__setattr__(self, "_pieces", pieces)
        object.__setattr__(self, "_knots", knots)
        object.__setattr__(self, "_params", params)
        object.__setattr__(self, "nav_usd", nav_usd)
        object.__setattr__(self, "urgency", urgency)
        object.__setattr__(self, "tod", tod)
        object.__setattr__(self, "max_trade_fraction", max_trade_fraction)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("TurnoverPenalty is immutable")

    @property
    def assets(self) -> "Tuple[str, ...]":
        return tuple(sorted(self._pieces))

    def pieces(self, asset: str) -> "Tuple[Tuple[float, float], ...]":
        """The chord lines for ``asset`` as ``(slope, intercept)`` pairs.

        The penalty at trade fraction ``x`` is ``max_k(slope_k * x + intercept_k)``,
        which the convex program epigraph-lifts into linear constraints.
        """
        try:
            return self._pieces[asset]
        except KeyError as exc:
            raise PolicyError(
                f"no turnover cost curve for asset {asset!r}; the penalty was sampled "
                f"for {self.assets}"
            ) from exc

    def knots(self, asset: str) -> "Tuple[Tuple[float, float], ...]":
        """The sampled ``(trade_fraction, cost_fraction_of_nav)`` points for ``asset``.

        At every knot the piecewise-linear penalty equals the cost model
        exactly; ``tests/allocator/test_turnover.py`` pins that identity.
        """
        self.pieces(asset)  # reuse the KeyError message
        return self._knots[asset]

    def evaluate(self, asset: str, trade_fraction: float) -> float:
        """The penalty for trading ``trade_fraction`` of NAV in ``asset``, in return units.

        Plain arithmetic mirror of what the convex program charges: the max
        over the chord lines. Exact at knots; a chord over-estimate between
        them (the conservative direction).
        """
        x = float(trade_fraction)
        if not math.isfinite(x) or x < 0.0:
            raise PolicyError(f"trade_fraction must be a finite non-negative number, got {trade_fraction!r}")
        if x > self.max_trade_fraction + 1e-12:
            raise PolicyError(
                f"trade_fraction {x} exceeds the sampled span {self.max_trade_fraction}; "
                "extrapolating past the last chord would UNDER-estimate a convex cost. "
                "Rebuild the penalty with a larger max_trade_fraction."
            )
        return max(slope * x + intercept for slope, intercept in self.pieces(asset))

    def cost_model_value(self, asset: str, trade_fraction: float) -> float:
        """The Arena cost model's own value at ``trade_fraction``, in return units.

        Re-evaluates ``costs.aggregate.cost`` with the same parameter table,
        NAV, urgency and hour the penalty was sampled from. Reported next to
        :meth:`evaluate` so the chord over-estimate the program charged
        between knots is visible rather than silent.
        """
        self.pieces(asset)  # reuse the KeyError message
        x = float(trade_fraction)
        if not math.isfinite(x) or x < 0.0:
            raise PolicyError(f"trade_fraction must be a finite non-negative number, got {trade_fraction!r}")
        if x == 0.0:
            return 0.0
        cost_fn, _, _, _ = _require_cost_aggregate()
        estimate = cost_fn(asset, x * self.nav_usd, self.urgency, self.tod, params=self._params)
        return x * float(estimate.bps_expected) / 1e4

    def describe(self) -> str:
        """One line per asset for the audit trail."""
        lines = [
            f"turnover penalty from costs.aggregate: nav_usd={self.nav_usd:,.0f}, "
            f"urgency={self.urgency}, tod={self.tod} UTC, span={self.max_trade_fraction}"
        ]
        for asset in self.assets:
            first = self._knots[asset][1]
            last = self._knots[asset][-1]
            lines.append(
                f"  {asset}: cost({first[0]:.6g} of NAV)={first[1]:.3e}, "
                f"cost({last[0]:.6g} of NAV)={last[1]:.3e} (fractions of NAV)"
            )
        return "\n".join(lines)

    def __repr__(self) -> str:
        return (
            f"TurnoverPenalty(assets={self.assets!r}, nav_usd={self.nav_usd!r}, "
            f"urgency={self.urgency!r}, tod={self.tod!r}, "
            f"max_trade_fraction={self.max_trade_fraction!r})"
        )


_FACTORY_TOKEN = object()


def _sample_grid(max_trade_fraction: float, n_knots: int) -> "Tuple[float, ...]":
    """Geometric knots on (0, max], densest near zero, origin prepended by the caller."""
    ratio = 2.0
    points = [max_trade_fraction / (ratio ** i) for i in range(n_knots)]
    return tuple(sorted(points))


def turnover_penalty_from_cost_model(
    assets: "Sequence[str]",
    nav_usd: float,
    urgency: float = DEFAULT_URGENCY,
    tod: int = 12,
    params: "Optional[Mapping[str, object]]" = None,
    max_trade_fraction: float = DEFAULT_MAX_TRADE_FRACTION,
    n_knots: int = DEFAULT_KNOTS,
) -> TurnoverPenalty:
    """Sample ``costs.aggregate.cost`` into a convex turnover penalty.

    Args:
        assets: the names the pod trades; each must be priceable by the cost
            model (a key of ``params``).
        nav_usd: the pod's book size in USD. Impact is nonlinear in absolute
            trade size, so the same 10% rebalance costs a $10M pod more bps
            than a $100k pod — the penalty is honest about that only if it
            knows the NAV.
        urgency: probability mass on crossing the spread, in [0, 1]. Defaults
            to 1.0 (pure taker), the most expensive execution style under the
            current model — the conservative default.
        tod: hour of day UTC for the spread multiplier (flat 1.0 in the
            current parameter table; the argument exists so a measured
            intraday shape applies here the day it exists).
        params: per-asset ``AssetCostParams`` table. Defaults to the Arena's
            ``DEFAULT_ASSET_PARAMS`` (Track V-measured, Amendment 4-applied).
            Every value must be an actual ``AssetCostParams`` — identity
            check, same doctrine as the live-evidence carriers — so the only
            way to change what turnover costs is to change the cost model's
            own parameter type, with its provenance discipline attached.
        max_trade_fraction: span of the sampled grid as a fraction of NAV.
        n_knots: sampled points (excluding the origin). More knots tighten the
            chord over-estimate; nine spans 2.0 down to ~0.008 of NAV.

    Raises:
        AllocatorError: if the costs package is unavailable.
        PolicyError: on invalid inputs, or if the sampled cost curve is not
            convex increasing (the penalty refuses to mis-state the model).
    """
    cost_fn, asset_cost_params_type, default_params, negative_cost_error = (
        _require_cost_aggregate()
    )
    table = default_params if params is None else params

    names = tuple(assets)
    if not names:
        raise PolicyError("at least one asset is required")
    if len(set(names)) != len(names):
        raise PolicyError(f"asset names must be unique, got {names!r}")
    for asset in names:
        if not isinstance(asset, str) or not asset.strip():
            raise PolicyError(f"asset names must be non-empty strings, got {asset!r}")
    for asset, value in dict(table).items():
        if type(value) is not asset_cost_params_type:
            raise PolicyError(
                f"params[{asset!r}] must be a costs.aggregate.AssetCostParams built under "
                f"the cost model's own provenance rules, got {type(value).__name__}. "
                "There is no entry point that accepts a hand-typed cost curve (SPEC §11)."
            )

    nav = float(nav_usd)
    if not math.isfinite(nav) or nav <= 0.0:
        raise PolicyError(f"nav_usd must be a finite positive book size, got {nav_usd!r}")
    urg = float(urgency)
    if not math.isfinite(urg) or not 0.0 <= urg <= 1.0:
        raise PolicyError(f"urgency must lie in [0, 1], got {urgency!r}")
    if not isinstance(tod, int) or isinstance(tod, bool) or not 0 <= tod <= 23:
        raise PolicyError(f"tod must be an int hour 0-23 UTC, got {tod!r}")
    span = float(max_trade_fraction)
    if not math.isfinite(span) or span <= 0.0:
        raise PolicyError(f"max_trade_fraction must be finite and positive, got {max_trade_fraction!r}")
    if not isinstance(n_knots, int) or isinstance(n_knots, bool) or n_knots < 2:
        raise PolicyError(f"n_knots must be an int of at least 2, got {n_knots!r}")

    grid = _sample_grid(span, n_knots)
    pieces: "Dict[str, Tuple[Tuple[float, float], ...]]" = {}
    knots: "Dict[str, Tuple[Tuple[float, float], ...]]" = {}
    for asset in names:
        if asset not in table:
            raise PolicyError(
                f"asset {asset!r} has no entry in the cost-model parameter table "
                f"{sorted(table)}; the turnover penalty cannot price it"
            )
        points = [(0.0, 0.0)]
        for x in grid:
            try:
                estimate = cost_fn(asset, x * nav, urg, tod, params=table)
            except negative_cost_error as exc:
                # costs.aggregate enforces its own sign contract and refuses to
                # RETURN a negative cost (a rebate-tier fee is the only way to
                # reach it). Same refusal as the non-positive check below, one
                # layer up; restated here so the penalty's own message is what
                # the caller sees rather than a cost-model traceback.
                raise PolicyError(
                    f"the cost model refused to price {asset!r} at notional "
                    f"{x * nav:,.0f}: {exc}. Refusing to build a penalty from a cost "
                    "model that pays you to trade"
                ) from exc
            bps = float(estimate.bps_expected)
            if not math.isfinite(bps) or bps <= 0.0:
                raise PolicyError(
                    f"cost model returned a non-positive expected cost {bps!r} bps for "
                    f"{asset!r} at notional {x * nav:,.0f}; refusing to build a penalty "
                    "from a cost model that pays you to trade"
                )
            points.append((x, x * bps / 1e4))

        chord: "list[Tuple[float, float]]" = []
        previous_slope = 0.0
        for (x0, c0), (x1, c1) in zip(points, points[1:]):
            slope = (c1 - c0) / (x1 - x0)
            if slope < previous_slope - 1e-15:
                raise PolicyError(
                    f"the sampled cost curve for {asset!r} is not convex "
                    f"(chord slope fell from {previous_slope:.6g} to {slope:.6g} at "
                    f"trade fraction {x1:.6g}); the piecewise-linear penalty would "
                    "no longer bound the cost model, so this refuses to build"
                )
            previous_slope = slope
            chord.append((slope, c0 - slope * x0))
        pieces[asset] = tuple(chord)
        knots[asset] = tuple(points)

    return TurnoverPenalty(_FACTORY_TOKEN, pieces, knots, dict(table), nav, urg, tod, span)
