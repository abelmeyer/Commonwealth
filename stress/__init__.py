"""Synthetic stress paths for the mean-CVaR allocator (SPEC §11 v1.3).

**What this is.** A parametric generator of adverse market paths — jump
diffusion with regime-switching volatility, correlated cross-asset shocks, a
market-wide jump, and a funding-stress leg — plus the CVaR machinery that turns
a generated scenario set into the number a mean-CVaR allocator optimizes
against (D-029).

**What this is not.** Not a forecast, not a model of anything, not fitted to
data. D-028(c) contemplates Kronos-generated synthetic K-lines for the same
purpose; that path is gated and is not this package. Nothing here is machine
learned. Every scenario is a stated set of numbers a human can read, argue with,
and pre-register — which is the only form in which a stress test can be
evidence rather than decoration.

**Reading order.** ``stress/SCENARIOS.md`` states and justifies every parameter;
:mod:`stress.params` is the model, one paragraph per component;
:mod:`stress.paths` generates; :mod:`stress.moments` says what the generator is
supposed to produce, in closed form; :mod:`stress.cvar` is the allocator's
interface.

Typical use::

    from stress import generate_paths, get_scenario, cvar_from_paths, equal_weights

    crash = generate_paths(get_scenario("crash"), n_paths=2000, n_steps=90, seed=7)
    book = equal_weights(crash.n_assets)
    tail = cvar_from_paths(crash, book, alpha=0.95, net_of_funding=True)

Three properties this package guarantees, each pinned by a test in
``tests/stress/``:

1. **Reproducibility.** The same seed gives byte-identical paths, and turning a
   component off leaves the others' draws untouched.
2. **Reduction.** A zero-jump configuration *is* plain diffusion — exactly, not
   approximately.
3. **Ordering.** CVaR on a crash scenario exceeds CVaR on a calm one. This is
   the property the allocator actually consumes; a generator that gets the
   moments right and this wrong is worse than useless.
"""
from __future__ import annotations

from stress.cvar import (
    conditional_value_at_risk,
    cvar_from_paths,
    portfolio_cvar,
    portfolio_returns,
    scenario_matrix,
    value_at_risk,
)
from stress.moments import (
    Moments,
    batch_standard_errors,
    empirical_moments,
    theoretical_funding_mean,
    theoretical_funding_variance,
    theoretical_moments,
)
from stress.params import (
    AssetParams,
    FundingParams,
    JumpParams,
    RegimeParams,
    RegimeSwitching,
    StressSpec,
    annualized_funding_rate,
    correlation_from_offdiagonals,
    equal_weights,
    uniform_correlation,
)
from stress.paths import StressPaths, generate_paths
from stress.scenarios import SCENARIOS, get_scenario, list_scenarios
from stress.schema import STRESS_PATH_SCHEMA

__all__ = [
    "AssetParams",
    "FundingParams",
    "JumpParams",
    "Moments",
    "RegimeParams",
    "RegimeSwitching",
    "SCENARIOS",
    "STRESS_PATH_SCHEMA",
    "StressPaths",
    "StressSpec",
    "annualized_funding_rate",
    "batch_standard_errors",
    "conditional_value_at_risk",
    "correlation_from_offdiagonals",
    "cvar_from_paths",
    "empirical_moments",
    "equal_weights",
    "generate_paths",
    "get_scenario",
    "list_scenarios",
    "portfolio_cvar",
    "portfolio_returns",
    "scenario_matrix",
    "theoretical_funding_mean",
    "theoretical_funding_variance",
    "theoretical_moments",
    "uniform_correlation",
    "value_at_risk",
]
