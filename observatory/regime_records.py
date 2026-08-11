"""One persisted regime reading — the atom of the Observatory's regime series.

``observatory.engine.RegimeEngine`` is stateless: it labels a moment and
returns a :class:`~observatory.engine.RegimeReading`, and until this module
existed that reading lived only for as long as its caller held it. A regime
series that exists only in memory cannot answer the one question a sceptical
reader of the final paper will actually ask — *when did the system come to
believe that?* — and a regime history assembled after the fact, from an
engine re-run over old data, answers it wrongly and confidently. This module
is the record that makes the honest answer checkable.

**Two timestamps, and they are not the same thing.**

* ``as_of`` — the instant the reading is ABOUT. This is the engine's
  ``eval_ts``: the moment whose regime is being labelled.
* ``known_ts`` — the instant the reading became KNOWN: when the engine
  actually ran and this record was written.

A regime series stamped only with the period it describes is a look-ahead
machine. Re-run today over January, this engine will happily label January;
stored with ``as_of=January`` alone, that label is indistinguishable from one
the system held *in* January, and any downstream study that conditions on it
is conditioning on the future. ``known_ts`` is what makes the difference
legible, which is why it is required at construction and why
``known_ts < as_of`` — claiming to have known a period's regime before the
period happened — is refused as a
:class:`~observatory.timeseries.TwoTimestampViolation`, the same doctrine and
the same exception the PIT input frames are held to.

Every record carries **the full per-feature evidence**, not just the winning
label: every feature the engine computed with its threshold, exactly as
``RegimeReading`` carries them (SPEC §13's "no black-box labels"). A record
with no features is refused — a stored verdict with its evidence stripped is
precisely the artefact this project exists not to produce.

**NaN is stored as JSON ``null``, and ``null`` means "not computable".** The
engine emits NaN for a feature it did not have enough history to compute, and
:mod:`village.ledger` refuses to write bare ``NaN`` (it is not JSON and no
strict parser can read it back). So NaN round-trips through ``null`` and is
decoded straight back to NaN. It is never written as ``0.0``: a missing
measurement that reads as a measured zero is the same failure mode as an
empty regime store that reads as calm.

**The label must be one the project has pre-registered.** ``label`` is
checked against ``observatory.metrics.REGIME_LABELS`` at construction, so an
invented regime name cannot enter the series and then propagate into a memo
or a tilt table. ``regime_id`` is derived from the label, written to the
payload for anyone reading the raw JSONL, and **recomputed rather than
trusted** on the way back in — a stored id that disagrees with its label is a
record that was edited after it was written, and the recomputation is what
makes the disagreement raise instead of being believed.
"""
from __future__ import annotations

import math
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional, Tuple

import pandas as pd

from observatory import metrics as M
from observatory.engine import RegimeReading
from observatory.errors import RegimeRecordError
from observatory.timeseries import TwoTimestampViolation

#: The journal record ``kind``. The regime series may share a hash chain with
#: other record kinds (:mod:`bench.journal` shares one with the execution
#: audit ledger), so every read filters on this.
REGIME_READING_KIND = "observatory_regime_reading"

#: Bumped only when the payload shape changes in a way a reader must notice.
#: Named after the ``schema_version`` in capitol/CONTRACT.md so the snapshot
#: exporter and this series speak the same word for the same idea.
REGIME_RECORD_SCHEMA_VERSION = 1


def _require_utc(name: str, value: Any) -> pd.Timestamp:
    if not isinstance(value, pd.Timestamp):
        try:
            value = pd.Timestamp(value)
        except (TypeError, ValueError) as exc:
            raise RegimeRecordError(f"{name} must be a timestamp, got {value!r}: {exc}") from None
    if value.tzinfo is None:
        raise RegimeRecordError(
            f"{name} must be tz-aware (UTC), got a naive timestamp {value!r} — a regime "
            "series whose timestamps have no zone cannot be compared against anything"
        )
    return value


def _require_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegimeRecordError(f"{name} must be a non-empty string, got {value!r}")
    return value


