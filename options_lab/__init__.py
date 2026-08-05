"""The Options Lab (SPEC §14): Black-Scholes, CRR binomial, and Monte Carlo pricers.

Paper-only in v1 (SPEC §14) — this package is pricing math, not an execution
path; nothing here places an order. See ``black_scholes``, ``binomial``, and
``monte_carlo`` for the three engines, and ``types`` for the shared
``OptionSpec`` / ``Greeks`` contract they all speak.
"""
from .types import ExerciseStyle, Greeks, OptionSpec, OptionType

__all__ = ["ExerciseStyle", "Greeks", "OptionSpec", "OptionType"]
