"""Target moments in closed form, and honest error bars on the measured ones.

A stress generator that cannot state what it is *supposed* to produce is
untestable, and an untestable generator is a random number source with a
narrative. This module closes that gap from both ends:

* :func:`theoretical_moments` — the mean, variance, skewness and excess
  kurtosis of a one-step log return, **derived from the parameters**, exactly,
  with no simulation involved;
* :func:`empirical_moments` — the same four statistics measured on generated
  paths;
* :func:`batch_standard_errors` — the Monte-Carlo standard error of those
  measurements, so "close enough" is a number rather than a feeling.

**How the closed form works.** Over one step the log return is a sum of three
independent pieces: a Gaussian, an idiosyncratic compound Poisson, and a
market-wide compound Poisson. Cumulants of independent sums *add*, and a
compound Poisson has the clean cumulants ``κ_n = λΔt·E[Y^n]`` — so within a
regime the cumulants are one line each. Converting cumulants to raw moments and
mixing the regimes by their stationary probabilities gives the marginal
moments. (Mixing raw moments is right and mixing central moments is wrong: each
regime has a different mean, and the spread *between* regime means is itself
part of the variance — that between-regime term is exactly the fat tail that
vol-regime switching is there to create.)

Serial dependence — a persistent regime — does not enter: it changes the joint
distribution of the sequence, not the marginal distribution of a single step,
which is what these moments describe.

**Why batch means for the error bars.** The obvious asymptotic formulas (SE of
a variance, of a skewness) assume i.i.d. draws, and steps within a path are not
i.i.d.: the regime chain is persistent, so a path that spends a long stretch in
the stress regime has an inflated sample variance in a correlated way. Whole
*paths*, however, are i.i.d. by construction (:func:`stress.paths.generate_paths`
draws every element independently). So we compute the statistic on each of B
disjoint batches of paths and take ``SE = std(batch statistics, ddof=1)/√B``.
The dependence lives entirely inside a batch, where it is harmless, and the CLT
applies across batches. Caveat, stated because it bounds what these bars mean:
batch estimates of skewness and kurtosis are finite-sample biased, so the bars
are honest to a few percent, not to the last digit — with the batch sizes used
in the tests the bias is far below the tolerance band.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import numpy as np

from stress.params import StressSpec


@dataclass(frozen=True)
class Moments:
    """Mean, variance, skewness and excess kurtosis of a one-step log return."""

    mean: float
    variance: float
    skewness: float
    excess_kurtosis: float

    @property
    def stdev(self) -> float:
        return float(np.sqrt(self.variance))

    def as_tuple(self) -> Tuple[float, float, float, float]:
        return (self.mean, self.variance, self.skewness, self.excess_kurtosis)

    def annualized_vol(self, steps_per_year: float) -> float:
        """Vol scaled to annual units — the number a human recognizes."""
        return float(np.sqrt(self.variance * steps_per_year))


def _raw_moments_from_cumulants(k1: float, k2: float, k3: float, k4: float) -> Tuple[float, float, float, float]:
    """Standard cumulant → raw-moment conversion for orders 1..4."""
    m1 = k1
    m2 = k2 + k1 ** 2
    m3 = k3 + 3.0 * k2 * k1 + k1 ** 3
    m4 = k4 + 4.0 * k3 * k1 + 3.0 * k2 ** 2 + 6.0 * k2 * k1 ** 2 + k1 ** 4
    return m1, m2, m3, m4


def theoretical_moments(spec: StressSpec, asset: str) -> Moments:
    """Exact one-step log-return moments for ``asset`` under ``spec``.

    Computed under the chain's **stationary** regime distribution. A spec that
    pins ``initial_regime`` therefore matches these only after the chain has
    mixed; that is a property of the scenario, not an error here, and
    :func:`stress.params.RegimeSwitching.initial_distribution` is where the
    choice is made.

    Funding is excluded: these are price-return moments. Funding is a separate,
    mean-reverting series with its own targets — see
    :func:`theoretical_funding_mean`.
    """
    index = spec.index_of(asset)
    params = spec.assets[index]
    dt = spec.dt
    switching = spec.regime_switching
    stationary = switching.stationary(dt)

    idio = params.idiosyncratic_jumps
    systemic = spec.systemic_jumps
    beta = params.systemic_beta

    mixed = np.zeros(4)
    for regime, weight in zip(switching.regimes, stationary):
        sigma = params.vol_per_year * regime.vol_multiplier
        idio_rate = idio.intensity_per_year * regime.jump_intensity_multiplier * dt
        systemic_rate = systemic.intensity_per_year * regime.jump_intensity_multiplier * dt

        k1 = (params.drift_per_year - 0.5 * sigma ** 2) * dt
        k1 += idio_rate * idio.raw_moment(1) + systemic_rate * systemic.raw_moment(1, beta)
        if spec.compensate_jumps:
            k1 -= idio_rate * idio.compensator() + systemic_rate * systemic.compensator(beta)
        k2 = sigma ** 2 * dt + idio_rate * idio.raw_moment(2) + systemic_rate * systemic.raw_moment(2, beta)
        k3 = idio_rate * idio.raw_moment(3) + systemic_rate * systemic.raw_moment(3, beta)
        k4 = idio_rate * idio.raw_moment(4) + systemic_rate * systemic.raw_moment(4, beta)

        mixed += weight * np.array(_raw_moments_from_cumulants(k1, k2, k3, k4))

    return _moments_from_raw(mixed)


def _moments_from_raw(raw: np.ndarray) -> Moments:
    """Central moments, skewness and excess kurtosis from raw moments 1..4."""
    m1, m2, m3, m4 = (float(v) for v in raw)
    variance = m2 - m1 ** 2
    third = m3 - 3.0 * m1 * m2 + 2.0 * m1 ** 3
    fourth = m4 - 4.0 * m1 * m3 + 6.0 * (m1 ** 2) * m2 - 3.0 * m1 ** 4
    if variance <= 0.0:
        return Moments(m1, max(variance, 0.0), 0.0, 0.0)
    stdev = float(np.sqrt(variance))
    return Moments(
        mean=m1,
        variance=variance,
        skewness=float(third / stdev ** 3),
        excess_kurtosis=float(fourth / variance ** 2 - 3.0),
    )


def theoretical_funding_mean(spec: StressSpec, asset: str) -> float:
    """Stationary mean of the funding rate: the regime-weighted long-run level.

    Exact, and independent of κ and ξ. Taking expectations through
    ``f[t] = f[t-1] + κΔt(θ[s_t] − f[t-1]) + noise`` gives
    ``E[f] = (1−κΔt)E[f] + κΔt·Σ_s π_s θ_s``, so ``E[f] = Σ_s π_s θ_s`` — the
    mean does not care how fast the rate reverts, only where it reverts to.
    Because the generator starts the rate *at* that value by default, the mean
    is stationary from step 0 rather than after a burn-in; a spec that sets
    ``FundingParams.initial_rate`` explicitly, or pins its initial regime,
    converges to this instead of starting there.
    """
    params = spec.assets[spec.index_of(asset)].funding
    if params is None:
        return 0.0
    stationary = spec.regime_switching.stationary(spec.dt)
    levels = np.array(
        [params.long_run_rate_in(name) for name in spec.regime_switching.names]
    )
    return float(np.dot(stationary, levels))


def theoretical_funding_variance(spec: StressSpec, asset: str) -> float:
    """Stationary funding variance — **single-regime specs only**.

    For the AR(1) ``f[t] = (1−κΔt)f[t-1] + κΔt·θ + ξ√Δt·u`` the stationary
    variance is ``ξ²Δt / (1 − (1−κΔt)²)``. With switching regimes the
    long-run level itself moves and the variance picks up a between-regime
    term that depends on the chain's autocorrelation; rather than assert a
    formula this module cannot derive cleanly, this function refuses. The
    variance is also *not* stationary at step 0 (the generator starts the rate
    at a deterministic value), so measure it on the tail of a path — several
    reversion half-lives in.
    """
    if spec.regime_switching.n_regimes != 1:
        raise ValueError(
            "theoretical_funding_variance is derived for single-regime specs only; "
            "scenario {!r} has {} regimes".format(
                spec.name, spec.regime_switching.n_regimes
            )
        )
    params = spec.assets[spec.index_of(asset)].funding
    if params is None:
        return 0.0
    dt = spec.dt
    persistence = 1.0 - params.mean_reversion_per_year * dt
    denominator = 1.0 - persistence ** 2
    if denominator <= 0:
        raise ValueError(
            "kappa*dt >= 2 — the funding recursion is unstable at this step size"
        )
    return float(params.vol_per_year ** 2 * dt / denominator)


def empirical_moments(samples: np.ndarray) -> Moments:
    """Pooled sample moments of a flat or 2-D block of one-step returns.

    Uses the plain (biased, divide-by-n) central moments. Deliberate: those are
    the moments the closed form describes, and with the sample sizes used here
    the ``1/n`` versus ``1/(n-1)`` difference is orders of magnitude below the
    Monte-Carlo error bar.
    """
    flat = np.asarray(samples, dtype=float).ravel()
    if flat.size < 2:
        raise ValueError("need at least 2 samples")
    mean = float(flat.mean())
    centered = flat - mean
    variance = float((centered ** 2).mean())
    if variance <= 0.0:
        return Moments(mean, variance, 0.0, 0.0)
    stdev = np.sqrt(variance)
    return Moments(
        mean=mean,
        variance=variance,
        skewness=float((centered ** 3).mean() / stdev ** 3),
        excess_kurtosis=float((centered ** 4).mean() / variance ** 2 - 3.0),
    )


def batch_standard_errors(samples: np.ndarray, n_batches: int = 20) -> Moments:
    """Monte-Carlo standard errors of the four statistics, by batch means.

    ``samples`` is ``(n_paths, n_steps)`` for one asset. Paths are split into
    ``n_batches`` disjoint groups (paths are i.i.d., steps within a path are
    not), the statistic is computed within each group, and the SE of the
    pooled estimate is ``std(group estimates, ddof=1)/√B``.

    Returns a :class:`Moments` whose four fields are standard errors, not
    moments — the shape is reused so callers can compare field by field.
    """
    block = np.asarray(samples, dtype=float)
    if block.ndim != 2:
        raise ValueError("batch_standard_errors expects a (n_paths, n_steps) block")
    n_paths = block.shape[0]
    batches = int(n_batches)
    if batches < 2:
        raise ValueError("need at least 2 batches to estimate a standard error")
    if n_paths < batches:
        raise ValueError(
            "need at least as many paths ({}) as batches ({})".format(n_paths, batches)
        )
    # Contiguous groups; paths are exchangeable, so no shuffling is needed.
    edges = np.linspace(0, n_paths, batches + 1).astype(int)
    stats = np.array(
        [empirical_moments(block[edges[b] : edges[b + 1]]).as_tuple() for b in range(batches)]
    )
    errors = stats.std(axis=0, ddof=1) / np.sqrt(batches)
    return Moments(*(float(v) for v in errors))
