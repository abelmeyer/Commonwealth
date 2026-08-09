"""Scenario parameters — every knob the generator has, and nothing else.

The design rule for this module (SPEC §11 v1.3, D-028(c) *without* Kronos):
**parametric and interpretable**. A stress scenario is a small pile of numbers
a human can read, argue with, and write into a pre-registration document. No
fitted model, no learned weights, no black box. If a path is scary, you can
point at the parameter that made it scary.

The model, per asset ``i``, over one step of length ``Δt = 1/steps_per_year``:

    r[i,t] = (μ[i] − ½·σ[i,s]²)·Δt        drift, Itô-corrected at regime vol
           + σ[i,s]·√Δt·z[i,t]            diffusion, cross-sectionally correlated
           + Σ_{n≤N[i,t]} Y[i,n]          idiosyncratic compound-Poisson jumps
           + β[i]·Σ_{n≤M[t]} W[n]         the market-wide jump, one event, all assets
           (− the jump compensator, if ``compensate_jumps``)

where ``s = s[t]`` is the vol regime (a Markov chain shared by every asset —
regimes are a property of the market, not of a name), ``z`` is a standard
normal vector with the regime's correlation matrix, ``Y ~ N(m, δ²)`` and
``W ~ N(m_sys, δ_sys²)`` are log jump sizes, and ``N``/``M`` are Poisson counts
with regime-scaled intensities.

Three distinct sources of cross-asset co-movement, deliberately separable:

* **Gaussian correlation** — the everyday co-movement, and it can *rise in the
  stress regime* via ``RegimeParams.correlation_override``. Diversification
  that only exists in calm markets is the thing the allocator must not be
  allowed to believe in.
* **The systemic jump** — a single Poisson event that hits every asset at once,
  scaled by its loading ``β[i]``. Perfectly correlated by construction: this is
  the "everything gapped down together at 03:00" event.
* **Funding** — a separate, mean-reverting per-asset rate that can be forced
  against a carry position in its own regime (see :class:`FundingParams`).

Units are annualized throughout — drift, vol, jump intensity, funding rate,
mean reversion. ``steps_per_year`` is the only place the step size is stated,
so the same scenario means the same thing at daily or hourly resolution.

Sign conventions, matching the rest of the codebase:

* Log jump sizes are *log* returns: ``mean_log_size = -0.12`` is a ~11% drop.
* **Positive funding rate means longs pay shorts** — the same convention as
  ``costs.funding`` (SPEC §6). A negative funding rate is a cost to a short.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Optional, Tuple

import numpy as np

from stress import markov

_CORRELATION_TOLERANCE = 1e-10


def _frozen_array(values, name: str, dtype=float) -> np.ndarray:
    """Copy to a read-only array so a frozen dataclass is actually frozen."""
    arr = np.array(values, dtype=dtype, copy=True)
    arr.flags.writeable = False
    return arr


def _validate_correlation(matrix: np.ndarray, n_assets: int, label: str) -> None:
    if matrix.shape != (n_assets, n_assets):
        raise ValueError(
            "{} must be {}x{} for {} assets, got {}".format(
                label, n_assets, n_assets, n_assets, matrix.shape
            )
        )
    if not np.allclose(matrix, matrix.T, atol=_CORRELATION_TOLERANCE):
        raise ValueError("{} must be symmetric".format(label))
    if not np.allclose(np.diag(matrix), 1.0, atol=_CORRELATION_TOLERANCE):
        raise ValueError("{} must have a unit diagonal".format(label))
    if np.any(np.abs(matrix) > 1.0 + _CORRELATION_TOLERANCE):
        raise ValueError("{} has an entry outside [-1, 1]".format(label))
    try:
        np.linalg.cholesky(matrix)
    except np.linalg.LinAlgError:
        raise ValueError(
            "{} is not positive definite — it is not a correlation matrix any "
            "joint distribution could have. Fix the scenario rather than "
            "nudging the eigenvalues.".format(label)
        )


def annualized_funding_rate(rate_per_interval: float, intervals_per_year: float) -> float:
    """Convert a venue-quoted funding rate to the annualized units used here.

    Perp venues quote funding per settlement interval (Binance/Bybit: 8h, so
    1095 intervals a year). ``0.0001`` per 8h — the textbook "1 bp" calm
    rate — is ``0.1095`` annualized. Simple (not compounded) scaling, which is
    how funding actually accrues on a fixed notional.
    """
    if intervals_per_year <= 0:
        raise ValueError("intervals_per_year must be > 0")
    return float(rate_per_interval) * float(intervals_per_year)


@dataclass(frozen=True)
class JumpParams:
    """A compound-Poisson jump component, in log-return space.

    ``intensity_per_year`` is the expected number of jumps per year (λ);
    sizes are ``N(mean_log_size, stdev_log_size²)``. Setting the intensity to
    zero switches the component off *exactly* — the counts are all zero, the
    sizes multiply out to zero, and the returned increments are bit-identical
    to the jump-free process (see ``stress.rng``).
    """

    intensity_per_year: float = 0.0
    mean_log_size: float = 0.0
    stdev_log_size: float = 0.0

    def __post_init__(self) -> None:
        if self.intensity_per_year < 0:
            raise ValueError("intensity_per_year must be >= 0")
        if self.stdev_log_size < 0:
            raise ValueError("stdev_log_size must be >= 0")
        for name in ("intensity_per_year", "mean_log_size", "stdev_log_size"):
            if not np.isfinite(getattr(self, name)):
                raise ValueError("{} must be finite".format(name))

    @property
    def is_off(self) -> bool:
        return self.intensity_per_year == 0.0

    @classmethod
    def none(cls) -> "JumpParams":
        """The explicit no-jump configuration."""
        return cls(0.0, 0.0, 0.0)

    def raw_moment(self, order: int, loading: float = 1.0) -> float:
        """``E[(loading·Y)^n]`` for ``Y ~ N(m, δ²)``, n ∈ {1,2,3,4}.

        These are the jump contributions to the cumulants of a step return
        (a compound Poisson process has cumulant ``κ_n = λΔt·E[Y^n]``), which
        is how :mod:`stress.moments` states a scenario's target moments in
        closed form.
        """
        m = self.mean_log_size * loading
        d = self.stdev_log_size * abs(loading)
        if order == 1:
            return m
        if order == 2:
            return m ** 2 + d ** 2
        if order == 3:
            return m ** 3 + 3.0 * m * d ** 2
        if order == 4:
            return m ** 4 + 6.0 * (m ** 2) * (d ** 2) + 3.0 * d ** 4
        raise ValueError("raw_moment supports orders 1..4, got {!r}".format(order))

    def compensator(self, loading: float = 1.0) -> float:
        """``E[e^{loading·Y}] − 1`` — the per-unit-λΔt martingale correction."""
        m = self.mean_log_size * loading
        d = self.stdev_log_size * abs(loading)
        return float(np.expm1(m + 0.5 * d * d))


@dataclass(frozen=True)
class FundingParams:
    """Perpetual funding as a mean-reverting rate that regimes can invert.

    Discrete Ornstein–Uhlenbeck on the annualized rate::

        f[t] = f[t-1] + κ·(θ[s] − f[t-1])·Δt + ξ·√Δt·u[t]
        u[t] = ρ·z[t] + √(1−ρ²)·ε[t]

    ``θ[s]`` is the long-run rate *in regime s* — the whole point of the
    funding-stress scenario is that some regime has a θ that is violently
    different from the calm one, and that it *persists* (funding stress that
    lasts one step is not stress, it is noise). ``ρ`` couples the funding
    innovation to that asset's own price shock ``z``, so funding can be made to
    turn against a position exactly while the price is moving against it.

    The initial rate defaults to the regime-weighted long-run mean, which makes
    ``E[f[t]]`` exactly stationary from step 0 (the variance still needs ~1/κ to
    fill in — see :mod:`stress.moments`).

    Positive rate = longs pay shorts (``costs.funding`` convention). The carry
    charged to a long position over one step is ``f[t]·Δt``.
    """

    long_run_rate: float
    mean_reversion_per_year: float
    vol_per_year: float
    shock_correlation: float = 0.0
    regime_overrides: Mapping[str, float] = field(default_factory=dict)
    initial_rate: Optional[float] = None

    def __post_init__(self) -> None:
        if self.mean_reversion_per_year <= 0:
            raise ValueError("mean_reversion_per_year must be > 0 (funding must revert)")
        if self.vol_per_year < 0:
            raise ValueError("vol_per_year must be >= 0")
        if not -1.0 <= self.shock_correlation <= 1.0:
            raise ValueError("shock_correlation must lie in [-1, 1]")
        object.__setattr__(self, "regime_overrides", dict(self.regime_overrides))

    def long_run_rate_in(self, regime_name: str) -> float:
        return float(self.regime_overrides.get(regime_name, self.long_run_rate))


@dataclass(frozen=True)
class RegimeParams:
    """One vol regime: how much it scales vol, jumps, and correlation.

    Multipliers rather than absolute levels, so a regime is a statement about
    the *market* ("stress triples vol and octuples the systemic jump rate")
    that composes with each asset's own vol and each jump's own intensity.
    """

    name: str
    vol_multiplier: float = 1.0
    jump_intensity_multiplier: float = 1.0
    correlation_override: Optional[np.ndarray] = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("a regime needs a name")
        if self.vol_multiplier <= 0:
            raise ValueError("vol_multiplier must be > 0")
        if self.jump_intensity_multiplier < 0:
            raise ValueError("jump_intensity_multiplier must be >= 0")
        if self.correlation_override is not None:
            object.__setattr__(
                self,
                "correlation_override",
                _frozen_array(self.correlation_override, "correlation_override"),
            )


@dataclass(frozen=True, eq=False)
class RegimeSwitching:
    """The regime chain: which regimes exist and how long each one lasts.

    ``mean_duration_years[k]`` is the expected time spent in regime k per
    visit. Write durations in years (``15 / 365`` for a fortnight) and the
    per-step transition matrix follows from the step size — see
    :mod:`stress.markov`.

    ``initial_regime`` pins the chain's starting state; the default is the
    stationary distribution, which is the honest choice for CVaR work — a
    scenario set that always starts calm understates how often a horizon
    *begins* in trouble.
    """

    regimes: Tuple[RegimeParams, ...]
    mean_duration_years: Tuple[float, ...]
    routing: Optional[np.ndarray] = None
    initial_regime: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "regimes", tuple(self.regimes))
        object.__setattr__(self, "mean_duration_years", tuple(float(d) for d in self.mean_duration_years))
        if not self.regimes:
            raise ValueError("at least one regime is required")
        if len(self.regimes) != len(self.mean_duration_years):
            raise ValueError("mean_duration_years must have one entry per regime")
        names = [r.name for r in self.regimes]
        if len(set(names)) != len(names):
            raise ValueError("regime names must be unique, got {}".format(names))
        if self.routing is not None:
            object.__setattr__(self, "routing", _frozen_array(self.routing, "routing"))
        if self.initial_regime is not None and self.initial_regime not in names:
            raise ValueError(
                "initial_regime {!r} is not one of {}".format(self.initial_regime, names)
            )
        # Fails fast on a malformed routing matrix / non-positive duration.
        markov.generator_matrix(self.mean_duration_years, self.routing)

    @property
    def names(self) -> Tuple[str, ...]:
        return tuple(r.name for r in self.regimes)

    @property
    def n_regimes(self) -> int:
        return len(self.regimes)

    def generator(self) -> np.ndarray:
        return markov.generator_matrix(self.mean_duration_years, self.routing)

    def transition_matrix(self, dt: float) -> np.ndarray:
        return markov.transition_matrix(self.generator(), dt)

    def stationary(self, dt: float) -> np.ndarray:
        """Stationary regime probabilities. Independent of ``dt`` in exact
        arithmetic (it is a property of the generator); ``dt`` only selects the
        sampled chain whose fixed point is computed."""
        return markov.stationary_distribution(self.transition_matrix(dt))

    def initial_distribution(self, dt: float) -> np.ndarray:
        if self.initial_regime is None:
            return self.stationary(dt)
        point_mass = np.zeros(self.n_regimes)
        point_mass[self.names.index(self.initial_regime)] = 1.0
        return point_mass

    @classmethod
    def single(cls, name: str = "single") -> "RegimeSwitching":
        """A degenerate one-regime chain — plain, non-switching dynamics."""
        return cls(regimes=(RegimeParams(name=name),), mean_duration_years=(1.0,))


@dataclass(frozen=True)
class AssetParams:
    """One asset's own parameters. Everything cross-asset lives on the spec."""

    name: str
    drift_per_year: float = 0.0
    vol_per_year: float = 0.5
    idiosyncratic_jumps: JumpParams = field(default_factory=JumpParams.none)
    systemic_beta: float = 1.0
    funding: Optional[FundingParams] = None
    initial_price: float = 100.0

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("an asset needs a name")
        if self.vol_per_year < 0:
            raise ValueError("vol_per_year must be >= 0")
        if self.initial_price <= 0:
            raise ValueError("initial_price must be > 0")
        if not np.isfinite(self.drift_per_year) or not np.isfinite(self.systemic_beta):
            raise ValueError("drift_per_year and systemic_beta must be finite")


