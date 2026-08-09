"""The Observatory regime engine (SPEC §13, Track Y).

A SMALL, INTERPRETABLE model: a fixed set of named features (see
``observatory.features``), each compared to a documented threshold, with a
deterministic priority order for tie-breaking. There is no fitted or
learned component — every label ships with the exact feature values and
thresholds that produced it (``RegimeReading.features`` /
``.thresholds`` / ``.explanation``), per SPEC's "no black box" requirement.

Consumers (allocator tilts, ``lifecycle.predicates``) read the metric names
in ``observatory.metrics`` via ``RegimeReading.readings()``; nothing in this
module talks to them directly, keeping this package's only public surface
the engine + the metric-name contract.

**How a label is chosen:** each condition below produces a signed score in
``[-1, 1]`` via ``_Condition.score`` — 0 at the threshold, growing toward 1
the further a feature moves into "tripped" territory, and negative (toward
-1) the further it sits on the safe side. A feature that is NaN (not enough
history yet) scores exactly 0.0: neutral, never able to trip a condition on
its own, and never inflating confidence in "calm" either. If any condition's
score is positive, the single highest-scoring one wins (ties broken by the
fixed priority order in ``EngineConfig.conditions``: risk regimes before
growth regimes) and its score becomes the label's confidence. If nothing
trips, the label is ``calm`` with confidence equal to how far the
*closest-to-tripping* condition sits from its threshold — near a threshold
but not over it reads as low-confidence calm, not high-confidence calm.

**The vol-surface conditions are the one exception to "NaN never inflates
calm confidence."** They read ``observatory.vol_regime`` features, which
exist only when a caller passes ``vol_surface=...`` to ``label()`` — the
overwhelming majority of callers today do not, since options_lab is a
separate, newer input. Docking every one of those callers' calm confidence
for a feature category they never intended to use would be a regression,
not honesty, so ``label()`` excludes the three vol-surface conditions from
the closest-to-tripping computation specifically when no surface was
supplied. A surface that WAS supplied but genuinely lacks enough term
structure (a single-maturity fit, so ``term_slope`` is NaN) still
participates normally — that NaN is a real data gap, not an unused feature
category, and dampens calm confidence exactly as every other NaN here does.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

import pandas as pd

from options_lab.vol_surface import SurfaceFit

from . import metrics as M
from .features import funding_stress, growth_proxy, liquidity_proxy, realized_vol
from .timeseries import validate_pit_frame
from .vol_regime import vol_regime_features

# Metrics that only exist when a caller passes a fitted surface. Excluded
# from the calm-confidence "how close did the nearest condition come"
# computation whenever no surface was supplied (see label()) so that callers
# who never wire options_lab -- the overwhelming majority today -- see the
# same calm confidence as before this feature existed. A surface that WAS
# supplied but produced a genuine NaN (e.g. term_slope on a single-maturity
# surface) still participates normally, same as any other insufficient-data
# NaN elsewhere in this engine.
_VOL_SURFACE_METRICS = frozenset(
    {M.VOL_SURFACE_LEVEL, M.VOL_SURFACE_SKEW, M.VOL_SURFACE_TERM_SLOPE}
)


@dataclass(frozen=True)
class _Condition:
    label: str
    metric: str
    threshold: float
    scale: float
    direction: str  # ">=" trips when the feature rises past threshold; "<=" when it falls past it.

    def __post_init__(self) -> None:
        if self.direction not in (">=", "<="):
            raise ValueError(f"direction must be '>=' or '<=', got {self.direction!r}")
        if self.scale <= 0:
            raise ValueError(f"scale must be > 0, got {self.scale}")

    def score(self, value: float) -> float:
        """Signed trip strength in [-1, 1]; 0 at the threshold, >0 once tripped.

        NaN (insufficient history) scores exactly 0.0 — see module docstring.
        """
        if pd.isna(value):
            return 0.0
        raw = (value - self.threshold) / self.scale if self.direction == ">=" \
            else (self.threshold - value) / self.scale
        return max(-1.0, min(1.0, raw))


@dataclass(frozen=True)
class EngineConfig:
    """All window lengths and thresholds the engine uses.

    Grouped per feature as ``(window(s), threshold, scale)``. ``scale`` sets
    how far past ``threshold`` a feature must move before its condition's
    confidence saturates at 1.0. Defaults are placeholders pending real
    calibration against recorded data (no live data yet, per this track's
    scope) — override via ``EngineConfig(...)`` rather than editing these.
    """

    vol_window: pd.Timedelta = pd.Timedelta(hours=1)
    vol_threshold: float = 0.05
    vol_scale: float = 0.05

    funding_window: pd.Timedelta = pd.Timedelta(hours=8)
    funding_invert_threshold: float = -0.0005
    funding_invert_scale: float = 0.0010

    liquidity_short_window: pd.Timedelta = pd.Timedelta(hours=1)
    liquidity_baseline_window: pd.Timedelta = pd.Timedelta(hours=24)
    liquidity_drain_threshold: float = -1.5
    liquidity_drain_scale: float = 1.5

    growth_window: pd.Timedelta = pd.Timedelta(hours=24)
    growth_expansion_threshold: float = 0.05
    growth_contraction_threshold: float = -0.05
    growth_scale: float = 0.05

    # Vol-surface thresholds (observatory.vol_regime). Same placeholder status
    # as every other threshold in this class -- pending calibration against
    # recorded options data, which does not exist yet. Rough starting points
    # only: crypto ATM IV commonly runs 40-90% annualized, so a level north of
    # 100% is a plausible "elevated" read; +-0.5 vol-per-log-moneyness is a
    # steep but not extreme 25-delta-style skew; 3 vol points of backwardation
    # between the front and back fitted maturities is a modest inversion.
    vol_surface_level_threshold: float = 1.00
    vol_surface_level_scale: float = 0.50
    vol_surface_skew_threshold: float = -0.50
    vol_surface_skew_scale: float = 0.50
    vol_surface_term_slope_threshold: float = -0.03
    vol_surface_term_slope_scale: float = 0.05

    def conditions(self) -> Tuple[_Condition, ...]:
        """Priority order = tie-break order: risk regimes before growth regimes.

        The three vol-surface conditions share ``REGIME_VOL_SURFACE_STRESS``
        as their label but each reads a distinct metric with its own
        threshold -- an elevated options-implied level, a steepening skew,
        and a backwardated term structure are three independent ways the
        options market can be pricing stress, and any one of them winning is
        enough to earn the label; ``RegimeReading.explanation`` names
        whichever one actually tripped.
        """
        return (
            _Condition(M.REGIME_VOL_SPIKE, M.REALIZED_VOL, self.vol_threshold, self.vol_scale, ">="),
            _Condition(M.REGIME_VOL_SURFACE_STRESS, M.VOL_SURFACE_LEVEL, self.vol_surface_level_threshold,
                       self.vol_surface_level_scale, ">="),
            _Condition(M.REGIME_VOL_SURFACE_STRESS, M.VOL_SURFACE_SKEW, self.vol_surface_skew_threshold,
                       self.vol_surface_skew_scale, "<="),
            _Condition(M.REGIME_VOL_SURFACE_STRESS, M.VOL_SURFACE_TERM_SLOPE,
                       self.vol_surface_term_slope_threshold, self.vol_surface_term_slope_scale, "<="),
            _Condition(M.REGIME_FUNDING_INVERSION, M.FUNDING_STRESS, self.funding_invert_threshold,
                       self.funding_invert_scale, "<="),
            _Condition(M.REGIME_LIQUIDITY_DRAIN, M.LIQUIDITY_PROXY, self.liquidity_drain_threshold,
                       self.liquidity_drain_scale, "<="),
            _Condition(M.REGIME_GROWTH_CONTRACTION, M.GROWTH_PROXY, self.growth_contraction_threshold,
                       self.growth_scale, "<="),
            _Condition(M.REGIME_GROWTH_EXPANSION, M.GROWTH_PROXY, self.growth_expansion_threshold,
                       self.growth_scale, ">="),
        )


@dataclass(frozen=True)
class RegimeReading:
    """One point-in-time regime label — the engine's full output.

    ``features``/``thresholds`` cover every feature the engine computed,
    keyed by the metric names in ``observatory.metrics`` — not just the
    winning one. That full evidence, not just the verdict, is what SPEC §13
    means by "interpretable."
    """

    as_of: pd.Timestamp
    label: str
    confidence: float
    features: Mapping[str, float]
    thresholds: Mapping[str, float]
    explanation: str

    def readings(self) -> Dict[str, float]:
        """Flat metric_name -> float: the contract lifecycle.predicates reads."""
        out: Dict[str, float] = dict(self.features)
        out[M.REGIME_CONFIDENCE] = self.confidence
        out[M.REGIME_ID] = float(M.label_to_id(self.label))
        return out


class RegimeEngine:
    """Stateless: pass fresh PIT frames and an as-of time to every call."""

    def __init__(self, config: Optional[EngineConfig] = None) -> None:
        self._config = config or EngineConfig()

    def label(
        self,
        *,
        price: pd.DataFrame,
        funding: pd.DataFrame,
        volume: pd.DataFrame,
        eval_ts: pd.Timestamp,
        vol_surface: Optional[SurfaceFit] = None,
    ) -> RegimeReading:
        """Label the regime as of ``eval_ts`` using only ``known_ts <= eval_ts`` data.

        ``price``, ``funding``, ``volume`` are PIT frames (see
        ``observatory.timeseries``): price feeds realized vol and the growth
        proxy, funding feeds funding stress, volume feeds the liquidity
        proxy. Each is validated independently so a leak in one series
        cannot be masked by clean data in another.

        ``vol_surface`` is an optional fitted surface (``options_lab
        .vol_surface.fit_svi_surface``); when supplied its level/skew/term
        slope (``observatory.vol_regime``) become three more features on the
        same footing as the four above. Omitted, they read as NaN and cannot
        trip a condition, same as any other feature this engine has not been
        given enough data to compute -- and (unlike a genuine data gap) they
        are also excluded from the calm-confidence "how close did we come"
        computation, so a caller that never wires options_lab sees exactly
        the calm confidence it saw before this parameter existed. A
        ``vol_surface`` flagged arbitrageable by its own fit is refused, not
        silently consumed: ``observatory.vol_regime.vol_regime_features``
        raises ``options_lab.arbitrage.ArbitrageError`` and this method does
        not catch it.
        """
        if eval_ts.tzinfo is None:
            raise ValueError("eval_ts must be tz-aware (UTC)")
        price = validate_pit_frame(price, name="price")
        funding = validate_pit_frame(funding, name="funding")
        volume = validate_pit_frame(volume, name="volume")

        cfg = self._config
        feature_values = {
            M.REALIZED_VOL: realized_vol(price, eval_ts, cfg.vol_window),
            M.FUNDING_STRESS: funding_stress(funding, eval_ts, cfg.funding_window),
            M.LIQUIDITY_PROXY: liquidity_proxy(
                volume, eval_ts,
                short_window=cfg.liquidity_short_window,
                baseline_window=cfg.liquidity_baseline_window,
            ),
            M.GROWTH_PROXY: growth_proxy(price, eval_ts, cfg.growth_window),
        }
        if vol_surface is not None:
            surface_features = vol_regime_features(vol_surface)
            feature_values[M.VOL_SURFACE_LEVEL] = surface_features.level
            feature_values[M.VOL_SURFACE_SKEW] = surface_features.skew
            feature_values[M.VOL_SURFACE_TERM_SLOPE] = surface_features.term_slope
        else:
            feature_values[M.VOL_SURFACE_LEVEL] = float("nan")
            feature_values[M.VOL_SURFACE_SKEW] = float("nan")
            feature_values[M.VOL_SURFACE_TERM_SLOPE] = float("nan")

        conditions = cfg.conditions()
        thresholds = {c.metric: c.threshold for c in conditions}
        scored = [(i, c, c.score(feature_values[c.metric])) for i, c in enumerate(conditions)]
        tripped = [(i, c, s) for i, c, s in scored if s > 0.0]

        if tripped:
            _, winner, winner_score = max(tripped, key=lambda t: (t[2], -t[0]))
            label = winner.label
            confidence = winner_score
            value = feature_values[winner.metric]
            explanation = (
                f"{label}: {winner.metric}={value:.6g} {winner.direction} "
                f"{winner.threshold:.6g} (confidence={confidence:.3f})"
            )
        else:
            closest_candidates = [
                s for _, c, s in scored
                if vol_surface is not None or c.metric not in _VOL_SURFACE_METRICS
            ]
            closest_score = max(closest_candidates)  # <= 0.0 since nothing tripped
            label = M.REGIME_CALM
            confidence = max(0.0, min(1.0, -closest_score))
            explanation = f"calm: no condition tripped (confidence={confidence:.3f})"

        return RegimeReading(
            as_of=eval_ts,
            label=label,
            confidence=float(confidence),
            features=dict(feature_values),
            thresholds=thresholds,
            explanation=explanation,
        )
