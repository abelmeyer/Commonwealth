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
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

import pandas as pd

from . import metrics as M
from .features import funding_stress, growth_proxy, liquidity_proxy, realized_vol
from .timeseries import validate_pit_frame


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

    def conditions(self) -> Tuple[_Condition, ...]:
        """Priority order = tie-break order: risk regimes before growth regimes."""
        return (
            _Condition(M.REGIME_VOL_SPIKE, M.REALIZED_VOL, self.vol_threshold, self.vol_scale, ">="),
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
    ) -> RegimeReading:
        """Label the regime as of ``eval_ts`` using only ``known_ts <= eval_ts`` data.

        ``price``, ``funding``, ``volume`` are PIT frames (see
        ``observatory.timeseries``): price feeds realized vol and the growth
        proxy, funding feeds funding stress, volume feeds the liquidity
        proxy. Each is validated independently so a leak in one series
        cannot be masked by clean data in another.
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
            closest_score = max(s for _, _, s in scored)  # <= 0.0 since nothing tripped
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
