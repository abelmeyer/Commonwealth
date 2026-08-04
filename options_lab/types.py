"""Shared types for the Options Lab pricers (SPEC §14).

Every pricer (Black-Scholes, CRR binomial, Monte Carlo) takes an
``OptionSpec`` and returns either a ``float`` price or a ``Greeks`` bundle,
so the three engines are interchangeable in tests and in the eventual vol
surface / hedging work.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OptionType(Enum):
    CALL = "call"
    PUT = "put"


class ExerciseStyle(Enum):
    EUROPEAN = "european"
    AMERICAN = "american"


@dataclass(frozen=True)
class OptionSpec:
    """Contract terms. Rates/vol are continuously-compounded annualized fractions."""

    spot: float
    strike: float
    maturity: float  # years to expiry, > 0
    rate: float  # risk-free rate, continuously compounded
    vol: float  # annualized volatility, > 0
    option_type: OptionType
    dividend_yield: float = 0.0

    def __post_init__(self) -> None:
        if self.spot <= 0:
            raise ValueError(f"spot must be positive, got {self.spot}")
        if self.strike <= 0:
            raise ValueError(f"strike must be positive, got {self.strike}")
        if self.maturity <= 0:
            raise ValueError(f"maturity must be positive, got {self.maturity}")
        if self.vol <= 0:
            raise ValueError(f"vol must be positive, got {self.vol}")


@dataclass(frozen=True)
class Greeks:
    """Raw per-unit sensitivities: d(price)/d(spot|vol|time|rate).

    Not scaled to trader convention (vega per 1 vol *point*, theta per day) —
    callers scale at the display layer. ``theta`` is d(price)/d(t) in calendar
    time (matches QuantLib's sign convention: negative for a long option as
    time passes, since maturity is falling).
    """

    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float
