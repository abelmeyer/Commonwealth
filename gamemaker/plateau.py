"""Parameter-plateau check (RULES §2; SPEC §8 Gamemaker 6).

A genuine edge survives being slightly wrong about its parameters; an
artifact of the sweep lives on a needle. The pre-registered test: perturb
every parameter ±50%, and require the maximum Sharpe in that neighborhood to
be within 30% of the neighborhood median. A sharp peak — or a neighborhood
whose median performance is not even positive — fails.

Concretely: pass iff median(SR) > 0 and max(SR) <= (1 + tolerance) · median(SR).
The median > 0 requirement is implied by RULES §2 ("within 30% of the
median" has no meaning around a non-positive median, and a strategy whose
typical neighbor loses money is a spike by construction); flagged in the PR
for a DECISIONS entry.

The caller evaluates the strategy at each grid point (this package never
runs backtests); ``perturbation_grid`` builds the ±50% cartesian grid from
the chosen parameters.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Dict, List, Mapping, Sequence, Union

import numpy as np

TOLERANCE = 0.30  # RULES §2: max within 30% of neighborhood median
SPAN = 0.50  # SPEC §8: ±50% on every parameter


@dataclass(frozen=True)
class PlateauResult:
    """Outcome of the plateau check over one parameter neighborhood."""

    passed: bool
    max_sharpe: float
    median_sharpe: float
    tolerance: float
    n_cells: int


def plateau_check(
    neighborhood_sharpes: Union[Sequence[float], np.ndarray],
    tolerance: float = TOLERANCE,
) -> PlateauResult:
    """Judge the Sharpe surface over the ±50% parameter neighborhood.

    ``neighborhood_sharpes``: per-period Sharpe ratios at every cell of the
    perturbation grid (including the chosen parameters themselves). At least
    3 cells — a median of fewer is not a neighborhood.
    """
    arr = np.asarray(neighborhood_sharpes, dtype=float).ravel()
    if arr.size < 3:
        raise ValueError(f"need at least 3 neighborhood cells, got {arr.size}")
    if not np.isfinite(arr).all():
        raise ValueError("neighborhood_sharpes contains NaN/inf")
    if not 0 < tolerance < 1:
        raise ValueError(f"tolerance must be in (0, 1), got {tolerance!r}")
    max_sr = float(arr.max())
    median_sr = float(np.median(arr))
    passed = median_sr > 0 and max_sr <= (1 + tolerance) * median_sr
    return PlateauResult(
        passed=passed,
        max_sharpe=max_sr,
        median_sharpe=median_sr,
        tolerance=float(tolerance),
        n_cells=int(arr.size),
    )


def perturbation_grid(
    params: Mapping[str, float],
    n_steps: int = 5,
    span: float = SPAN,
    max_cells: int = 10_000,
) -> List[Dict[str, float]]:
    """The ±span cartesian grid around ``params`` (SPEC §8: span=0.5).

    Each parameter takes ``n_steps`` evenly spaced values across
    [p·(1-span), p·(1+span)]; ``n_steps`` must be odd so the chosen value
    itself is a grid point. Zero-valued parameters are rejected — ±50% of 0
    is 0, which would silently skip perturbing that axis.
    """
    if not params:
        raise ValueError("params is empty — nothing to perturb")
    if int(n_steps) != n_steps or n_steps < 3 or n_steps % 2 == 0:
        raise ValueError(f"n_steps must be an odd integer >= 3, got {n_steps!r}")
    if not 0 < span:
        raise ValueError(f"span must be > 0, got {span!r}")
    if n_steps ** len(params) > max_cells:
        raise ValueError(
            f"{n_steps}^{len(params)} = {n_steps ** len(params)} cells exceeds "
            f"max_cells={max_cells}; lower n_steps or raise max_cells explicitly"
        )
    axes: List[List[float]] = []
    names = list(params)
    for name in names:
        value = params[name]
        if not np.isfinite(value) or value == 0:
            raise ValueError(
                f"parameter {name!r}={value!r} cannot be perturbed multiplicatively; "
                "reparameterize so 0 is not the chosen value"
            )
        axes.append(list(np.linspace(value * (1 - span), value * (1 + span), n_steps)))
    return [dict(zip(names, combo)) for combo in itertools.product(*axes)]
