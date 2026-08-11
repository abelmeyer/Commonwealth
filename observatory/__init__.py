"""The Observatory: the macro/crypto-stress regime engine (SPEC §13).

Track Y's scope (docs/parallel-tracks.md): a SMALL, INTERPRETABLE model over
growth/liquidity proxies, realized-vol regime, and funding-stress measures,
emitting a discrete regime label + confidence with the exact feature values
and thresholds that produced it. No live data, no Kronos (D-028 gates that
later). Consumers are allocator tilts (SPEC §11) and Cryochamber revival
predicates (SPEC §9, ``lifecycle.predicates``) — both read the flat
metric-name readings this package documents in ``observatory.metrics`` and
emits via ``RegimeReading.readings()``.

Track AR added an optional fourth input: a fitted ``options_lab`` vol
surface's level/skew/term slope (``observatory.vol_regime``), on the same
interpretable footing as the original four features. Still no Kronos.

The engine itself is stateless, so its readings are persisted separately:
``observatory.regime_journal.RegimeJournal`` is the append-only, hash-chained
regime series (``observatory.regime_records.RegimeRecord``), carrying the
full per-feature evidence and BOTH timestamps — ``as_of`` (the period the
reading is about) and ``known_ts`` (when the system came to believe it). An
empty series reads as "no history yet"; it never reads as a regime.

Track BC added the quarterly top-down memo generator (SPEC §13,
``observatory.memo_generator`` / ``observatory.memo_render`` /
``observatory.memo_records``): a deterministic, LLM-free Markdown renderer
over regime history, allocator tilt *proposals*, Bursar spend, and
Cryochamber predicate proximity. See ``observatory.memo_generator
.generate_memo``.

Public surface:

* ``RegimeEngine.label(price=..., funding=..., volume=..., eval_ts=...,
  vol_surface=...)`` — the entry point. ``price``/``funding``/``volume`` are
  PIT frames (``observatory.timeseries``); ``vol_surface`` is an optional
  fitted ``options_lab.vol_surface.SurfaceFit``.
* ``RegimeReading`` — one point-in-time label, with full evidence.
* ``EngineConfig`` — every threshold, overridable.
* ``observatory.metrics`` — the documented, append-only metric-name contract.
* ``observatory.vol_regime`` — the vol-surface feature extraction
  ``RegimeEngine.label`` calls when given a surface.
* ``observatory.memo_generator.generate_memo`` — the quarterly memo.
* ``observatory.regime_journal.RegimeJournal`` — the persisted regime series.
"""
from __future__ import annotations

from . import metrics
from .engine import EngineConfig, RegimeEngine, RegimeReading
from .errors import (
    BackdatedRegimeReading,
    ObservatoryError,
    RegimeJournalError,
    RegimeReadingRevision,
    RegimeRecordError,
)
from .memo_generator import generate_memo, quarter_label, spend_from_ledger, write_memo
from .memo_records import (
    NEAR_TRIPPING_THRESHOLD,
    PredicateGauge,
    TiltProposal,
    predicate_gauges,
    tilt_proposal_from_allocation,
)
from .regime_journal import (
    DEFAULT_JOURNAL_PATH,
    EMPTY,
    LIVE,
    UNAVAILABLE,
    HistoryStatus,
    RegimeJournal,
)
from .regime_records import REGIME_READING_KIND, RegimeRecord
from .timeseries import TwoTimestampViolation, validate_pit_frame
from .vol_regime import VolRegimeFeatures, vol_regime_features

__all__ = [
    "EngineConfig",
    "RegimeEngine",
    "RegimeReading",
    "TwoTimestampViolation",
    "validate_pit_frame",
    "VolRegimeFeatures",
    "vol_regime_features",
    "metrics",
    # Track BC: the quarterly memo
    "generate_memo",
    "quarter_label",
    "spend_from_ledger",
    "write_memo",
    "TiltProposal",
    "tilt_proposal_from_allocation",
    "PredicateGauge",
    "predicate_gauges",
    "NEAR_TRIPPING_THRESHOLD",
    # the persisted, append-only regime series
    "RegimeJournal",
    "RegimeRecord",
    "HistoryStatus",
    "DEFAULT_JOURNAL_PATH",
    "REGIME_READING_KIND",
    "LIVE",
    "EMPTY",
    "UNAVAILABLE",
    "ObservatoryError",
    "RegimeRecordError",
    "RegimeJournalError",
    "RegimeReadingRevision",
    "BackdatedRegimeReading",
]
