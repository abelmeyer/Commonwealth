"""Canonical Observatory metric names (SPEC §13, Track Y).

``lifecycle.predicates`` evaluates ``metric op value`` conditions against a
flat ``Mapping[str, float]`` of "readings" the caller assembles from
Cornucopia + Observatory (SPEC §7 ``cryo.revival_predicates``, SPEC §9 the
Warden). Every name below is that contract's Observatory half — a manifest
predicate is a bare string, so add a metric here, document it, and it is
safe to reference by name. **Never rename or remove an existing constant**;
that silently breaks any predicate already written against it. Add a new
one instead and leave the old value in place even if unused.

The allocator (SPEC §11 regime rotation) is the other consumer and reads
the same names.
"""
from __future__ import annotations

from typing import Mapping, Tuple

# --- feature readings, one per observatory.features function ---------------
REALIZED_VOL = "observatory.realized_vol"
"""Stdev of trailing log returns (observatory.features.realized_vol)."""

FUNDING_STRESS = "observatory.funding_stress"
"""Mean trailing funding rate (observatory.features.funding_stress)."""

LIQUIDITY_PROXY = "observatory.liquidity_proxy"
"""Z-score of recent vs. baseline volume (observatory.features.liquidity_proxy)."""

GROWTH_PROXY = "observatory.growth_proxy"
"""Trailing simple return of price (observatory.features.growth_proxy)."""

VOL_SURFACE_LEVEL = "observatory.vol_surface_level"
"""ATM implied vol of the front slice of a fitted surface
(observatory.vol_regime.vol_regime_features). NaN when no surface is
supplied to RegimeEngine.label."""

VOL_SURFACE_SKEW = "observatory.vol_surface_skew"
"""ATM d(implied vol)/d(log-forward-moneyness) of the front slice
(observatory.vol_regime.vol_regime_features). NaN when no surface is
supplied to RegimeEngine.label."""

VOL_SURFACE_TERM_SLOPE = "observatory.vol_surface_term_slope"
"""Back-slice ATM vol minus front-slice ATM vol (observatory.vol_regime
.vol_regime_features). NaN when no surface is supplied, or when the
supplied surface has only one maturity."""

# --- the regime verdict itself ---------------------------------------------
REGIME_CONFIDENCE = "observatory.regime_confidence"
"""Confidence in the current label, in [0, 1] (observatory.engine.RegimeReading)."""

REGIME_ID = "observatory.regime_id"
"""The current label encoded as its index into REGIME_LABELS (a float, since
predicates compare numbers, not strings)."""

# --- discrete regime labels, in engine tie-break / priority order ----------
REGIME_CALM = "calm"
REGIME_GROWTH_EXPANSION = "growth_expansion"
REGIME_GROWTH_CONTRACTION = "growth_contraction"
REGIME_LIQUIDITY_DRAIN = "liquidity_drain"
REGIME_FUNDING_INVERSION = "funding_inversion"
REGIME_VOL_SPIKE = "vol_spike"
REGIME_VOL_SURFACE_STRESS = "vol_surface_stress"
"""Elevated options-implied level, steepening skew, or term-structure
backwardation on a fitted, arbitrage-checked surface (observatory
.vol_regime). Appended after the original five labels -- see the
append-only note below; this does not change any existing REGIME_ID."""

REGIME_LABELS: Tuple[str, ...] = (
    REGIME_CALM,
    REGIME_GROWTH_EXPANSION,
    REGIME_GROWTH_CONTRACTION,
    REGIME_LIQUIDITY_DRAIN,
    REGIME_FUNDING_INVERSION,
    REGIME_VOL_SPIKE,
    REGIME_VOL_SURFACE_STRESS,
)
"""Append-only, same reason as the metric name constants: REGIME_ID is this
tuple's index, so reordering or removing an entry changes the meaning of
every previously-recorded regime_id reading."""

_LABEL_TO_ID: Mapping[str, int] = {label: i for i, label in enumerate(REGIME_LABELS)}


def label_to_id(label: str) -> int:
    """REGIME_LABELS index for ``label``; raises KeyError for an unknown label."""
    return _LABEL_TO_ID[label]


def id_to_label(regime_id: int) -> str:
    """Inverse of ``label_to_id``; raises IndexError for an out-of-range id."""
    return REGIME_LABELS[regime_id]
