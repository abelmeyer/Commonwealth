"""Current halt state: legible without reading every record.

The journal (:mod:`reconcile.journal`) is the truth and it is append-only, so
the honest answer to "are we halted right now?" is "read every run for this
scope and look at the last one". That answer is correct and it is the wrong
shape for the question. A halt an operator has to reconstruct is a halt an
operator will miss, and the whole point of writing the record down was that
somebody reads it.

So this module provides two things:

* :class:`HaltStatus` — the answer as a value: halted or not, *since when*,
  *for what*, when we last saw a clean run, and — separately from all of
  that — whether this scope has ever been reconciled at all. Those last two
  are the difference between "we checked and it was fine" and "nobody has
  checked", which a boolean cannot express and an operator must not have to
  guess.
* :class:`HaltIndex` — a small JSON sidecar holding the current
  :class:`HaltStatus` for every scope, rewritten after each recorded run. It
  is the halt light on the wall: one ``cat`` answers the question, and reading
  it costs one small file read instead of a walk over the whole history.

**The index is a cache, never the record.** Three consequences, all
deliberate:

1. It is the only mutable file this package writes, and it is written by
   rename-over-temp so a reader never sees a half-written status. The
   *records* are written elsewhere, append-only, and this module cannot reach
   them: it does not import :mod:`village.ledger`, :mod:`reconcile.journal`,
   or anything else that can append a run. The module that can rewrite a file
   cannot touch the journal; the module that writes the journal can only
   append to it.
2. Anything it says is re-derivable from the journal, and on disagreement the
   journal wins. :meth:`reconcile.journal.ReconciliationJournal.status_from_journal`
   bypasses the cache entirely and is what an audit should use.
3. Staleness is detected cheaply, not assumed away: the index records the
   journal's byte length at the moment it was written, and a reader that finds
   a different length rebuilds from the journal instead of trusting itself.
   Appends only ever grow the file, so any append this index did not see
   changes that number. It is a *staleness* check, not a tamper check — an
   in-place edit that preserves the byte count is caught by the journal's hash
   chain (``verify()``), not here, and the docstring says so rather than
   letting the sidecar imply a guarantee it does not provide.

Nothing here authorises anything. ``halted is False`` is the absence of a
recorded discrepancy, not a permission to trade; SPEC §12's halt is released
by a human and the allocator, and no function in this package participates in
that.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple, Union

from reconcile.errors import HaltIndexError, ReconciliationRecordError
from reconcile.report import Discrepancy, DiscrepancyCategory

#: Bumped if the sidecar's shape changes. A reader that finds a version it does
#: not know rebuilds from the journal rather than guessing.
HALT_INDEX_VERSION = 1


def _iso(value: "Optional[_dt.datetime]") -> "Optional[str]":
    if value is None:
        return None
    return value.astimezone(_dt.timezone.utc).isoformat()


def _parse_optional_ts(raw: Any, field_name: str) -> "Optional[_dt.datetime]":
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw:
        raise ReconciliationRecordError(f"{field_name} must be an ISO-8601 string, got {raw!r}")
    try:
        parsed = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReconciliationRecordError(f"{field_name} is not a valid timestamp: {raw!r}") from exc
    if parsed.tzinfo is None:
        raise ReconciliationRecordError(f"{field_name} must be timezone-aware: {raw!r}")
    return parsed.astimezone(_dt.timezone.utc)


@dataclass(frozen=True)
class HaltStatus:
    """Where one scope stands right now.

    ``halted`` and ``ever_reconciled`` are separate on purpose. Three states
    matter and a single boolean only distinguishes two:

    * ``ever_reconciled=False`` — nobody has checked this scope. Not a clean
      bill of health. A caller that requires evidence of reconciliation before
      doing anything must test this, not just ``halted``.
    * ``ever_reconciled=True, halted=False`` — we checked, at
      ``latest_run_ts``, and everything matched.
    * ``halted=True`` — the check at ``latest_run_ts`` disagreed;
      ``halted_since`` is when the *current* unbroken stretch of disagreement
      began, and ``discrepancies`` is what the latest run found, with the
      fully-specific detail the package refuses to omit.

    ``halted_since`` is the start of the current stretch, not of the first
    halt ever seen. A dirty run, then a clean run, then a dirty run is two
    separate halts: the clean run in the middle is evidence that whatever the
    first one found stopped disagreeing, and dating the second halt from the
    first would misreport how long the system has been broken by hours or days.
    """

    scope_key: str
    halted: bool = False
    ever_reconciled: bool = False
    total_runs: int = 0
    latest_run_id: "Optional[str]" = None
    latest_run_ts: "Optional[_dt.datetime]" = None
    halted_since: "Optional[_dt.datetime]" = None
    halted_since_run_id: "Optional[str]" = None
    consecutive_halting_runs: int = 0
    last_clean_run_id: "Optional[str]" = None
    last_clean_run_ts: "Optional[_dt.datetime]" = None
    discrepancies: "Tuple[Discrepancy, ...]" = field(default_factory=tuple)

    @property
    def discrepancy_count(self) -> int:
        return len(self.discrepancies)

    def category_counts(self) -> "Dict[str, int]":
        counts: "Dict[str, int]" = {}
        for discrepancy in self.discrepancies:
            counts[discrepancy.category.value] = counts.get(discrepancy.category.value, 0) + 1
        return dict(sorted(counts.items()))

    def by_category(self, category: DiscrepancyCategory) -> "Tuple[Discrepancy, ...]":
        return tuple(d for d in self.discrepancies if d.category is category)

    def summary(self) -> str:
        """The one line that goes in an alert or on a dashboard."""
        if not self.ever_reconciled:
            return (
                f"{self.scope_key}: NEVER RECONCILED — no reconciliation run has been "
                "recorded for this scope; this is not a clean result"
            )
        if not self.halted:
            return (
                f"{self.scope_key}: not halted — last reconciled clean at "
                f"{_iso(self.latest_run_ts)} ({self.total_runs} run(s) recorded)"
            )
        parts = ", ".join(f"{name} x{n}" for name, n in self.category_counts().items())
        return (
            f"{self.scope_key}: HALTED since {_iso(self.halted_since)} "
            f"({self.consecutive_halting_runs} consecutive failing run(s)); latest run "
            f"{_iso(self.latest_run_ts)} found {self.discrepancy_count} discrepancy(ies) "
            f"[{parts}]"
        )

    def as_record(self) -> "Dict[str, Any]":
        return {
            "scope_key": self.scope_key,
            "halted": self.halted,
            "ever_reconciled": self.ever_reconciled,
            "total_runs": self.total_runs,
            "latest_run_id": self.latest_run_id,
            "latest_run_ts": _iso(self.latest_run_ts),
            "halted_since": _iso(self.halted_since),
            "halted_since_run_id": self.halted_since_run_id,
            "consecutive_halting_runs": self.consecutive_halting_runs,
            "last_clean_run_id": self.last_clean_run_id,
            "last_clean_run_ts": _iso(self.last_clean_run_ts),
            "discrepancy_count": self.discrepancy_count,
            "category_counts": self.category_counts(),
            "discrepancies": [d.to_dict() for d in self.discrepancies],
            "summary": self.summary(),
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "HaltStatus":
        if not isinstance(record, dict):
            raise ReconciliationRecordError(
                f"halt status must be an object, got {type(record).__name__}"
            )
        raw_discrepancies = record.get("discrepancies", [])
        if not isinstance(raw_discrepancies, list):
            raise ReconciliationRecordError("halt status discrepancies must be a list")
        discrepancies = []
        for index, item in enumerate(raw_discrepancies):
            if not isinstance(item, dict):
                raise ReconciliationRecordError(f"halt status discrepancy {index} is not an object")
            try:
                category = DiscrepancyCategory(item.get("category"))
            except ValueError as exc:
                raise ReconciliationRecordError(
                    f"halt status discrepancy {index} has unknown category "
                    f"{item.get('category')!r}"
                ) from exc
            discrepancies.append(
                Discrepancy(
                    category=category,
                    symbol=str(item.get("symbol", "")),
                    key=str(item.get("key", "")),
                    detail=str(item.get("detail", "")),
                )
            )
        status = cls(
            scope_key=str(record.get("scope_key", "")),
            halted=bool(record.get("halted", False)),
            ever_reconciled=bool(record.get("ever_reconciled", False)),
            total_runs=int(record.get("total_runs", 0)),
            latest_run_id=record.get("latest_run_id"),
            latest_run_ts=_parse_optional_ts(record.get("latest_run_ts"), "latest_run_ts"),
            halted_since=_parse_optional_ts(record.get("halted_since"), "halted_since"),
            halted_since_run_id=record.get("halted_since_run_id"),
            consecutive_halting_runs=int(record.get("consecutive_halting_runs", 0)),
            last_clean_run_id=record.get("last_clean_run_id"),
            last_clean_run_ts=_parse_optional_ts(
                record.get("last_clean_run_ts"), "last_clean_run_ts"
            ),
            discrepancies=tuple(discrepancies),
        )
        if status.halted != (status.discrepancy_count > 0):
            raise ReconciliationRecordError(
                f"halt status for {status.scope_key!r} says halted={status.halted} with "
                f"{status.discrepancy_count} discrepancy(ies); SPEC §12 admits no discrepancy "
                "that does not halt"
            )
        return status

    @classmethod
    def from_runs(cls, scope_key: str, runs: "Sequence[Any]") -> "HaltStatus":
        """Derive the status from every run recorded for one scope, oldest first.

        This is the definition; :class:`HaltIndex` only caches its output.

        Deliberately duck-typed on ``clean``/``halt_trading``/``run_id``/
        ``run_ts``/``discrepancies`` rather than importing
        :class:`~reconcile.runs.ReconciliationRun`. That is not squeamishness
        about a cycle: it is what keeps this module — the only one here that
        can rewrite a file — unable to reach the journal at all, which
        ``tests/reconcile/test_no_trading_capability.py`` enforces by scanning
        the imports.
        """
        if not runs:
            return cls(scope_key=scope_key)

        latest = runs[-1]
        last_clean = None
        for run in reversed(runs):
            if run.clean:
                last_clean = run
                break

        halted_since_run = None
        consecutive = 0
        if latest.halt_trading:
            for run in reversed(runs):
                if not run.halt_trading:
                    break
                halted_since_run = run
                consecutive += 1

        return cls(
            scope_key=scope_key,
            halted=latest.halt_trading,
            ever_reconciled=True,
            total_runs=len(runs),
            latest_run_id=latest.run_id,
            latest_run_ts=latest.run_ts,
            halted_since=halted_since_run.run_ts if halted_since_run is not None else None,
            halted_since_run_id=halted_since_run.run_id if halted_since_run is not None else None,
            consecutive_halting_runs=consecutive,
            last_clean_run_id=last_clean.run_id if last_clean is not None else None,
            last_clean_run_ts=last_clean.run_ts if last_clean is not None else None,
            discrepancies=tuple(latest.discrepancies),
        )


@dataclass(frozen=True)
class IndexSnapshot:
    """What the sidecar held when it was read, plus the journal fingerprint it
    was written against."""

    statuses: "Dict[str, HaltStatus]"
    journal_path: str
    journal_bytes: int
    journal_entries: int
    updated_at: "Optional[str]" = None


class HaltIndex:
    """The small, rewritable JSON sidecar that answers the halt question fast.

    It holds no fact the journal does not, keeps no history, and is safe to
    delete: deleting it costs one rebuild, not one record. That is the whole
    reason the cache is allowed to be mutable while everything it summarises
    is not.
    """

    def __init__(self, path: "Union[str, Path]") -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def read(self) -> "Optional[IndexSnapshot]":
        """Return the cached snapshot, or None if it is absent or unusable.

        Unusable is not an error here. A missing, truncated, or
        wrong-version sidecar means "rebuild from the journal", and the caller
        does exactly that — an unreadable cache must never be able to stop a
        reader from getting the true answer.
        """
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as exc:
            raise HaltIndexError(f"halt index {self._path} could not be read: {exc}") from exc

        try:
            loaded = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(loaded, dict) or loaded.get("v") != HALT_INDEX_VERSION:
            return None
        scopes = loaded.get("scopes")
        if not isinstance(scopes, dict):
            return None
        try:
            statuses = {
                str(key): HaltStatus.from_record(value) for key, value in scopes.items()
            }
        except ReconciliationRecordError:
            # A self-inconsistent cache is treated as no cache. It is not
            # repaired in place and it is not trusted: the journal is re-read.
            return None
        return IndexSnapshot(
            statuses=statuses,
            journal_path=str(loaded.get("journal_path", "")),
            journal_bytes=int(loaded.get("journal_bytes", -1)),
            journal_entries=int(loaded.get("journal_entries", -1)),
            updated_at=loaded.get("updated_at"),
        )

    def write(
        self,
        statuses: "Mapping[str, HaltStatus]",
        *,
        journal_path: "Union[str, Path]",
        journal_bytes: int,
        journal_entries: int,
        updated_at: "Optional[_dt.datetime]" = None,
    ) -> None:
        """Replace the sidecar atomically.

        Written to a temp file in the same directory and renamed over the
        target, so a concurrent reader sees either the whole previous snapshot
        or the whole new one — never a half-written status that would read as
        "not halted" because the halt fields had not been flushed yet.
        """
        payload = {
            "v": HALT_INDEX_VERSION,
            "journal_path": str(journal_path),
            "journal_bytes": int(journal_bytes),
            "journal_entries": int(journal_entries),
            "updated_at": _iso(updated_at or _dt.datetime.now(_dt.timezone.utc)),
            "scopes": {key: status.as_record() for key, status in sorted(statuses.items())},
        }
        data = (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode(
            "utf-8"
        )
        temp_path = self._path.with_name(self._path.name + f".tmp.{os.getpid()}")
        try:
            parent = self._path.parent
            if str(parent) and not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)
            handle = os.open(str(temp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            try:
                written = os.write(handle, data)
                if written != len(data):  # pragma: no cover - short write on a regular file
                    raise HaltIndexError(
                        f"halt index {self._path} short write: {written} of {len(data)} bytes"
                    )
                os.fsync(handle)
            finally:
                os.close(handle)
            os.replace(str(temp_path), str(self._path))
        except OSError as exc:
            raise HaltIndexError(f"halt index {self._path} could not be written: {exc}") from exc
