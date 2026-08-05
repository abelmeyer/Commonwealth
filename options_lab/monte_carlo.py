"""Monte Carlo pricer: European vanilla + path-dependent arithmetic Asian (SPEC §14).

GBM is simulated exactly at each fixing date (the log-price transition over
any interval is itself Gaussian, so stepwise simulation carries no
discretization bias — the only Monte Carlo error is sampling error). European
uses the closed-form terminal distribution directly; the Asian arithmetic
average is the path-dependent case SPEC §14 asks for and has no closed form,
which is the actual reason to reach for Monte Carlo instead of the other two
engines.

Variance reduction: antithetic variates only (pair each draw with its
mirror). Greeks reuse the same RNG seed across bumped repricings (common
random numbers) so the finite difference isn't swamped by independent
sampling noise between the two prices being subtracted.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .types import Greeks, OptionSpec, OptionType

DEFAULT_PATHS = 200_000
DEFAULT_FIXINGS = 50


@dataclass(frozen=True)
class MCResult:
    price: float
    stderr: float


def _payoff(level: np.ndarray, strike: float, option_type: OptionType) -> np.ndarray:
    if option_type is OptionType.CALL:
        return np.maximum(level - strike, 0.0)
    return np.maximum(strike - level, 0.0)


def _draw_normals(n_paths: int, n_fixings: int, rng: np.random.Generator, antithetic: bool) -> np.ndarray:
    if antithetic:
        if n_paths % 2 != 0:
            raise ValueError("n_paths must be even when antithetic=True")
        half = rng.standard_normal((n_paths // 2, n_fixings))
        return np.concatenate([half, -half], axis=0)
    return rng.standard_normal((n_paths, n_fixings))


def _simulate_terminal(spec: OptionSpec, n_paths: int, rng: np.random.Generator, antithetic: bool) -> np.ndarray:
    Z = _draw_normals(n_paths, 1, rng, antithetic)[:, 0]
    T = spec.maturity
    drift = (spec.rate - spec.dividend_yield - 0.5 * spec.vol ** 2) * T
    return spec.spot * np.exp(drift + spec.vol * np.sqrt(T) * Z)


def _simulate_paths(
    spec: OptionSpec, n_fixings: int, n_paths: int, rng: np.random.Generator, antithetic: bool
) -> np.ndarray:
    dt = spec.maturity / n_fixings
    drift = (spec.rate - spec.dividend_yield - 0.5 * spec.vol ** 2) * dt
    vol_sqrt_dt = spec.vol * np.sqrt(dt)
    Z = _draw_normals(n_paths, n_fixings, rng, antithetic)
    log_increments = drift + vol_sqrt_dt * Z
    log_paths = np.cumsum(log_increments, axis=1) + np.log(spec.spot)
    return np.exp(log_paths)


def _mc_result(discounted_payoff: np.ndarray) -> MCResult:
    n = discounted_payoff.shape[0]
    return MCResult(
        price=float(discounted_payoff.mean()),
        stderr=float(discounted_payoff.std(ddof=1) / np.sqrt(n)),
    )


def european_price(
    spec: OptionSpec,
    n_paths: int = DEFAULT_PATHS,
    seed: int | None = None,
    antithetic: bool = True,
) -> MCResult:
    rng = np.random.default_rng(seed)
    terminal = _simulate_terminal(spec, n_paths, rng, antithetic)
    payoff = _payoff(terminal, spec.strike, spec.option_type)
    discounted = np.exp(-spec.rate * spec.maturity) * payoff
    return _mc_result(discounted)


def asian_price(
    spec: OptionSpec,
    n_fixings: int = DEFAULT_FIXINGS,
    n_paths: int = DEFAULT_PATHS,
    seed: int | None = None,
    antithetic: bool = True,
) -> MCResult:
    """Arithmetic-average Asian option, averaged over ``n_fixings`` equally spaced dates."""
    rng = np.random.default_rng(seed)
    paths = _simulate_paths(spec, n_fixings, n_paths, rng, antithetic)
    average = paths.mean(axis=1)
    payoff = _payoff(average, spec.strike, spec.option_type)
    discounted = np.exp(-spec.rate * spec.maturity) * payoff
    return _mc_result(discounted)


def _with(spec: OptionSpec, **overrides: float) -> OptionSpec:
    fields = dict(
        spot=spec.spot,
        strike=spec.strike,
        maturity=spec.maturity,
        rate=spec.rate,
        vol=spec.vol,
        option_type=spec.option_type,
        dividend_yield=spec.dividend_yield,
    )
    fields.update(overrides)
    return OptionSpec(**fields)


def european_greeks(
    spec: OptionSpec,
    n_paths: int = DEFAULT_PATHS,
    seed: int = 0,
    antithetic: bool = True,
    spot_bump: float = 1e-2,
    vol_bump: float = 1e-3,
    time_bump: float = 1e-3,
    rate_bump: float = 1e-3,
) -> Greeks:
    """Central finite-difference greeks with common random numbers across bumps."""

    def p(**overrides: float) -> float:
        return european_price(_with(spec, **overrides), n_paths=n_paths, seed=seed, antithetic=antithetic).price

    base = p()
    p_up, p_down = p(spot=spec.spot + spot_bump), p(spot=spec.spot - spot_bump)
    delta = (p_up - p_down) / (2.0 * spot_bump)
    gamma = (p_up - 2.0 * base + p_down) / (spot_bump ** 2)

    v_up, v_down = p(vol=spec.vol + vol_bump), p(vol=spec.vol - vol_bump)
    vega = (v_up - v_down) / (2.0 * vol_bump)

    t_down = p(maturity=max(spec.maturity - time_bump, 1e-8))
    theta = -(base - t_down) / time_bump

    r_up, r_down = p(rate=spec.rate + rate_bump), p(rate=spec.rate - rate_bump)
    rho = (r_up - r_down) / (2.0 * rate_bump)

    return Greeks(delta=delta, gamma=gamma, vega=vega, theta=theta, rho=rho)


def asian_greeks(
    spec: OptionSpec,
    n_fixings: int = DEFAULT_FIXINGS,
    n_paths: int = DEFAULT_PATHS,
    seed: int = 0,
    antithetic: bool = True,
    spot_bump: float = 1e-2,
    vol_bump: float = 1e-3,
    time_bump: float = 1e-3,
    rate_bump: float = 1e-3,
) -> Greeks:
    """Central finite-difference greeks with common random numbers across bumps."""

    def p(**overrides: float) -> float:
        return asian_price(
            _with(spec, **overrides), n_fixings=n_fixings, n_paths=n_paths, seed=seed, antithetic=antithetic
        ).price

    base = p()
    p_up, p_down = p(spot=spec.spot + spot_bump), p(spot=spec.spot - spot_bump)
    delta = (p_up - p_down) / (2.0 * spot_bump)
    gamma = (p_up - 2.0 * base + p_down) / (spot_bump ** 2)

    v_up, v_down = p(vol=spec.vol + vol_bump), p(vol=spec.vol - vol_bump)
    vega = (v_up - v_down) / (2.0 * vol_bump)

    t_down = p(maturity=max(spec.maturity - time_bump, 1e-8))
    theta = -(base - t_down) / time_bump

    r_up, r_down = p(rate=spec.rate + rate_bump), p(rate=spec.rate - rate_bump)
    rho = (r_up - r_down) / (2.0 * rate_bump)

    return Greeks(delta=delta, gamma=gamma, vega=vega, theta=theta, rho=rho)
