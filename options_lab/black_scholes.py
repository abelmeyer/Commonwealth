"""Black-Scholes-Merton closed-form European pricer + analytic greeks (SPEC §14).

Own implementation from the standard formulas (Hull, *Options, Futures, and
Other Derivatives*), not a QuantLib wrapper — QuantLib is dev-only, used in
``tests/options_lab`` to validate this against a reference engine, never
imported here. Stdlib ``math.erf`` gives the normal CDF/PDF so this module
has zero third-party dependencies beyond the option spec dataclasses.
"""
from __future__ import annotations

import math

from .types import Greeks, OptionSpec, OptionType

_SQRT_2PI = math.sqrt(2.0 * math.pi)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / _SQRT_2PI


def normalized_call_price(log_moneyness: float, total_variance: float) -> float:
    """Black call price in units of the forward, as a function of ``(k, w)`` only.

    ``k = log(K / F)`` and ``w = sigma**2 * T`` are the only two quantities a
    Black call price depends on once it is expressed as a fraction of the
    forward and stripped of discounting: ``C = D * F * c(k, w)``. This is the
    natural coordinate system for a volatility surface — a slice IS a map from
    ``k`` to ``w`` — so the surface and arbitrage code price through here
    rather than round-tripping a spot, a rate and a dividend yield that would
    only cancel again.
    """
    if total_variance <= 0.0:
        raise ValueError(f"total_variance must be positive, got {total_variance}")
    sqrt_w = math.sqrt(total_variance)
    d1 = (-log_moneyness + 0.5 * total_variance) / sqrt_w
    d2 = d1 - sqrt_w
    return _norm_cdf(d1) - math.exp(log_moneyness) * _norm_cdf(d2)


def _d1_d2(spec: OptionSpec) -> tuple[float, float]:
    S, K, T, r, sigma, q = (
        spec.spot,
        spec.strike,
        spec.maturity,
        spec.rate,
        spec.vol,
        spec.dividend_yield,
    )
    vol_sqrt_t = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    return d1, d2


def price(spec: OptionSpec) -> float:
    """European option price under Black-Scholes-Merton (continuous dividend yield q)."""
    S, K, T, r, q = spec.spot, spec.strike, spec.maturity, spec.rate, spec.dividend_yield
    d1, d2 = _d1_d2(spec)
    disc_q = math.exp(-q * T)
    disc_r = math.exp(-r * T)
    if spec.option_type is OptionType.CALL:
        return S * disc_q * _norm_cdf(d1) - K * disc_r * _norm_cdf(d2)
    return K * disc_r * _norm_cdf(-d2) - S * disc_q * _norm_cdf(-d1)


def greeks(spec: OptionSpec) -> Greeks:
    """Analytic BS greeks. See ``Greeks`` docstring for sign/scale conventions."""
    S, K, T, r, sigma, q = (
        spec.spot,
        spec.strike,
        spec.maturity,
        spec.rate,
        spec.vol,
        spec.dividend_yield,
    )
    d1, d2 = _d1_d2(spec)
    disc_q = math.exp(-q * T)
    disc_r = math.exp(-r * T)
    pdf_d1 = _norm_pdf(d1)
    sqrt_t = math.sqrt(T)

    gamma = disc_q * pdf_d1 / (S * sigma * sqrt_t)
    vega = S * disc_q * pdf_d1 * sqrt_t

    # theta = d(price)/dt in calendar time. Since price is parameterized here by
    # tau = time-to-expiry (spec.maturity) and tau falls as calendar time passes
    # (d(tau)/dt = -1), theta = -d(price)/d(tau) — which is exactly the classic
    # closed-form "Theta" formula below (Hull), not its negation.
    if spec.option_type is OptionType.CALL:
        delta = disc_q * _norm_cdf(d1)
        rho = K * T * disc_r * _norm_cdf(d2)
        theta = (
            -disc_q * S * pdf_d1 * sigma / (2.0 * sqrt_t)
            - r * K * disc_r * _norm_cdf(d2)
            + q * S * disc_q * _norm_cdf(d1)
        )
    else:
        delta = disc_q * (_norm_cdf(d1) - 1.0)
        rho = -K * T * disc_r * _norm_cdf(-d2)
        theta = (
            -disc_q * S * pdf_d1 * sigma / (2.0 * sqrt_t)
            + r * K * disc_r * _norm_cdf(-d2)
            - q * S * disc_q * _norm_cdf(-d1)
        )

    return Greeks(delta=delta, gamma=gamma, vega=vega, theta=theta, rho=rho)
