"""The generator: parameters in, stress paths out.

One public entry point, :func:`generate_paths`, and one result object,
:class:`StressPaths`. Everything is vectorized over
``(n_paths, n_steps, n_assets)``; the only Python-level loops are the regime
chain and the funding recursion, both of which are genuinely sequential in
time and both of which stay vectorized across paths.

**The exact increment expression**, because a test depends on it and because a
reader should not have to infer it from three files::

    increment = drift + (sigma_eff * sqrt_dt) * z
    log_return = increment - compensator + idio_jump + systemic_jump

with ``drift = (mu - 0.5 * sigma_eff**2) * dt`` and
``sigma_eff = sigma * vol_multiplier[regime]``. When every jump intensity is
zero the last three terms are *exactly* 0.0 — not small, zero — so a zero-jump
configuration collapses to the plain diffusion term and nothing else. That is
tested by reconstruction from the published substream, not by a moment
comparison, in ``tests/stress/test_paths.py``.

The compound-Poisson sum is drawn in closed form rather than jump-by-jump: if
``N`` jumps of size ``N(m, δ²)`` land in a step, their sum is exactly
``N·m + √N·δ·g`` with ``g`` standard normal. Same distribution, one draw, and —
the reason it matters here — a **fixed draw shape** that does not depend on how
many jumps happened, which is what keeps the substreams independent of the
scenario's jump parameters.

No timestamps. Synthetic paths carry a step index and nothing that looks like
a clock, deliberately: there is no honest way to join a generated path to
recorded market data, and a column named ``event_ts`` would eventually invite
someone to try.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, Sequence, Tuple

import numpy as np

from stress import markov, rng
from stress.params import StressSpec

if TYPE_CHECKING:  # pragma: no cover - typing only; pandas is a lazy import
    import pandas as pd


@dataclass(frozen=True, eq=False)
class StressPaths:
    """A generated scenario set: the object the allocator's CVaR reads.

    Arrays are read-only. ``log_returns`` and ``funding_rates`` are
    ``(n_paths, n_steps, n_assets)``; ``regimes`` and ``systemic_jump_counts``
    are ``(n_paths, n_steps)`` — regimes and the systemic jump are market-wide
    by construction, so they have no asset axis.

    ``funding_rates`` are **annualized** rates, positive = longs pay shorts.
    Assets with no funding leg carry zeros.
    """

    scenario: str
    assets: Tuple[str, ...]
    log_returns: np.ndarray
    regimes: np.ndarray
    regime_names: Tuple[str, ...]
    funding_rates: np.ndarray
    idio_jump_counts: np.ndarray
    systemic_jump_counts: np.ndarray
    initial_prices: Tuple[float, ...]
    steps_per_year: float
    seed: int

    @property
    def n_paths(self) -> int:
        return self.log_returns.shape[0]

    @property
    def n_steps(self) -> int:
        return self.log_returns.shape[1]

    @property
    def n_assets(self) -> int:
        return self.log_returns.shape[2]

    @property
    def dt(self) -> float:
        return 1.0 / float(self.steps_per_year)

    def index_of(self, asset_name: str) -> int:
        try:
            return self.assets.index(asset_name)
        except ValueError:
            raise KeyError(
                "no asset {!r} in these paths; have {}".format(asset_name, list(self.assets))
            )

    def net_log_returns(self) -> np.ndarray:
        """Log returns net of funding, for a **long** position.

        One step of a long perp costs ``f·Δt`` in funding (positive rate =
        longs pay). A short position's return is the negative of this array, so
        a book is expressed by signing the weights, not by re-generating.
        """
        return self.log_returns - self.funding_rates * self.dt

    def prices(self) -> np.ndarray:
        """Price levels, ``(n_paths, n_steps, n_assets)``, from the log returns.

        Step ``t`` is the price *after* the t-th return; the initial price
        itself is not a row (it is in ``initial_prices``).
        """
        initial = np.asarray(self.initial_prices, dtype=float)
        return initial[None, None, :] * np.exp(np.cumsum(self.log_returns, axis=1))

    def terminal_simple_returns(
        self, horizon_steps: Optional[int] = None, net_of_funding: bool = False
    ) -> np.ndarray:
        """Per-path, per-asset simple return over the horizon: ``(n_paths, n_assets)``.

        This is the scenario matrix a mean-CVaR allocator consumes — one row per
        scenario, one column per asset, simple (not log) returns so that a
        portfolio is a plain weighted sum.
        """
        steps = self.n_steps if horizon_steps is None else int(horizon_steps)
        if not 1 <= steps <= self.n_steps:
            raise ValueError(
                "horizon_steps must be in [1, {}], got {!r}".format(self.n_steps, horizon_steps)
            )
        source = self.net_log_returns() if net_of_funding else self.log_returns
        return np.expm1(source[:, :steps, :].sum(axis=1))

    def regime_shares(self) -> np.ndarray:
        """Fraction of all (path, step) cells spent in each regime."""
        counts = np.bincount(self.regimes.ravel(), minlength=len(self.regime_names))
        return counts / float(self.regimes.size)

    def to_frame(self, path_ids: Optional[Sequence[int]] = None) -> "pd.DataFrame":
        """Tidy long frame validated against ``stress.schema.STRESS_PATH_SCHEMA``.

        Materializes ``n_paths × n_steps × n_assets`` rows, so pass ``path_ids``
        to take a slice for inspection rather than melting a 200×500×3 run into
        300k rows by accident. Imported lazily: the generator itself needs only
        NumPy, and nothing on the allocator's path should pull pandas.
        """
        import pandas as pd  # local import, see docstring

        from stress.schema import STRESS_PATH_SCHEMA

        selected = (
            np.arange(self.n_paths) if path_ids is None else np.asarray(path_ids, dtype=int)
        )
        if selected.size and (selected.min() < 0 or selected.max() >= self.n_paths):
            raise IndexError("path_ids out of range for {} paths".format(self.n_paths))

        n_sel, n_steps, n_assets = selected.size, self.n_steps, self.n_assets
        initial = np.asarray(self.initial_prices, dtype=float)
        selected_returns = self.log_returns[selected]
        selected_prices = initial[None, None, :] * np.exp(
            np.cumsum(selected_returns, axis=1)
        )
        path_col = np.repeat(selected, n_steps * n_assets)
        step_col = np.tile(np.repeat(np.arange(n_steps), n_assets), n_sel)
        asset_col = np.tile(np.asarray(self.assets, dtype=object), n_sel * n_steps)
        regime_col = np.repeat(
            np.asarray(self.regime_names, dtype=object)[self.regimes[selected].ravel()],
            n_assets,
        )
        frame = pd.DataFrame(
            {
                "scenario": self.scenario,
                "path_id": path_col,
                "step": step_col,
                "asset": asset_col,
                "regime": regime_col,
                "log_return": selected_returns.ravel(),
                "price": selected_prices.ravel(),
                "funding_rate": self.funding_rates[selected].ravel(),
            }
        )
        return STRESS_PATH_SCHEMA.validate(frame)


def _readonly(array: np.ndarray) -> np.ndarray:
    array.flags.writeable = False
    return array


def generate_paths(
    spec: StressSpec, n_paths: int, n_steps: int, seed: int
) -> StressPaths:
    """Simulate ``n_paths`` independent paths of ``n_steps`` steps under ``spec``.

    Deterministic in ``(spec, n_paths, n_steps, seed)``: the same call always
    returns byte-identical arrays, and changing one component's parameters
    never perturbs another's draws (:mod:`stress.rng`).

    Paths are mutually independent — every draw is elementwise — which is what
    licenses the batch-means error bars in :mod:`stress.moments` and the
    scenario-matrix reading in :mod:`stress.cvar`.
    """
    if n_paths <= 0 or n_steps <= 0:
        raise ValueError("n_paths and n_steps must both be >= 1")
    n_paths, n_steps = int(n_paths), int(n_steps)
    n_assets = spec.n_assets
    shape = (n_paths, n_steps, n_assets)
    dt = spec.dt
    sqrt_dt = math.sqrt(dt)
    switching = spec.regime_switching

    # --- regime chain (market-wide) ----------------------------------------
    transition = switching.transition_matrix(dt)
    regime_idx = markov.simulate_chain(
        transition,
        switching.initial_distribution(dt),
        n_paths,
        n_steps,
        rng.substream(seed, rng.REGIME),
    )

    vol_multiplier = np.array([r.vol_multiplier for r in switching.regimes])
    jump_multiplier = np.array([r.jump_intensity_multiplier for r in switching.regimes])
    step_vol_multiplier = vol_multiplier[regime_idx]  # (n_paths, n_steps)
    step_jump_multiplier = jump_multiplier[regime_idx]

    # --- correlated diffusion shocks ---------------------------------------
    independent = rng.substream(seed, rng.DIFFUSION).standard_normal(shape)
    shocks = np.empty_like(independent)
    for k, regime in enumerate(switching.regimes):
        mask = regime_idx == k
        if not mask.any():
            continue
        chol = np.linalg.cholesky(np.asarray(spec.correlation_in(regime), dtype=float))
        shocks[mask] = independent[mask] @ chol.T

    sigma = np.array([a.vol_per_year for a in spec.assets])
    mu = np.array([a.drift_per_year for a in spec.assets])
    sigma_eff = sigma[None, None, :] * step_vol_multiplier[:, :, None]
    drift = (mu[None, None, :] - 0.5 * sigma_eff ** 2) * dt
    log_returns = drift + (sigma_eff * sqrt_dt) * shocks

    # --- idiosyncratic jumps ------------------------------------------------
    idio_lambda_dt = (
        np.array([a.idiosyncratic_jumps.intensity_per_year for a in spec.assets])[None, None, :]
        * step_jump_multiplier[:, :, None]
        * dt
    )
    idio_counts = rng.substream(seed, rng.IDIO_JUMP_COUNTS).poisson(idio_lambda_dt)
    idio_normals = rng.substream(seed, rng.IDIO_JUMP_SIZES).standard_normal(shape)
    idio_mean = np.array([a.idiosyncratic_jumps.mean_log_size for a in spec.assets])
    idio_sd = np.array([a.idiosyncratic_jumps.stdev_log_size for a in spec.assets])
    idio_jump = idio_counts * idio_mean[None, None, :] + np.sqrt(idio_counts) * (
        idio_sd[None, None, :] * idio_normals
    )

    # --- the market-wide jump ----------------------------------------------
    systemic = spec.systemic_jumps
    systemic_lambda_dt = systemic.intensity_per_year * step_jump_multiplier * dt
    systemic_counts = rng.substream(seed, rng.SYSTEMIC_JUMP_COUNTS).poisson(systemic_lambda_dt)
    systemic_normals = rng.substream(seed, rng.SYSTEMIC_JUMP_SIZES).standard_normal(
        (n_paths, n_steps)
    )
    common_jump = systemic_counts * systemic.mean_log_size + np.sqrt(systemic_counts) * (
        systemic.stdev_log_size * systemic_normals
    )
    beta = np.array([a.systemic_beta for a in spec.assets])
    systemic_jump = common_jump[:, :, None] * beta[None, None, :]

    if spec.compensate_jumps:
        idio_compensator = idio_lambda_dt * np.array(
            [a.idiosyncratic_jumps.compensator() for a in spec.assets]
        )[None, None, :]
        systemic_compensator = systemic_lambda_dt[:, :, None] * np.array(
            [systemic.compensator(b) for b in beta]
        )[None, None, :]
        log_returns -= idio_compensator + systemic_compensator

    log_returns += idio_jump
    log_returns += systemic_jump

    funding_rates = _simulate_funding(spec, regime_idx, shocks, seed, shape, dt, sqrt_dt)

    return StressPaths(
        scenario=spec.name,
        assets=spec.asset_names,
        log_returns=_readonly(log_returns),
        regimes=_readonly(regime_idx),
        regime_names=switching.names,
        funding_rates=_readonly(funding_rates),
        idio_jump_counts=_readonly(idio_counts),
        systemic_jump_counts=_readonly(systemic_counts),
        initial_prices=tuple(a.initial_price for a in spec.assets),
        steps_per_year=spec.steps_per_year,
        seed=int(seed),
    )


def _simulate_funding(
    spec: StressSpec,
    regime_idx: np.ndarray,
    shocks: np.ndarray,
    seed: int,
    shape: Tuple[int, int, int],
    dt: float,
    sqrt_dt: float,
) -> np.ndarray:
    """Per-asset OU funding rates, regime-dependent long-run level.

    Assets without a funding leg keep an all-zero column. The funding substream
    is only touched when at least one asset has funding — it is independent of
    every other stream, so skipping it perturbs nothing.
    """
    funding_rates = np.zeros(shape, dtype=float)
    if not spec.has_funding:
        return funding_rates

    normals = rng.substream(seed, rng.FUNDING).standard_normal(shape)
    n_steps = shape[1]
    stationary = spec.regime_switching.stationary(dt)
    regime_names = spec.regime_switching.names

    for i, asset in enumerate(spec.assets):
        params = asset.funding
        if params is None:
            continue
        theta_by_regime = np.array([params.long_run_rate_in(name) for name in regime_names])
        theta = theta_by_regime[regime_idx]  # (n_paths, n_steps)
        if params.initial_rate is None:
            initial = float(np.dot(stationary, theta_by_regime))
        else:
            initial = float(params.initial_rate)

        rho = params.shock_correlation
        innovation = rho * shocks[:, :, i] + math.sqrt(max(0.0, 1.0 - rho * rho)) * normals[:, :, i]
        pull = params.mean_reversion_per_year * dt
        diffusion = params.vol_per_year * sqrt_dt

        rate = np.full(shape[0], initial, dtype=float)
        for t in range(n_steps):
            rate = rate + pull * (theta[:, t] - rate) + diffusion * innovation[:, t]
            funding_rates[:, t, i] = rate
    return funding_rates
