"""The named scenario library — every parameter stated, every choice defensible.

These are the paths the mean-CVaR allocator (SPEC §11, D-029) is stress-tested
against. They are **assumptions, not measurements**: nothing here is fitted to
recorded data, and nothing here may be presented as an estimate of what the
market will do. Their job is to be interpretable stress — a specific, stated,
arguable set of conditions under which an allocation must still be survivable.

Every number below is justified in ``stress/SCENARIOS.md``, which is the
document to read (and to argue with) before trusting a CVaR computed on any of
them. ``StressSpec.describe()`` prints the same parameters at runtime.

The universe is BTC/ETH/SOL — the three symbols the recorder actually
records (``config/d1_universe.yaml``, Kraken spot, D-036) — so that a stress
scenario and a live book are talking about the same assets. Base vols and
correlations are set at round, conservative, *stated* levels; they are not
calibrated, and the moment they should be, that is a RULES amendment and a
calibration job, not an edit to this file.

Two structural conventions worth stating once:

* Drift is **zero** in every scenario except CALM's small positive carry. A
  stress path with a bullish drift flatters the tail: over a 90-day horizon a
  50%/yr drift quietly adds ~12% to every scenario and shrinks the measured
  CVaR. Assuming no drift is the conservative choice and it is the one taken.
* Regimes start from the **stationary** distribution, not from calm. A scenario
  set that always begins in the good regime understates the probability that a
  horizon opens with the market already in trouble.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from stress.params import (
    AssetParams,
    FundingParams,
    JumpParams,
    RegimeParams,
    RegimeSwitching,
    StressSpec,
    annualized_funding_rate,
    correlation_from_offdiagonals,
    uniform_correlation,
)

ASSET_NAMES: Tuple[str, str, str] = ("BTC-USD", "ETH-USD", "SOL-USD")

# Annualized vols. Round numbers at the conservative end of the range crypto
# majors have realized over multi-year windows; SOL is the high-beta name.
_VOL = {"BTC-USD": 0.55, "ETH-USD": 0.70, "SOL-USD": 0.95}

# Loading on the market-wide jump. BTC is the numeraire (1.0); the others gap
# harder in a common event, which is the empirical regularity that matters for
# an allocator — the "diversifier" is the one that falls furthest.
_SYSTEMIC_BETA = {"BTC-USD": 1.00, "ETH-USD": 1.15, "SOL-USD": 1.40}

# Everyday cross-asset correlation: high, and higher between the majors.
_CALM_CORRELATION = correlation_from_offdiagonals(
    3, uniform=0.75, pairs={(0, 1): 0.85}
)

# Stress correlation: 0.95 across the board. Not 1.0 — a singular correlation
# matrix has no Cholesky factor and, more to the point, claiming perfect
# co-movement is a stronger statement than the data supports even in a crash.
_STRESS_CORRELATION = uniform_correlation(3, 0.95)

# Calm perp funding: 0.01% per 8h, the venue-neutral textbook level (1095
# settlements a year) ≈ +11%/yr, longs paying shorts.
CALM_FUNDING_RATE = annualized_funding_rate(0.0001, 1095.0)

# Stressed funding: −0.10% per 8h sustained ≈ −110%/yr. Real perp funding has
# printed far worse for hours; this is a level that can *persist* for the
# fortnight the stress regime lasts, which is what makes it a carry problem
# rather than a rounding error.
STRESSED_FUNDING_RATE = annualized_funding_rate(-0.0010, 1095.0)

_FUNDING_MEAN_REVERSION = 26.0  # /yr → reversion half-life ≈ 9.7 days
_FUNDING_VOL = 0.60  # /yr; ~3.1%/yr per daily step innovation


def _assets(
    jumps: JumpParams,
    funding: bool = False,
    funding_overrides: Optional[Dict[str, float]] = None,
    drift: float = 0.0,
    funding_correlation: float = 0.0,
) -> Tuple[AssetParams, ...]:
    """Build the three-asset universe with one jump/funding configuration."""
    built = []
    for name in ASSET_NAMES:
        funding_params = None
        if funding:
            funding_params = FundingParams(
                long_run_rate=CALM_FUNDING_RATE,
                mean_reversion_per_year=_FUNDING_MEAN_REVERSION,
                vol_per_year=_FUNDING_VOL,
                shock_correlation=funding_correlation,
                regime_overrides=dict(funding_overrides or {}),
            )
        built.append(
            AssetParams(
                name=name,
                drift_per_year=drift,
                vol_per_year=_VOL[name],
                idiosyncratic_jumps=jumps,
                systemic_beta=_SYSTEMIC_BETA[name],
                funding=funding_params,
            )
        )
    return tuple(built)


# --- PLAIN_DIFFUSION --------------------------------------------------------
PLAIN_DIFFUSION = StressSpec(
    name="plain_diffusion",
    description=(
        "Geometric Brownian motion, one regime, zero jumps, no funding. The "
        "analytic reference: every moment of this scenario is known in closed "
        "form, so it is what the generator is checked against before any "
        "scenario with structure is believed. Not a stress scenario — a ruler."
    ),
    assets=_assets(JumpParams.none()),
    correlation=_CALM_CORRELATION,
    regime_switching=RegimeSwitching.single("diffusion"),
    systemic_jumps=JumpParams.none(),
    steps_per_year=365.0,
)

# --- CALM -------------------------------------------------------------------
CALM = StressSpec(
    name="calm",
    description=(
        "The benign world: single regime, base vol, rare and small "
        "idiosyncratic jumps (2/yr, −1% mean, 3% dispersion), no market-wide "
        "jump, funding sitting at its textbook +11%/yr with longs paying "
        "shorts. Modest +8%/yr drift — the only scenario given a positive one, "
        "because 'calm' means the carry is being earned. This is the baseline "
        "every stress comparison is made against."
    ),
    assets=_assets(
        JumpParams(intensity_per_year=2.0, mean_log_size=-0.01, stdev_log_size=0.03),
        funding=True,
        drift=0.08,
    ),
    correlation=_CALM_CORRELATION,
    regime_switching=RegimeSwitching.single("calm"),
    systemic_jumps=JumpParams.none(),
    steps_per_year=365.0,
)

# --- VOL_REGIME -------------------------------------------------------------
VOL_REGIME = StressSpec(
    name="vol_regime",
    description=(
        "Vol-regime switching in isolation — no jumps at all, so any fat tail "
        "measured here is produced purely by the regime mixture. Calm lasts "
        "~120 days and runs at base vol with base correlation; stress lasts "
        "~15 days, triples vol, and pushes every correlation to 0.95. "
        "Stationary share of stress ≈ 11%. The scenario that answers 'how much "
        "of my tail is regime switching, before a single jump fires?'"
    ),
    assets=_assets(JumpParams.none(), funding=True),
    correlation=_CALM_CORRELATION,
    regime_switching=RegimeSwitching(
        regimes=(
            RegimeParams(name="calm", vol_multiplier=1.0, jump_intensity_multiplier=1.0),
            RegimeParams(
                name="stress",
                vol_multiplier=3.0,
                jump_intensity_multiplier=1.0,
                correlation_override=_STRESS_CORRELATION,
            ),
        ),
        mean_duration_years=(120.0 / 365.0, 15.0 / 365.0),
    ),
    systemic_jumps=JumpParams.none(),
    steps_per_year=365.0,
)

# --- CRASH ------------------------------------------------------------------
CRASH = StressSpec(
    name="crash",
    description=(
        "The scenario the allocator exists to survive. Everything is on at "
        "once: vol-regime switching (calm ~120d at base vol, stress ~15d at "
        "3x vol and 0.95 correlation), idiosyncratic jumps at 8/yr with a −1% "
        "mean, and a MARKET-WIDE jump at 2/yr in calm and 16/yr in stress with "
        "a −12% mean log size (~−11%) and 6% dispersion, loaded 1.00/1.15/1.40 "
        "onto BTC/ETH/SOL. The market-wide jump is one event that hits every "
        "asset in the same step: it is perfectly correlated by construction, "
        "which is precisely the co-movement a covariance matrix estimated in "
        "calm markets will not contain. Zero diffusive drift — the jumps and "
        "the Itô term then impose their own, −85%/yr in log terms for BTC and "
        "more for the higher-beta names, decomposed in SCENARIOS.md. Funding "
        "present but not stressed — this is a price "
        "crash, not a funding crisis; that is the next scenario."
    ),
    assets=_assets(
        JumpParams(intensity_per_year=8.0, mean_log_size=-0.01, stdev_log_size=0.05),
        funding=True,
    ),
    correlation=_CALM_CORRELATION,
    regime_switching=RegimeSwitching(
        regimes=(
            RegimeParams(name="calm", vol_multiplier=1.0, jump_intensity_multiplier=1.0),
            RegimeParams(
                name="stress",
                vol_multiplier=3.0,
                jump_intensity_multiplier=8.0,
                correlation_override=_STRESS_CORRELATION,
            ),
        ),
        mean_duration_years=(120.0 / 365.0, 15.0 / 365.0),
    ),
    systemic_jumps=JumpParams(
        intensity_per_year=2.0, mean_log_size=-0.12, stdev_log_size=0.06
    ),
    steps_per_year=365.0,
)

# --- FUNDING_STRESS ---------------------------------------------------------
FUNDING_STRESS = StressSpec(
    name="funding_stress",
    description=(
        "A funding crisis rather than a price crash. Two regimes: normal "
        "(~150 days, base vol, funding at +11%/yr) and inversion (~20 days, "
        "1.8x vol, funding pinned at −110%/yr — i.e. −0.10% per 8h sustained, "
        "so SHORTS pay). Funding innovations are correlated +0.70 with each "
        "asset's own price shock, so the rate collapses at the same time the "
        "price does: the basis harvester is short the perp, and it gets hit on "
        "the funding leg exactly when its hedge would otherwise be working. "
        "A small market-wide jump (2/yr, −6%) is present so the price leg is "
        "not a free hedge. The point of this scenario is that its damage lives "
        "in the funding column, invisible to any risk model that only looks at "
        "price returns — which is why CVaR must be computed net of funding."
    ),
    assets=_assets(
        JumpParams(intensity_per_year=4.0, mean_log_size=-0.01, stdev_log_size=0.04),
        funding=True,
        funding_overrides={"inversion": STRESSED_FUNDING_RATE},
        funding_correlation=0.70,
    ),
    correlation=_CALM_CORRELATION,
    regime_switching=RegimeSwitching(
        regimes=(
            RegimeParams(name="normal", vol_multiplier=1.0, jump_intensity_multiplier=1.0),
            RegimeParams(
                name="inversion",
                vol_multiplier=1.8,
                jump_intensity_multiplier=2.0,
                correlation_override=_STRESS_CORRELATION,
            ),
        ),
        mean_duration_years=(150.0 / 365.0, 20.0 / 365.0),
    ),
    systemic_jumps=JumpParams(
        intensity_per_year=2.0, mean_log_size=-0.06, stdev_log_size=0.04
    ),
    steps_per_year=365.0,
)


SCENARIOS: Dict[str, StressSpec] = {
    spec.name: spec
    for spec in (PLAIN_DIFFUSION, CALM, VOL_REGIME, CRASH, FUNDING_STRESS)
}


def list_scenarios() -> Tuple[str, ...]:
    """Registered scenario names, in registration order."""
    return tuple(SCENARIOS)


def get_scenario(name: str) -> StressSpec:
    """Look up a scenario by name, with a useful error for a typo."""
    try:
        return SCENARIOS[name]
    except KeyError:
        raise KeyError(
            "no stress scenario {!r}; registered: {}".format(name, list(SCENARIOS))
        )
