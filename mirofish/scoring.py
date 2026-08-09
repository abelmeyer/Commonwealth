"""Proper scoring rules and the paired comparisons that make them mean something.

Two scoring rules, both strictly proper — a forecaster minimises its expected
score only by reporting what it actually believes:

* **Brier score**, ``(p - y)²``. Bounded in [0, 1], reads as a mean squared
  error on probabilities, and is the one to quote to a human.
* **Log loss**, ``-(y·ln p + (1-y)·ln(1-p))``. Unbounded, and that is the
  point: it punishes confident wrongness in a way Brier does not. A forecast
  of 0.01 that comes in YES costs 0.98 in Brier and 4.6 in log loss.

Lower is better for both.

**A score alone says nothing.** A Brier of 0.18 is excellent on coin-flip
events and dreadful on events the market prices at 0.95. So every score here
exists to be differenced against a benchmark, and the difference exists to be
tested. :func:`paired_comparison` is where the honesty is: it reports the mean
per-forecast advantage, a bootstrap interval around it, and a p-value — so
"MiroFish beat the market" has to survive being a claim about a sample rather
than a claim about a mean.

**What these tests assume, and where D3 breaks it.** The paired test treats
forecasts as independent draws. D3 forecasts are not: several contracts settle
off the same CPI print, and re-forecasting one event correlates with itself.
Correlated observations make the standard error too small and the p-value too
kind. So :class:`PairedComparison` carries ``n_independent_events`` alongside
``n``, and :mod:`mirofish.report` refuses to call anything a win on a sample
whose event count is below :data:`MIN_EVENTS_FOR_INFERENCE`. Under-powered is
the normal state of a young forecast record, and the report is built to say so
rather than to find something.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist
from typing import Optional, Sequence, Tuple

import numpy as np

#: Log loss is infinite at a confident-and-wrong extreme. Probabilities are
#: clipped into [eps, 1-eps] so one such forecast does not swallow the whole
#: aggregate — but the clipping is COUNTED and reported, never absorbed: a
#: record full of clipped forecasts is a record of a model claiming certainty.
LOG_LOSS_EPS = 1e-6

#: Below this many distinct resolved events, no comparison is called a win.
#: Not a statistical threshold so much as an honesty one — with a handful of
#: forecasts, "beat the market" is a coin flip wearing a p-value.
MIN_EVENTS_FOR_INFERENCE = 30

#: Fixed so a report is reproducible byte-for-byte. A seed chosen per run is a
#: seed that can be chosen again until the interval looks better.
BOOTSTRAP_SEED = 20260809
BOOTSTRAP_RESAMPLES = 10_000

_NORM = NormalDist()


def brier_score(probability: float, outcome: int) -> float:
    """``(p - y)²`` for one binary forecast. Lower is better; range [0, 1]."""
    _check(probability, outcome)
    return float((probability - outcome) ** 2)


def log_loss(probability: float, outcome: int, eps: float = LOG_LOSS_EPS) -> float:
    """``-(y·ln p + (1-y)·ln(1-p))``, with ``p`` clipped into ``[eps, 1-eps]``."""
    _check(probability, outcome)
    p = min(max(probability, eps), 1.0 - eps)
    return float(-(math.log(p) if outcome == 1 else math.log(1.0 - p)))


def was_clipped(probability: float, eps: float = LOG_LOSS_EPS) -> bool:
    """True when log loss had to clip this forecast — i.e. it claimed certainty."""
    return probability < eps or probability > 1.0 - eps


def skill_score(score: float, benchmark_score: float) -> Optional[float]:
    """``1 - score/benchmark``: the fraction of the benchmark's error removed.

    Positive means better than the benchmark, 0 means indistinguishable, and
    negative means worse — with no lower bound, so a badly wrong forecaster
    can score -3 against a market that was nearly right.

    Returns ``None``, not 0.0 and not ``inf``, when the benchmark scored
    exactly 0. A perfect benchmark leaves no error to remove, so "what fraction
    did we remove" has no answer, and inventing one would put a number in the
    report that means nothing.
    """
    if benchmark_score == 0:
        return None
    return float(1.0 - score / benchmark_score)


def _check(probability: float, outcome: int) -> None:
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"probability must be in [0, 1], got {probability}")
    if outcome not in (0, 1):
        raise ValueError(f"outcome must be the indicator 0 or 1, got {outcome!r}")


@dataclass(frozen=True)
class PairedComparison:
    """Forecast vs one benchmark, per-forecast differences tested as a sample.

    ``mean_advantage`` is ``mean(benchmark_score - forecast_score)``, so a
    POSITIVE number means the forecast was better (both rules are
    lower-is-better). Every other field describes how much of that number
    survives being treated as a sample statistic.
    """

    n: int
    n_independent_events: int
    mean_forecast_score: float
    mean_benchmark_score: float
    mean_advantage: float
    std_error: float
    z: float
    p_value: float
    ci_low: float
    ci_high: float
    skill: Optional[float]

    @property
    def underpowered(self) -> bool:
        """True when there are too few distinct events to claim anything."""
        return self.n_independent_events < MIN_EVENTS_FOR_INFERENCE

    @property
    def beats_benchmark(self) -> bool:
        """Positive advantage, a bootstrap interval clear of zero, AND enough events.

        All three, deliberately. Any one of them alone is how a forecasting
        record talks itself into a result it does not have.
        """
        return (
            not self.underpowered
            and self.mean_advantage > 0
            and self.ci_low > 0
        )

    def to_dict(self) -> "dict":
        return {
            "n": self.n,
            "n_independent_events": self.n_independent_events,
            "mean_forecast_score": self.mean_forecast_score,
            "mean_benchmark_score": self.mean_benchmark_score,
            "mean_advantage": self.mean_advantage,
            "std_error": self.std_error,
            "z": self.z,
            "p_value": self.p_value,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "skill": self.skill,
            "underpowered": self.underpowered,
            "beats_benchmark": self.beats_benchmark,
        }


def paired_comparison(
    forecast_scores: Sequence[float],
    benchmark_scores: Sequence[float],
    n_independent_events: Optional[int] = None,
    confidence: float = 0.95,
) -> PairedComparison:
    """Test the per-forecast advantage of a forecast set over a benchmark set.

    Paired by construction: score ``i`` of each sequence is the same event, so
    the difference removes the event's intrinsic difficulty. That is what makes
    a Brier of 0.18 comparable across an easy event and a hard one.

    Two inferential statements are produced, because they fail differently:

    * a **normal-approximation z and p-value**, which is the familiar number
      and is unreliable at small n and on the skewed differences that a couple
      of confidently-wrong forecasts produce;
    * a **percentile bootstrap interval** (seeded, so it reproduces), which
      makes no distributional assumption and is what
      :attr:`PairedComparison.beats_benchmark` actually reads.

    An empty sample is not an error and not a win: it returns zeros with a
    p-value of 1.0 and an interval containing zero.
    """
    forecast = np.asarray(forecast_scores, dtype=float)
    benchmark = np.asarray(benchmark_scores, dtype=float)
    if forecast.shape != benchmark.shape:
        raise ValueError(
            f"paired comparison needs one benchmark score per forecast score; "
            f"got {forecast.shape} and {benchmark.shape}"
        )
    n = int(forecast.size)
    events = int(n_independent_events if n_independent_events is not None else n)

    if n == 0:
        return PairedComparison(
            n=0, n_independent_events=0, mean_forecast_score=0.0, mean_benchmark_score=0.0,
            mean_advantage=0.0, std_error=0.0, z=0.0, p_value=1.0,
            ci_low=0.0, ci_high=0.0, skill=None,
        )

    diffs = benchmark - forecast
    mean_advantage = float(diffs.mean())
    mean_forecast = float(forecast.mean())
    mean_benchmark = float(benchmark.mean())

    if n > 1:
        std_error = float(diffs.std(ddof=1) / math.sqrt(n))
    else:
        std_error = 0.0

    if std_error > 0:
        z = mean_advantage / std_error
        p_value = float(2.0 * (1.0 - _NORM.cdf(abs(z))))
    else:
        # Zero spread: either one observation, or every difference identical.
        # Neither is evidence, so the p-value is 1 unless the sample is
        # degenerate-and-nonzero, which is still not evidence at n=1.
        z = 0.0
        p_value = 1.0

    ci_low, ci_high = _bootstrap_interval(diffs, confidence)

    return PairedComparison(
        n=n,
        n_independent_events=events,
        mean_forecast_score=mean_forecast,
        mean_benchmark_score=mean_benchmark,
        mean_advantage=mean_advantage,
        std_error=std_error,
        z=float(z),
        p_value=p_value,
        ci_low=ci_low,
        ci_high=ci_high,
        skill=skill_score(mean_forecast, mean_benchmark),
    )


def _bootstrap_interval(diffs: "np.ndarray", confidence: float) -> Tuple[float, float]:
    """Seeded percentile bootstrap on the mean paired difference.

    At n = 1 there is nothing to resample: every resample is the same value, so
    the interval would be a zero-width band around it and would read as
    certainty. It returns an interval spanning zero instead.
    """
    n = diffs.size
    if n < 2:
        value = float(diffs[0]) if n else 0.0
        return (min(0.0, value), max(0.0, value))
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    picks = rng.integers(0, n, size=(BOOTSTRAP_RESAMPLES, n))
    means = diffs[picks].mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    low, high = np.quantile(means, [alpha, 1.0 - alpha])
    return (float(low), float(high))


@dataclass(frozen=True)
class CalibrationBin:
    """One reliability bin: what was promised against what happened."""

    lower: float
    upper: float
    n: int
    mean_forecast: float
    observed_frequency: float

    @property
    def gap(self) -> float:
        return self.mean_forecast - self.observed_frequency


@dataclass(frozen=True)
class Calibration:
    """The reliability table plus its one-number summary (SPEC §8: calibration tracked).

    Calibration is not skill: a forecaster that says 0.5 to everything on a set
    of events that resolve half the time is perfectly calibrated and completely
    useless. It is reported next to the Brier decomposition, never instead of
    it.
    """

    bins: Tuple[CalibrationBin, ...]
    expected_calibration_error: float

    def to_dict(self) -> "dict":
        return {
            "expected_calibration_error": self.expected_calibration_error,
            "bins": [
                {
                    "lower": b.lower, "upper": b.upper, "n": b.n,
                    "mean_forecast": b.mean_forecast,
                    "observed_frequency": b.observed_frequency,
                    "gap": b.gap,
                }
                for b in self.bins
            ],
        }


def calibration(
    probabilities: Sequence[float],
    outcomes: Sequence[int],
    n_bins: int = 10,
) -> Calibration:
    """Bin forecasts by stated probability and compare to observed frequency.

    Empty bins are dropped rather than reported as 0/0 — an empty bin is an
    absence of evidence, and a reliability plot that draws it at zero invents
    a miscalibration that was never observed.
    """
    probs = np.asarray(probabilities, dtype=float)
    ys = np.asarray(outcomes, dtype=float)
    if probs.shape != ys.shape:
        raise ValueError("calibration needs one outcome per probability")
    if n_bins < 1:
        raise ValueError("n_bins must be at least 1")
    if probs.size == 0:
        return Calibration(bins=(), expected_calibration_error=0.0)

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    # right-closed bins so a forecast of exactly 1.0 lands in the top bin.
    index = np.clip(np.searchsorted(edges, probs, side="left") - 1, 0, n_bins - 1)

    bins = []
    weighted_gap = 0.0
    for b in range(n_bins):
        mask = index == b
        count = int(mask.sum())
        if count == 0:
            continue
        mean_p = float(probs[mask].mean())
        freq = float(ys[mask].mean())
        bins.append(
            CalibrationBin(
                lower=float(edges[b]), upper=float(edges[b + 1]), n=count,
                mean_forecast=mean_p, observed_frequency=freq,
            )
        )
        weighted_gap += count * abs(mean_p - freq)

    return Calibration(
        bins=tuple(bins),
        expected_calibration_error=float(weighted_gap / probs.size),
    )