@dataclass(frozen=True, eq=False)
class StressSpec:
    """A complete, named, self-describing stress scenario.

    Immutable and hashable-by-identity; every array it holds is read-only, so a
    scenario handed out of :mod:`stress.scenarios` cannot be mutated by one
    caller under another's feet.
    """

    name: str
    description: str
    assets: Tuple[AssetParams, ...]
    correlation: np.ndarray
    regime_switching: RegimeSwitching = field(default_factory=RegimeSwitching.single)
    systemic_jumps: JumpParams = field(default_factory=JumpParams.none)
    steps_per_year: float = 365.0
    compensate_jumps: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "assets", tuple(self.assets))
        if not self.name:
            raise ValueError("a scenario needs a name")
        if not self.description:
            raise ValueError(
                "a scenario needs a description — an unexplained stress path is "
                "an unfalsifiable one"
            )
        if not self.assets:
            raise ValueError("at least one asset is required")
        names = [a.name for a in self.assets]
        if len(set(names)) != len(names):
            raise ValueError("asset names must be unique, got {}".format(names))
        if self.steps_per_year <= 0:
            raise ValueError("steps_per_year must be > 0")

        correlation = _frozen_array(self.correlation, "correlation")
        _validate_correlation(correlation, len(self.assets), "correlation")
        object.__setattr__(self, "correlation", correlation)

        for regime in self.regime_switching.regimes:
            if regime.correlation_override is not None:
                _validate_correlation(
                    regime.correlation_override,
                    len(self.assets),
                    "correlation_override for regime {!r}".format(regime.name),
                )
            for asset in self.assets:
                if asset.funding is None:
                    continue
                unknown = set(asset.funding.regime_overrides) - set(self.regime_switching.names)
                if unknown:
                    raise ValueError(
                        "funding regime_overrides for {!r} name unknown regimes: "
                        "{}".format(asset.name, sorted(unknown))
                    )

    # --- derived views -----------------------------------------------------
    @property
    def n_assets(self) -> int:
        return len(self.assets)

    @property
    def asset_names(self) -> Tuple[str, ...]:
        return tuple(a.name for a in self.assets)

    @property
    def dt(self) -> float:
        """Step length in years."""
        return 1.0 / float(self.steps_per_year)

    @property
    def has_funding(self) -> bool:
        return any(a.funding is not None for a in self.assets)

    def index_of(self, asset_name: str) -> int:
        try:
            return self.asset_names.index(asset_name)
        except ValueError:
            raise KeyError(
                "no asset {!r} in scenario {!r}; have {}".format(
                    asset_name, self.name, list(self.asset_names)
                )
            )

    def correlation_in(self, regime: RegimeParams) -> np.ndarray:
        """The correlation matrix that applies while the chain sits in ``regime``."""
        if regime.correlation_override is not None:
            return regime.correlation_override
        return self.correlation

    def describe(self) -> str:
        """A full, human-readable parameter dump.

        Every scenario in this package can state itself. A stress number
        nobody can trace back to a parameter is not evidence, and the
        allocator's CVaR is only as defensible as the paths under it.
        """
        lines = ["scenario: {}".format(self.name), self.description.strip(), ""]
        lines.append(
            "steps_per_year={:g} (dt={:.6g}y)  compensate_jumps={}".format(
                self.steps_per_year, self.dt, self.compensate_jumps
            )
        )
        lines.append("")
        lines.append("assets:")
        for asset in self.assets:
            jumps = asset.idiosyncratic_jumps
            lines.append(
                "  {}: drift={:g}/y vol={:g}/y beta_systemic={:g} S0={:g}".format(
                    asset.name,
                    asset.drift_per_year,
                    asset.vol_per_year,
                    asset.systemic_beta,
                    asset.initial_price,
                )
            )
            lines.append(
                "      idio jumps: lambda={:g}/y mean_log={:g} sd_log={:g}".format(
                    jumps.intensity_per_year, jumps.mean_log_size, jumps.stdev_log_size
                )
            )
            if asset.funding is not None:
                fund = asset.funding
                overrides = ", ".join(
                    "{}={:g}".format(k, v) for k, v in sorted(fund.regime_overrides.items())
                )
                lines.append(
                    "      funding: theta={:g}/y kappa={:g}/y xi={:g}/y rho={:g}{}".format(
                        fund.long_run_rate,
                        fund.mean_reversion_per_year,
                        fund.vol_per_year,
                        fund.shock_correlation,
                        "  overrides[{}]".format(overrides) if overrides else "",
                    )
                )
        lines.append("")
        lines.append(
            "systemic jump: lambda={:g}/y mean_log={:g} sd_log={:g}".format(
                self.systemic_jumps.intensity_per_year,
                self.systemic_jumps.mean_log_size,
                self.systemic_jumps.stdev_log_size,
            )
        )
        lines.append("")
        lines.append("regimes:")
        stationary = self.regime_switching.stationary(self.dt)
        for regime, duration, pi in zip(
            self.regime_switching.regimes,
            self.regime_switching.mean_duration_years,
            stationary,
        ):
            lines.append(
                "  {}: vol x{:g} jump-intensity x{:g} mean_duration={:g}y "
                "({:.1f}d) stationary_share={:.3f}{}".format(
                    regime.name,
                    regime.vol_multiplier,
                    regime.jump_intensity_multiplier,
                    duration,
                    duration * 365.0,
                    pi,
                    "  [correlation override]" if regime.correlation_override is not None else "",
                )
            )
        lines.append(
            "  initial regime: {}".format(
                self.regime_switching.initial_regime or "stationary draw"
            )
        )
        lines.append("")
        lines.append("base correlation:")
        for name, row in zip(self.asset_names, np.asarray(self.correlation)):
            lines.append(
                "  {:<6}".format(name) + " ".join("{: .3f}".format(v) for v in row)
            )
        for regime in self.regime_switching.regimes:
            if regime.correlation_override is None:
                continue
            lines.append("correlation in regime {!r}:".format(regime.name))
            for name, row in zip(self.asset_names, np.asarray(regime.correlation_override)):
                lines.append(
                    "  {:<6}".format(name) + " ".join("{: .3f}".format(v) for v in row)
                )
        return "\n".join(lines)


