"""The Options Lab (SPEC §14): pricers, an implied-vol solver, and vol surfaces.

Paper-only in v1 (SPEC §14) — this package is pricing math, not an execution
path; nothing here places an order. See ``black_scholes``, ``binomial``, and
``monte_carlo`` for the three engines and ``types`` for the shared
``OptionSpec`` / ``Greeks`` contract they all speak; ``implied_vol`` inverts
them; ``vol_surface`` fits SVI smiles to quotes and ``arbitrage`` decides
whether the result is a surface anyone should price off.
"""
from .types import ExerciseStyle, Greeks, OptionSpec, OptionType

__all__ = ["ExerciseStyle", "Greeks", "OptionSpec", "OptionType"]
