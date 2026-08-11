"""One reconciliation run, as a record that outlives the process.

SPEC §12 requires an hourly internal-position vs. exchange-position check and
says "any mismatch alerts and halts new orders". ``reconcile.reconcile``
computes that check and ``ReconciliationReport.halt_trading`` carries the
verdict — but only in memory. This module is the shape that verdict takes on
disk, so a halt-worthy discrepancy cannot be computed, alerted, and then
forgotten.

**Every run is recorded, not just the failures.** A clean run is evidence.
"We checked at 14:00 and everything matched" is what bounds when a problem
started; if only failures were stored, silence would be ambiguous between
"clean" and "never ran", and those two demand opposite responses from an
operator. :class:`~reconcile.halt.HaltStatus` therefore reports ``halted``
and ``ever_reconciled`` as separate facts.

**What a record carries** (the fields exist so a reader never has to go back
to the process that wrote it):

* ``run_ts`` — when the check ran, tz-aware UTC. Naive datetimes are refused;
  an audit record whose timestamp means different instants in different
  deployments is not an audit record.
* ``scope`` — venue, pod, and the window reconciled. A verdict without a
  scope cannot be acted on: "we are halted" is unanswerable until you know
  halted *where*.
* ``counts`` — how many fills and positions were compared on each side. A
  clean run over zero fills and a clean run over four hundred are both
  "clean" and are not the same evidence.
* ``tolerances`` — the comparison tolerances in force, with their documented
  reasons. Clean *under what tolerance* is part of the claim; a run that
  matched only because someone widened the tolerance is a different fact from
  one that matched exactly, and the record must not blur them.
* ``report`` — every discrepancy with its category and its fully-specific
  detail. ``reconcile.report`` refuses to say "mismatch" without saying what
  the numbers were; the record preserves that verbatim rather than
  summarising it away.
* ``halt_trading`` — derived, never independently stored-and-trusted. See
  :meth:`ReconciliationRun.from_record`.

The record round-trips losslessly through plain JSON because it is written to
a hash-chained JSONL journal (:mod:`reconcile.journal`);
``tests/reconcile/test_runs.py`` pins the round trip.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Mapping, Optional, Tuple, Union

from reconcile.errors import ReconciliationRecordError
from reconcile.records import FillRecord
from reconcile.report import Discrepancy, DiscrepancyCategory, ReconciliationReport, decimal_str
from reconcile.tolerance import Tolerance

#: The journal record ``kind``. One journal may be shared with the execution
#: audit ledger (``village.ledger``, where orders, fills and gate decisions are
#: written), so every read filters on this. Sharing one chain is the point:
#: "the reconciliation at 14:00 found a missing fill" then sits in the same
#: ordered, verifiable sequence as the orders that preceded it.
RECONCILIATION_RUN_KIND = "reconciliation_run"

#: Record schema version, so a later field addition is a readable change
#: rather than an unreadable one.
RUN_RECORD_VERSION = 1


def _utc(value: "_dt.datetime", field_name: str) -> "_dt.datetime":
    if not isinstance(value, _dt.datetime):
        raise ReconciliationRecordError(
            f"{field_name} must be a datetime, got {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ReconciliationRecordError(
            f"{field_name} must be timezone-aware; a naive timestamp in an audit "
            "record means a different instant on every machine that reads it"
        )
    return value.astimezone(_dt.timezone.utc)


def _parse_ts(raw: Any, field_name: str) -> "_dt.datetime":
    if not isinstance(raw, str) or not raw:
        raise ReconciliationRecordError(f"{field_name} must be an ISO-8601 string, got {raw!r}")
    try:
        parsed = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReconciliationRecordError(f"{field_name} is not a valid timestamp: {raw!r}") from exc
    return _utc(parsed, field_name)


def _iso(value: "_dt.datetime") -> str:
    return value.astimezone(_dt.timezone.utc).isoformat()


def _non_empty(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReconciliationRecordError(f"{field_name} must be a non-empty string, got {value!r}")
    return value


def _count(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ReconciliationRecordError(f"{field_name} must be an int, got {value!r}")
    if value < 0:
        raise ReconciliationRecordError(f"{field_name} must be >= 0, got {value}")
    return value


@dataclass(frozen=True)
class ReconciliationScope:
    """What was reconciled: which venue, which pod, over which window.

    ``venue`` and ``pod`` may not contain ``/`` because :attr:`key` joins them
    with one — an ambiguous scope key would let two different pods share a
    halt, which is the failure mode where somebody's halt is somebody else's
    all-clear.

    The window is part of the *record* but deliberately NOT part of
    :attr:`key`. "Are we currently halted?" is a question about a venue and a
    pod; every run reconciles a different window, so keying the halt on the
    window would make every run its own scope and no halt would ever persist
    into the next hour.
    """

    venue: str
    pod: str
    window_start: "_dt.datetime"
    window_end: "_dt.datetime"

    def __post_init__(self) -> None:
        for name in ("venue", "pod"):
            value = _non_empty(getattr(self, name), name)
            if "/" in value:
                raise ReconciliationRecordError(
                    f"{name} may not contain '/': it is joined into the scope key "
                    f"'venue/pod', and an ambiguous key merges two pods' halt state"
                )
        object.__setattr__(self, "window_start", _utc(self.window_start, "window_start"))
        object.__setattr__(self, "window_end", _utc(self.window_end, "window_end"))
        if self.window_end < self.window_start:
            raise ReconciliationRecordError(
                f"window_end {_iso(self.window_end)} precedes window_start "
                f"{_iso(self.window_start)}"
            )

    @property
    def key(self) -> str:
        """The halt-state key: ``venue/pod``, window excluded (see class doc)."""
        return f"{self.venue}/{self.pod}"

    def as_record(self) -> "Dict[str, Any]":
        return {
            "venue": self.venue,
            "pod": self.pod,
            "window_start": _iso(self.window_start),
            "window_end": _iso(self.window_end),
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "ReconciliationScope":
        if not isinstance(record, dict):
            raise ReconciliationRecordError(
                f"scope must be an object, got {type(record).__name__}"
            )
        missing = {"venue", "pod", "window_start", "window_end"} - set(record)
        if missing:
            raise ReconciliationRecordError(
                f"scope is missing field(s): {', '.join(sorted(missing))}"
            )
        return cls(
            venue=_non_empty(record["venue"], "venue"),
            pod=_non_empty(record["pod"], "pod"),
            window_start=_parse_ts(record["window_start"], "window_start"),
            window_end=_parse_ts(record["window_end"], "window_end"),
        )


@dataclass(frozen=True)
class RunCounts:
    """How much was compared on each side.

    Recorded because "clean" is meaningless without it. A reconciliation that
    compared zero fills against zero fills is clean, and it is also the exact
    signature of a statement fetch that silently returned nothing — the two
    read identically in a boolean, and differently here.
    """

    our_fills: int = 0
    venue_fills: int = 0
    our_positions: int = 0
    venue_positions: int = 0

    def __post_init__(self) -> None:
        for name in ("our_fills", "venue_fills", "our_positions", "venue_positions"):
            object.__setattr__(self, name, _count(getattr(self, name), name))

    @property
    def sides_agree_on_size(self) -> bool:
        """A convenience for readers, not a check: unequal counts are already
        reported as missing-side discrepancies by ``reconcile.fills``."""
        return self.our_fills == self.venue_fills and self.our_positions == self.venue_positions

    def as_record(self) -> "Dict[str, int]":
        return {
            "our_fills": self.our_fills,
            "venue_fills": self.venue_fills,
            "our_positions": self.our_positions,
            "venue_positions": self.venue_positions,
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "RunCounts":
        if not isinstance(record, dict):
            raise ReconciliationRecordError(
                f"counts must be an object, got {type(record).__name__}"
            )
        return cls(
            our_fills=_count(record.get("our_fills", 0), "our_fills"),
            venue_fills=_count(record.get("venue_fills", 0), "venue_fills"),
            our_positions=_count(record.get("our_positions", 0), "our_positions"),
            venue_positions=_count(record.get("venue_positions", 0), "venue_positions"),
        )

    @classmethod
    def observed(
        cls,
        our_fills: "Tuple[FillRecord, ...]",
        venue_fills: "Tuple[FillRecord, ...]",
        our_positions: "Mapping[str, Decimal]",
        venue_positions: "Mapping[str, Decimal]",
    ) -> "RunCounts":
        """Counts derived from the inputs actually compared.

        Derived rather than accepted from the caller on purpose: a count that
        can be asserted independently of the data can be asserted wrongly, and
        a wrong count in an audit record is worse than no count.
        """
        return cls(
            our_fills=len(our_fills),
            venue_fills=len(venue_fills),
            our_positions=len(our_positions),
            venue_positions=len(venue_positions),
        )


def _tolerance_record(tolerance: "Optional[Tolerance]") -> "Dict[str, Any]":
    if tolerance is None:
        tolerance = Tolerance.exact()
    return {"value": decimal_str(tolerance.value), "reason": tolerance.reason or ""}


def _tolerance_from_record(record: Any, field_name: str) -> Tolerance:
    if not isinstance(record, dict):
        raise ReconciliationRecordError(
            f"{field_name} must be an object, got {type(record).__name__}"
        )
    raw = record.get("value", "0")
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise ReconciliationRecordError(f"{field_name} value is not a decimal: {raw!r}") from exc
    reason = record.get("reason") or None
    return Tolerance(value=value, reason=reason)


@dataclass(frozen=True)
class RunTolerances:
    """The comparison tolerances in force for one run.

    On the record because a clean verdict is only as strong as the tolerance
    that produced it. Widening a tolerance is a legitimate operational act
    (a venue that rounds to a tick size), and it is also the cheapest possible
    way to make a discrepancy disappear. Writing the tolerance down next to
    the verdict makes the second indistinguishable-from-the-first case
    distinguishable after the fact.
    """

    qty: Tolerance = field(default_factory=Tolerance.exact)
    price: Tolerance = field(default_factory=Tolerance.exact)
    position: Tolerance = field(default_factory=Tolerance.exact)

    @property
    def all_exact(self) -> bool:
        return all(t.value == 0 for t in (self.qty, self.price, self.position))

    def as_record(self) -> "Dict[str, Any]":
        return {
            "qty": _tolerance_record(self.qty),
            "price": _tolerance_record(self.price),
            "position": _tolerance_record(self.position),
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "RunTolerances":
        if not isinstance(record, dict):
            raise ReconciliationRecordError(
                f"tolerances must be an object, got {type(record).__name__}"
            )
        return cls(
            qty=_tolerance_from_record(record.get("qty", {}), "qty tolerance"),
            price=_tolerance_from_record(record.get("price", {}), "price tolerance"),
            position=_tolerance_from_record(record.get("position", {}), "position tolerance"),
        )

    @classmethod
    def of(
        cls,
        qty: "Optional[Tolerance]" = None,
        price: "Optional[Tolerance]" = None,
        position: "Optional[Tolerance]" = None,
    ) -> "RunTolerances":
        return cls(
            qty=qty or Tolerance.exact(),
            price=price or Tolerance.exact(),
            position=position or Tolerance.exact(),
        )


def _discrepancy_from_record(record: Any, index: int) -> Discrepancy:
    if not isinstance(record, dict):
        raise ReconciliationRecordError(
            f"discrepancy {index} must be an object, got {type(record).__name__}"
        )
    missing = {"category", "symbol", "key", "detail"} - set(record)
    if missing:
        raise ReconciliationRecordError(
            f"discrepancy {index} is missing field(s): {', '.join(sorted(missing))}"
        )
    try:
        category = DiscrepancyCategory(record["category"])
    except ValueError as exc:
        raise ReconciliationRecordError(
            f"discrepancy {index} has unknown category {record['category']!r}"
        ) from exc
    detail = record["detail"]
    if not isinstance(detail, str) or not detail.strip():
        raise ReconciliationRecordError(
            f"discrepancy {index} has an empty detail; this package does not record "
            "'mismatch' without recording what the numbers were"
        )
    return Discrepancy(
        category=category,
        symbol=str(record["symbol"]),
        key=str(record["key"]),
        detail=detail,
    )


@dataclass(frozen=True)
class ReconciliationRun:
    """One reconciliation, its scope, what it compared, and what it found.

    ``run_id`` is content-addressed by default
    (:meth:`content_addressed_id`): the same scope, the same instant, the same
    counts and the same discrepancies produce the same id. That makes an
    accidental double-write of one run a detectable duplicate, while a genuine
    later run — which necessarily has a later ``run_ts`` — gets a fresh id
    without anyone having to remember to allocate one.
    """

    run_ts: "_dt.datetime"
    scope: ReconciliationScope
    counts: RunCounts
    report: ReconciliationReport
    tolerances: RunTolerances = field(default_factory=RunTolerances)
    run_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_ts", _utc(self.run_ts, "run_ts"))
        if not isinstance(self.scope, ReconciliationScope):
            raise ReconciliationRecordError("scope must be a ReconciliationScope")
        if not isinstance(self.counts, RunCounts):
            raise ReconciliationRecordError("counts must be a RunCounts")
        if not isinstance(self.report, ReconciliationReport):
            raise ReconciliationRecordError("report must be a ReconciliationReport")
        if not isinstance(self.tolerances, RunTolerances):
            raise ReconciliationRecordError("tolerances must be a RunTolerances")
        if not self.run_id:
            object.__setattr__(self, "run_id", self.content_addressed_id())
        elif not isinstance(self.run_id, str) or not self.run_id.strip():
            raise ReconciliationRecordError("run_id must be a non-empty string")

    # ------------------------------------------------------------- verdicts

    @property
    def halt_trading(self) -> bool:
        """SPEC §12: any mismatch alerts and halts new orders.

        Delegated to the report, never stored as an independent truth on this
        object. There is no code path in this package that can produce a run
        whose halt state disagrees with its own discrepancy list.
        """
        return self.report.halt_trading

    @property
    def clean(self) -> bool:
        return self.report.clean

    @property
    def discrepancies(self) -> "Tuple[Discrepancy, ...]":
        return self.report.discrepancies

    @property
    def scope_key(self) -> str:
        return self.scope.key

    def category_counts(self) -> "Dict[str, int]":
        counts: "Dict[str, int]" = {}
        for discrepancy in self.discrepancies:
            counts[discrepancy.category.value] = counts.get(discrepancy.category.value, 0) + 1
        return dict(sorted(counts.items()))

    def summary(self) -> str:
        """One line an operator can read without opening the record."""
        if self.clean:
            return (
                f"{self.scope.key} clean at {_iso(self.run_ts)} "
                f"({self.counts.our_fills} vs {self.counts.venue_fills} fills, "
                f"{self.counts.our_positions} vs {self.counts.venue_positions} positions)"
            )
        parts = ", ".join(f"{name} x{n}" for name, n in self.category_counts().items())
        return (
            f"{self.scope.key} HALTED at {_iso(self.run_ts)}: "
            f"{len(self.discrepancies)} discrepancy(ies) [{parts}]"
        )

    # -------------------------------------------------------- serialisation

    def _identity_payload(self) -> "Dict[str, Any]":
        return {
            "kind": RECONCILIATION_RUN_KIND,
            "v": RUN_RECORD_VERSION,
            "run_ts": _iso(self.run_ts),
            "scope": self.scope.as_record(),
            "counts": self.counts.as_record(),
            "tolerances": self.tolerances.as_record(),
            "fill_discrepancies": [d.to_dict() for d in self.report.fill_discrepancies],
            "position_discrepancies": [d.to_dict() for d in self.report.position_discrepancies],
        }

    def content_addressed_id(self) -> str:
        """SHA-256 over everything that makes this run *this* run."""
        blob = json.dumps(
            self._identity_payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]

    def as_record(self) -> "Dict[str, Any]":
        """The JSON object written to the journal.

        ``halt_trading`` and ``clean`` are written even though both are
        derivable, so a human or a ``jq`` one-liner reading the raw JSONL can
        see the verdict without reimplementing the rule — and
        :meth:`from_record` re-derives them anyway, so a stored flag can never
        become the truth.
        """
        payload = self._identity_payload()
        payload["run_id"] = self.run_id
        payload["halt_trading"] = self.halt_trading
        payload["clean"] = self.clean
        payload["discrepancy_count"] = len(self.discrepancies)
        payload["summary"] = self.summary()
        return payload

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "ReconciliationRun":
        """Rebuild a run from its stored form, re-deriving the verdict.

        The stored ``halt_trading`` is checked against the discrepancy list and
        a disagreement raises :class:`~reconcile.errors.ReconciliationRecordError`.
        SPEC §12 admits no discrepancy that does not halt, so a record saying
        ``halt_trading: false`` next to a non-empty discrepancy list was edited
        after it was written — and the one edit worth making, if you wanted the
        record to lie, is exactly that one. It does not become a data point
        here; it raises.
        """
        if not isinstance(record, dict):
            raise ReconciliationRecordError(
                f"a run record must be an object, got {type(record).__name__}"
            )
        if record.get("kind") != RECONCILIATION_RUN_KIND:
            raise ReconciliationRecordError(
                f"not a {RECONCILIATION_RUN_KIND!r} record: kind={record.get('kind')!r}"
            )
        required = {
            "run_ts",
            "scope",
            "counts",
            "fill_discrepancies",
            "position_discrepancies",
        }
        missing = required - set(record)
        if missing:
            raise ReconciliationRecordError(
                f"run record is missing field(s): {', '.join(sorted(missing))}"
            )

        fill_discrepancies = record["fill_discrepancies"]
        position_discrepancies = record["position_discrepancies"]
        for name, value in (
            ("fill_discrepancies", fill_discrepancies),
            ("position_discrepancies", position_discrepancies),
        ):
            if not isinstance(value, list):
                raise ReconciliationRecordError(
                    f"{name} must be a list, got {type(value).__name__}"
                )

        report = ReconciliationReport(
            fill_discrepancies=tuple(
                _discrepancy_from_record(item, index)
                for index, item in enumerate(fill_discrepancies)
            ),
            position_discrepancies=tuple(
                _discrepancy_from_record(item, index)
                for index, item in enumerate(position_discrepancies)
            ),
        )

        stored_halt = record.get("halt_trading")
        if stored_halt is not None and bool(stored_halt) != report.halt_trading:
            raise ReconciliationRecordError(
                f"run record {record.get('run_id')!r} stores halt_trading={stored_halt!r} but "
                f"carries {len(report.discrepancies)} discrepancy(ies); SPEC §12 admits no "
                "discrepancy that does not halt, so this record was edited after it was written"
            )
        stored_clean = record.get("clean")
        if stored_clean is not None and bool(stored_clean) != report.clean:
            raise ReconciliationRecordError(
                f"run record {record.get('run_id')!r} stores clean={stored_clean!r} but carries "
                f"{len(report.discrepancies)} discrepancy(ies)"
            )
        stored_count = record.get("discrepancy_count")
        if stored_count is not None and stored_count != len(report.discrepancies):
            raise ReconciliationRecordError(
                f"run record {record.get('run_id')!r} stores discrepancy_count={stored_count!r} "
                f"but carries {len(report.discrepancies)} discrepancy(ies)"
            )

        run = cls(
            run_ts=_parse_ts(record["run_ts"], "run_ts"),
            scope=ReconciliationScope.from_record(record["scope"]),
            counts=RunCounts.from_record(record["counts"]),
            report=report,
            tolerances=RunTolerances.from_record(record.get("tolerances", {})),
            run_id=str(record.get("run_id") or "") or "",
        )
        return run


def scope_key_of(scope: "Union[ReconciliationScope, str]") -> str:
    """Accept either a scope or its key, so callers holding one need not build
    the other just to ask a question."""
    if isinstance(scope, ReconciliationScope):
        return scope.key
    if isinstance(scope, str) and scope.strip():
        return scope
    raise ReconciliationRecordError(
        f"expected a ReconciliationScope or a non-empty scope key, got {scope!r}"
    )