def correlation_from_offdiagonals(
    n_assets: int, pairs: Optional[Mapping[Tuple[int, int], float]] = None, uniform: float = 0.0
) -> np.ndarray:
    """Build a correlation matrix from a uniform level plus named exceptions.

    ``correlation_from_offdiagonals(3, uniform=0.8)`` is the equicorrelated
    matrix; ``pairs={(0, 2): 0.55}`` overrides one pair symmetrically. Written
    out this way, a scenario's correlation assumptions are one readable line
    instead of a literal matrix nobody proofreads.
    """
    matrix = np.full((n_assets, n_assets), float(uniform))
    np.fill_diagonal(matrix, 1.0)
    for (i, j), value in (pairs or {}).items():
        if i == j:
            raise ValueError("cannot override the diagonal at index {}".format(i))
        matrix[i, j] = matrix[j, i] = float(value)
    return matrix


def equal_weights(n_assets: int) -> np.ndarray:
    """Long-only equal weights — the neutral book CVaR comparisons default to."""
    return np.full(n_assets, 1.0 / float(n_assets))


def uniform_correlation(n_assets: int, level: float) -> np.ndarray:
    """Equicorrelated matrix, the usual shorthand for 'correlations went to one'."""
    return correlation_from_offdiagonals(n_assets, uniform=level)