def _encode_value(name: str, value: Any) -> Optional[float]:
    """Feature/threshold value as a JSON scalar: NaN becomes ``null``.

    ``null`` is "the engine could not compute this", never zero — see the
    module docstring. Infinities are refused outright: they are not JSON
    either, and unlike NaN they carry no agreed meaning in this series.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RegimeRecordError(f"{name} must be a number or NaN, got {value!r}")
    as_float = float(value)
    if math.isnan(as_float):
        return None
    if math.isinf(as_float):
        raise RegimeRecordError(
            f"{name} is infinite ({as_float!r}); NaN records 'not computable', but an "
            "infinity records nothing this series knows how to mean"
        )
    return as_float


def _decode_value(name: str, value: Any) -> float:
    """Inverse of :func:`_encode_value`: ``null`` decodes back to NaN."""
    if value is None:
        return float("nan")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RegimeRecordError(f"{name} must be a number or null, got {value!r}")
    return float(value)


def _freeze(name: str, mapping: Any) -> "Mapping[str, float]":
    """A read-only view over a validated ``metric -> value`` mapping.

    ``MappingProxyType`` rather than a plain dict because a frozen dataclass
    holding a dict is frozen in name only, and this is the module whose whole
    claim is that a written record does not change. It stays a Mapping, so it
    reads exactly like ``RegimeReading.features`` for the memo renderer.
    """
    if not isinstance(mapping, MappingABC):
        raise RegimeRecordError(f"{name} must be a mapping, got {type(mapping).__name__}")
    out: "Dict[str, float]" = {}
    for metric, value in mapping.items():
        metric_name = _require_text(f"{name} metric name", metric)
        # Round-tripped through the storage encoding at construction, so a
        # value that could not be written is refused now rather than at the
        # append, and NaN normalises to exactly one NaN everywhere.
        label = f"{name}[{metric_name}]"
        out[metric_name] = _decode_value(label, _encode_value(label, value))
    return MappingProxyType(dict(sorted(out.items())))


@dataclass(frozen=True)
class RegimeRecord:
    """One regime reading as it is written to, and read back from, the journal.

    Structurally a superset of :class:`~observatory.engine.RegimeReading`:
    same ``as_of`` / ``label`` / ``confidence`` / ``features`` /
    ``thresholds`` / ``explanation`` attributes with the same meanings, plus
    ``known_ts``. That is deliberate — the memo renderer consumes either, and
    shows the extra column when it is there.
    """

    as_of: pd.Timestamp
    known_ts: pd.Timestamp
    label: str
    confidence: float
    features: "Mapping[str, float]"
    thresholds: "Mapping[str, float]"
    explanation: str

    def __post_init__(self) -> None:
        as_of = _require_utc("as_of", self.as_of)
        known_ts = _require_utc("known_ts", self.known_ts)
        if known_ts < as_of:
            raise TwoTimestampViolation(
                f"known_ts {known_ts!r} precedes as_of {as_of!r}: this record claims the "
                "regime of a period was known before the period happened. as_of is what "
                "the reading is ABOUT; known_ts is when it became KNOWN, and knowledge "
                "cannot precede occurrence"
            )
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "known_ts", known_ts)

        label = _require_text("label", self.label)
        if label not in M.REGIME_LABELS:
            raise RegimeRecordError(
                f"unknown regime label {label!r}; the series only accepts the "
                f"pre-registered labels {list(M.REGIME_LABELS)} "
                "(observatory.metrics.REGIME_LABELS, RULES §5) — a new label is an "
                "append to that tuple and a RULES amendment, not a string written here"
            )

        confidence = self.confidence
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise RegimeRecordError(f"confidence must be a number, got {confidence!r}")
        confidence = float(confidence)
        if not math.isfinite(confidence) or not (0.0 <= confidence <= 1.0):
            raise RegimeRecordError(
                f"confidence must be a finite number in [0, 1], got {confidence!r}"
            )
        object.__setattr__(self, "confidence", confidence)

        features = _freeze("features", self.features)
        if not features:
            raise RegimeRecordError(
                "a regime record must carry the features that produced it; a stored "
                "label with its evidence stripped is exactly the black-box verdict "
                "SPEC §13 forbids"
            )
        object.__setattr__(self, "features", features)
        object.__setattr__(self, "thresholds", _freeze("thresholds", self.thresholds))
        _require_text("explanation", self.explanation)

    # ------------------------------------------------------------- derived

    @property
    def regime_id(self) -> int:
        """``label``'s index in ``metrics.REGIME_LABELS`` — derived, never stored-and-trusted."""
        return M.label_to_id(self.label)

    @property
    def knowledge_lag(self) -> pd.Timedelta:
        """``known_ts - as_of``: how long after the period this belief was formed.

        Zero for a reading taken live. Large and positive for one produced by
        a backfill — which is legitimate, and is precisely the fact a reader
        needs in order not to mistake it for a live call.
        """
        return self.known_ts - self.as_of

    def reading(self) -> RegimeReading:
        """This record as the engine's own :class:`RegimeReading`.

        Lossy on purpose: ``RegimeReading`` has no ``known_ts``, so anything
        consuming this form has stopped being able to tell a live reading
        from a backfilled one. Prefer passing the record itself.
        """
        return RegimeReading(
            as_of=self.as_of,
            label=self.label,
            confidence=self.confidence,
            features=dict(self.features),
            thresholds=dict(self.thresholds),
            explanation=self.explanation,
        )

    @classmethod
    def from_reading(cls, reading: RegimeReading, *, known_ts: pd.Timestamp) -> "RegimeRecord":
        """Stamp an engine reading with the instant it became known.

        ``known_ts`` is required and has no default. This module never reads
        the wall clock — the same discipline as
        ``observatory.memo_generator.generate_memo``'s ``generated_at`` — so
        that "when we knew it" is a fact the caller states and a test can
        control, not a side effect of when the code happened to run.
        """
        if not isinstance(reading, RegimeReading):
            raise RegimeRecordError(
                f"expected a RegimeReading, got {type(reading).__name__}"
            )
        return cls(
            as_of=reading.as_of,
            known_ts=known_ts,
            label=reading.label,
            confidence=reading.confidence,
            features=reading.features,
            thresholds=reading.thresholds,
            explanation=reading.explanation,
        )

    # --------------------------------------------------------- journal I/O

    def as_record(self) -> "Dict[str, Any]":
        """The journal payload. Plain JSON types only, deterministically ordered."""
        return {
            "kind": REGIME_READING_KIND,
            "schema_version": REGIME_RECORD_SCHEMA_VERSION,
            "as_of": self.as_of.isoformat(),
            "known_ts": self.known_ts.isoformat(),
            "label": self.label,
            "regime_id": self.regime_id,
            "confidence": self.confidence,
            "features": [
                [metric, _encode_value(f"features[{metric}]", value)]
                for metric, value in sorted(self.features.items())
            ],
            "thresholds": [
                [metric, _encode_value(f"thresholds[{metric}]", value)]
                for metric, value in sorted(self.thresholds.items())
            ],
            "explanation": self.explanation,
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "RegimeRecord":
        """Rebuild a record read back from the journal.

        ``regime_id`` is recomputed from ``label`` rather than trusted: a
        stored derived field that disagrees with its inputs is a tampered or
        corrupted record, and raising here is what makes the disagreement
        detectable instead of authoritative (same posture as
        ``bench.records.ShadowDay.from_record``).
        """
        if not isinstance(record, MappingABC):
            raise RegimeRecordError(
                f"regime record must be a mapping, got {type(record).__name__}"
            )
        kind = record.get("kind")
        if kind != REGIME_READING_KIND:
            raise RegimeRecordError(
                f"expected a {REGIME_READING_KIND!r} record, got kind={kind!r}"
            )
        version = record.get("schema_version")
        if version != REGIME_RECORD_SCHEMA_VERSION:
            raise RegimeRecordError(
                f"regime record schema_version={version!r}, this reader understands "
                f"{REGIME_RECORD_SCHEMA_VERSION!r}; refusing to guess at a shape it was "
                "not written in"
            )
        try:
            built = cls(
                as_of=record["as_of"],
                known_ts=record["known_ts"],
                label=record["label"],
                confidence=record["confidence"],
                features=_pairs_to_mapping("features", record["features"]),
                thresholds=_pairs_to_mapping("thresholds", record["thresholds"]),
                explanation=record["explanation"],
            )
        except KeyError as exc:
            raise RegimeRecordError(f"regime record is missing field {exc}") from None

        stored_id = record.get("regime_id")
        if stored_id is not None and int(stored_id) != built.regime_id:
            raise RegimeRecordError(
                f"regime record for {built.as_of.isoformat()} stores regime_id={stored_id!r} "
                f"but its label {built.label!r} is id {built.regime_id} — the record was "
                "altered after it was written"
            )
        return built


def _pairs_to_mapping(name: str, pairs: Any) -> "Dict[str, float]":
    """``[[metric, value_or_null], ...]`` back to a ``metric -> float`` dict."""
    if isinstance(pairs, MappingABC):
        return {str(k): _decode_value(f"{name}[{k}]", v) for k, v in pairs.items()}
    if not isinstance(pairs, (list, tuple)):
        raise RegimeRecordError(f"{name} must be a list of [metric, value] pairs, got {pairs!r}")
    out: "Dict[str, float]" = {}
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise RegimeRecordError(f"{name} entry must be a [metric, value] pair, got {pair!r}")
        metric = _require_text(f"{name} metric name", pair[0])
        out[metric] = _decode_value(f"{name}[{metric}]", pair[1])
    return out


def sort_records(records: "Tuple[RegimeRecord, ...]") -> "Tuple[RegimeRecord, ...]":
    """Oldest first by ``(as_of, known_ts)``. Does not deduplicate.

    Two records may share an ``as_of`` — that is the shape of a later
    disagreement about an earlier period, and both belong in the series
    (:mod:`observatory.regime_journal`). Collapsing them here would hide
    exactly the thing this series exists to show.
    """
    return tuple(sorted(records, key=lambda r: (r.as_of, r.known_ts)))
