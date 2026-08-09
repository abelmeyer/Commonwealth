"""The Observatory: the macro/crypto-stress regime engine (SPEC §13).

Track Y's scope (docs/parallel-tracks.md): a SMALL, INTERPRETABLE model over
growth/liquidity proxies, realized-vol regime, and funding-stress measures,
emitting a discrete regime label + confidence with the exact feature values
and thresholds that produced it. No live data, no Kronos (D-028 gates that
later). Consumers are allocator tilts (SPEC §11) and Cryochamber revival
predicates (SPEC §9, ``lifecycle.predicates``) — both read the flat
metric-name readings this package documents in ``observatory.metrics`` and
emits via ``RegimeReading.readings()``.

Public surface:

* ``RegimeEngine.label(price=..., funding=..., volume=..., eval_ts=...)`` —
  the entry point. Inputs are PIT frames (``observatory.timeseries``).
* ``RegimeReading`` — one point-in-time label, with full evidence.
* ``EngineConfig`` — every threshold, overridable.
* ``observatory.metrics`` — the documented, append-only metric-name contract.
"""
from __future__ import annotations

from . import metrics
from .engine import EngineConfig, RegimeEngine, RegimeReading
from .timeseries import TwoTimestampViolation, validate_pit_frame

__all__ = [
    "EngineConfig",
    "RegimeEngine",
    "RegimeReading",
    "TwoTimestampViolation",
    "validate_pit_frame",
    "metrics",
]
