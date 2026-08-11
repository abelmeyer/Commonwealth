"""The append-only record of every reconciliation run (SPEC §12).

``reconcile.reconcile`` computes a verdict whose contract is severe and
correct — one discrepancy and ``halt_trading`` is True — and, until this
module, computed it **in memory only**. A halt-worthy discrepancy could be
found, alerted, and then vanish with the process, leaving no record of what
disagreed, when, or whether it was ever resolved. For a system whose entire
claim is an auditable record, "we halted for a reason nobody wrote down" is
the worst possible artifact. This module is where the verdict is written down.

**Why this format.** It does not define a new one. Runs are written into
``village.ledger.AuditLedger`` — the same append-only, hash-chained,
``O_APPEND`` JSONL ledger the pre-trade gate, the paper adapter and the Bench
shadow journal already write to (D-030 primitive 4), and the same one whose
append-only property is enforced and independently tested there. Reusing it
buys three things a bespoke log would not:

* **Mutation is evident.** Each record carries its sequence number and the
  hash of the record before it. Editing, deleting or reordering a run breaks
  the chain and :meth:`ReconciliationJournal.verify` says exactly where. It
  does not make the file immutable — nothing in a process can — it makes a
  curated reconciliation history *detectable*, which is the property that
  matters when the history is the evidence that a halt was or was not raised.
* **One chain can hold the whole story.** Point this journal at the execution
  ledger and the orders, the fills, the gate decisions and the hourly
  reconciliations interleave in one ordered, verifiable sequence — so "the
  14:00 reconciliation found a fill we have no record of" can be checked
  against the orders that precede it. Reads filter on ``kind``, so sharing
  costs nothing.
* **No second append-only implementation to get subtly wrong.**

**Append-only, enforced here and not merely intended.** The ledger's
``O_APPEND`` handles the bytes. On top of it this writer refuses two things a
byte-level guarantee cannot see:

1. **A run is written once.** ``run_id`` is content-addressed, so a second
   append of the identical run is a duplicate and is refused
   (:class:`~reconcile.errors.DuplicateReconciliationRun`). Two identical
   records are indistinguishable from one legitimate one after the fact, and
   would double-count in any reading of how often we actually checked.
2. **Runs only move forward, per scope.** A run timestamped before that
   scope's latest recorded run is refused
   (:class:`~reconcile.errors.OutOfOrderReconciliationRun`). Back-dating is
   the one way to rewrite reconciliation history without touching a single
   existing byte: slip a clean run in behind a dirty one and the halt appears
   to have been resolved before it was raised.

And what is **absent** is part of the enforcement. There is no method here
that edits, deletes, resolves, acknowledges, clears or overrides a run. A
reconciliation record is never corrected; a later clean run is a **new
record**, and the sequence dirty → clean → dirty is three facts, not one fact
revised twice. ``tests/reconcile/test_no_trading_capability.py`` pins the
public surface so a helpfully-named ``resolve()`` cannot appear later.

**Nothing here takes a trading action.** This package reports; a human plus
the allocator act. There is no order path, no risk-config write, no flag that
releases a halt, and ``halted is False`` is the absence of a recorded
discrepancy — not a permission.
"""
from __future__ import annotations

import datetime as _dt
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple, Union

from reconcile.errors import (
    DuplicateReconciliationRun,
    HaltIndexError,
    OutOfOrderReconciliationRun,
    ReconciliationJournalError,
    ReconciliationRecordError,
)
from reconcile.halt import HaltIndex, HaltStatus
from reconcile.positions import compute_position
from reconcile.reconcile import reconcile
from reconcile.records import FillRecord
from reconcile.runs import (
    RECONCILIATION_RUN_KIND,
    ReconciliationRun,
    ReconciliationScope,
    RunCounts,
    RunTolerances,
    scope_key_of,
)
from reconcile.tolerance import Tolerance
from village.errors import LedgerError
from village.ledger import AuditLedger, LedgerEntry, LedgerVerification

#: Appended to the ledger filename to place the halt sidecar next to it. The
#: sidecar is a cache (see :mod:`reconcile.halt`); keeping it adjacent means an
#: operator who finds the journal finds the halt light too.
HALT_INDEX_SUFFIX = ".halt.json"


class ReconciliationJournal:
    """Append-only journal of reconciliation runs, plus the cheap halt view.

    One journal may hold many scopes; every scope-specific read filters on
    ``venue/pod``. The forward-only rule is per scope, not global — two pods
    reconciling on their own cadence is normal, and a global rule would let
    one pod's late write reject another's on-time one.
    """

    def __init__(
        self,
        ledger: "Union[AuditLedger, str, Path]",
        *,
        halt_index: "Optional[Union[HaltIndex, str, Path]]" = None,
    ) -> None:
        if ledger is None:
            raise ReconciliationJournalError(
                "a journal is required; a reconciliation with nowhere to write its verdict "
                "produces a halt that exists only in memory — the gap this module closes"
            )
        self._ledger = ledger if isinstance(ledger, AuditLedger) else AuditLedger(ledger)

        if halt_index is None:
            ledger_path = self._ledger.path
            index = HaltIndex(ledger_path.with_name(ledger_path.name + HALT_INDEX_SUFFIX))
        elif isinstance(halt_index, HaltIndex):
            index = halt_index
        else:
            index = HaltIndex(halt_index)

        if index.path.resolve() == self._ledger.path.resolve():
            raise ReconciliationJournalError(
                f"the halt index and the journal cannot be the same file ({index.path}): the "
                "index is rewritten in place and the journal is append-only, and one file "
                "cannot be both"
            )
        self._index = index

    @property
    def ledger(self) -> AuditLedger:
        return self._ledger

    @property
    def path(self) -> Path:
        return self._ledger.path

    @property
    def index(self) -> HaltIndex:
        return self._index

    @property
    def index_path(self) -> Path:
        return self._index.path

    # ------------------------------------------------------------------ reads

    def _journal_bytes(self) -> int:
        """The journal's byte length — the cheap staleness fingerprint.

        Appends only ever grow the file, so any run this index did not see
        changes this number. It is not a tamper check; :meth:`verify` is.
        """
        try:
            return self._ledger.path.stat().st_size
        except FileNotFoundError:
            return 0
        except OSError as exc:
            raise ReconciliationJournalError(
                f"reconciliation journal {self.path} could not be inspected: {exc}"
            ) from exc

    def _run_records(self) -> "Tuple[Dict[str, Any], ...]":
        try:
            records = self._ledger.read_records()
        except LedgerError as exc:
            raise ReconciliationJournalError(
                f"reconciliation journal {self.path} could not be read: {exc}"
            ) from exc
        return tuple(
            record
            for record in records
            if isinstance(record, dict) and record.get("kind") == RECONCILIATION_RUN_KIND
        )

    def runs(
        self, scope: "Optional[Union[ReconciliationScope, str]]" = None
    ) -> "Tuple[ReconciliationRun, ...]":
        """Every recorded run, oldest first; optionally for one scope only.

        Rebuilt through :meth:`ReconciliationRun.from_record`, which re-derives
        the verdict from the discrepancy list rather than trusting the stored
        flag — so a record whose ``halt_trading`` was flipped to False raises
        here instead of quietly becoming an all-clear.
        """
        key = scope_key_of(scope) if scope is not None else None
        out = []
        for record in self._run_records():
            run = ReconciliationRun.from_record(record)
            if key is None or run.scope_key == key:
                out.append(run)
        return tuple(out)

    def recorded_run_ids(self) -> "Dict[str, int]":
        """``run_id -> ledger seq``, for auditing one specific run."""
        try:
            entries = self._ledger.read_entries()
        except LedgerError as exc:
            raise ReconciliationJournalError(
                f"reconciliation journal {self.path} could not be read: {exc}"
            ) from exc
        found: "Dict[str, int]" = {}
        for entry in entries:
            record = entry.record
            if isinstance(record, dict) and record.get("kind") == RECONCILIATION_RUN_KIND:
                run_id = record.get("run_id")
                if isinstance(run_id, str) and run_id:
                    found[run_id] = entry.seq
        return found

    def scopes(self) -> "Tuple[str, ...]":
        """Every scope key that has ever been reconciled, sorted."""
        return tuple(sorted({run.scope_key for run in self.runs()}))

    def last_run(
        self, scope: "Union[ReconciliationScope, str]"
    ) -> "Optional[ReconciliationRun]":
        runs = self.runs(scope)
        return runs[-1] if runs else None

    def verify(self) -> LedgerVerification:
        """Walk the underlying hash chain. Never raises — an unreadable
        journal is a failed verification, which is what an auditor needs to
        hear."""
        return self._ledger.verify()

    # ----------------------------------------------------------- halt queries

    def status_from_journal(
        self, scope: "Union[ReconciliationScope, str]"
    ) -> HaltStatus:
        """The authoritative halt status, derived from every recorded run.

        Bypasses the sidecar entirely. This is the definition; use it in an
        audit, and use :meth:`current_status` in a hot loop or a dashboard.
        """
        key = scope_key_of(scope)
        return HaltStatus.from_runs(key, self.runs(key))

    def all_statuses_from_journal(self) -> "Dict[str, HaltStatus]":
        by_scope: "Dict[str, list]" = {}
        for run in self.runs():
            by_scope.setdefault(run.scope_key, []).append(run)
        return {key: HaltStatus.from_runs(key, runs) for key, runs in sorted(by_scope.items())}

    def index_is_fresh(self) -> bool:
        """Whether the sidecar was written against the journal as it stands.

        Cheap: one small file read and one ``stat``. False means "rebuild
        before believing it", and every read path in this class does exactly
        that rather than returning a stale answer.
        """
        snapshot = self._index.read()
        if snapshot is None:
            return False
        return (
            snapshot.journal_path == str(self._ledger.path)
            and snapshot.journal_bytes == self._journal_bytes()
        )

    def current_status(self, scope: "Union[ReconciliationScope, str]") -> HaltStatus:
        """Are we currently halted on this scope, since when, and for what.

        Reads the sidecar when it is fresh (one small file, regardless of how
        long the history is) and falls back to deriving from the journal when
        it is not. A stale, missing or self-inconsistent cache costs a full
        derivation; it never costs a wrong answer.

        A scope with no recorded runs comes back
        ``ever_reconciled=False, halted=False`` — which is **not** an
        all-clear. See :class:`~reconcile.halt.HaltStatus`.
        """
        key = scope_key_of(scope)
        if self.index_is_fresh():
            snapshot = self._index.read()
            if snapshot is not None:
                return snapshot.statuses.get(key, HaltStatus(scope_key=key))
        return self.status_from_journal(key)

    def halted_scopes(self) -> "Tuple[str, ...]":
        """Every scope currently halted, sorted. The whole-system answer to
        "is anything halted right now?" without reading any run."""
        if self.index_is_fresh():
            snapshot = self._index.read()
            if snapshot is not None:
                return tuple(
                    sorted(key for key, status in snapshot.statuses.items() if status.halted)
                )
        return tuple(
            sorted(key for key, status in self.all_statuses_from_journal().items() if status.halted)
        )

    def index_agrees_with_journal(self) -> "Tuple[bool, str]":
        """Cross-check the cache against the record. ``(ok, reason)``.

        The sidecar is the only file here that can be rewritten, so it is the
        only one where a disagreement is possible without breaking the hash
        chain. This is how an auditor proves the halt light was telling the
        truth.
        """
        truth = self.all_statuses_from_journal()
        snapshot = self._index.read()
        if snapshot is None:
            return (not truth, "" if not truth else "halt index is missing or unreadable")
        cached = snapshot.statuses
        missing = sorted(set(truth) - set(cached))
        if missing:
            return (False, f"halt index is missing scope(s): {', '.join(missing)}")
        extra = sorted(set(cached) - set(truth))
        if extra:
            return (False, f"halt index has scope(s) with no recorded runs: {', '.join(extra)}")
        for key in sorted(truth):
            expected, actual = truth[key], cached[key]
            if expected.halted != actual.halted:
                return (
                    False,
                    f"halt index says {key} halted={actual.halted}; the journal says "
                    f"halted={expected.halted}",
                )
            if expected.halted_since != actual.halted_since:
                return (
                    False,
                    f"halt index says {key} halted since {actual.halted_since}; the journal "
                    f"says {expected.halted_since}",
                )
            if expected.latest_run_id != actual.latest_run_id:
                return (
                    False,
                    f"halt index says {key}'s latest run is {actual.latest_run_id}; the "
                    f"journal's latest is {expected.latest_run_id}",
                )
        return (True, "")

    def rebuild_index(self) -> "Dict[str, HaltStatus]":
        """Re-derive every scope's status from the journal and rewrite the
        sidecar. Safe to call at any time; the sidecar holds no fact the
        journal does not."""
        statuses = self.all_statuses_from_journal()
        self._write_index(statuses)
        return statuses

    def _write_index(self, statuses: "Mapping[str, HaltStatus]") -> None:
        self._index.write(
            statuses,
            journal_path=self._ledger.path,
            journal_bytes=self._journal_bytes(),
            journal_entries=len(self._run_records()),
        )

    # ----------------------------------------------------------------- writes

    def record(self, run: ReconciliationRun) -> LedgerEntry:
        """Append one reconciliation run. Refuses a duplicate or a backwards step.

        Both checks run before the write, and the write is the ledger's single
        ``O_APPEND`` path — so a refusal leaves the journal byte-for-byte
        unchanged, and an accepted run is fsynced before this returns. The
        halt sidecar is refreshed afterwards; if that refresh fails the run is
        already durably recorded and this says so, because an operator whose
        halt light stopped updating needs to know which of the two failed.

        Clean runs are recorded exactly like failing ones. A clean run is
        evidence: it bounds when a problem started, and without it silence
        cannot be told from "the check never ran".
        """
        if not isinstance(run, ReconciliationRun):
            raise ReconciliationJournalError(
                f"only ReconciliationRun records go in the reconciliation journal, got "
                f"{type(run).__name__}"
            )

        existing_ids = self.recorded_run_ids()
        if run.run_id in existing_ids:
            raise DuplicateReconciliationRun(
                f"run {run.run_id} is already recorded at ledger seq {existing_ids[run.run_id]}; "
                "a run is written once. If this is a genuinely new check, it has a later "
                "run_ts and therefore a different id — a record is never rewritten, and a "
                "later clean run is a new record, not a correction"
            )

        latest = self.last_run(run.scope_key)
        if latest is not None and run.run_ts < latest.run_ts:
            raise OutOfOrderReconciliationRun(
                f"{run.scope_key} already has a run at {latest.run_ts.isoformat()} "
                f"(id {latest.run_id}); refusing to record one timestamped "
                f"{run.run_ts.isoformat()}. Back-dating a run rewrites the halt history "
                "without editing a single existing record"
            )

        try:
            entry = self._ledger.append(run.as_record())
        except LedgerError as exc:
            raise ReconciliationJournalError(
                f"reconciliation run {run.run_id} ({run.scope_key} at "
                f"{run.run_ts.isoformat()}) could not be recorded: {exc}"
            ) from exc

        try:
            self.rebuild_index()
        except HaltIndexError as exc:
            raise HaltIndexError(
                f"reconciliation run {run.run_id} IS recorded (ledger seq {entry.seq}) but the "
                f"halt index could not be updated: {exc}. The record is intact; "
                "current_status() will fall back to deriving from the journal"
            ) from exc

        return entry

    def reconcile_and_record(
        self,
        our_fills: "Tuple[FillRecord, ...]",
        venue_fills: "Tuple[FillRecord, ...]",
        *,
        scope: ReconciliationScope,
        run_ts: "Optional[_dt.datetime]" = None,
        our_positions: "Optional[Dict[str, Decimal]]" = None,
        venue_positions: "Optional[Dict[str, Decimal]]" = None,
        qty_tolerance: "Optional[Tolerance]" = None,
        price_tolerance: "Optional[Tolerance]" = None,
        position_tolerance: "Optional[Tolerance]" = None,
    ) -> ReconciliationRun:
        """Run the SPEC §12 check and record it in one call.

        The one entry point that guarantees the record describes the check
        that actually happened: the counts are derived from the inputs
        compared here (:meth:`RunCounts.observed`), the tolerances recorded are
        the tolerances passed to the comparison, and the discrepancies are the
        comparison's own output, unmodified. A caller assembling a
        :class:`ReconciliationRun` by hand can get any of those wrong; this
        cannot.

        It changes nothing about what counts as a discrepancy — it calls
        ``reconcile.reconcile`` and stores what it returns.
        """
        if not isinstance(scope, ReconciliationScope):
            raise ReconciliationRecordError(
                f"scope must be a ReconciliationScope, got {type(scope).__name__}"
            )
        effective_our_positions = (
            our_positions if our_positions is not None else compute_position(our_fills)
        )
        effective_venue_positions = (
            venue_positions if venue_positions is not None else compute_position(venue_fills)
        )

        report = reconcile(
            our_fills,
            venue_fills,
            our_positions=effective_our_positions,
            venue_positions=effective_venue_positions,
            qty_tolerance=qty_tolerance,
            price_tolerance=price_tolerance,
            position_tolerance=position_tolerance,
        )

        run = ReconciliationRun(
            run_ts=run_ts if run_ts is not None else _dt.datetime.now(_dt.timezone.utc),
            scope=scope,
            counts=RunCounts.observed(
                tuple(our_fills),
                tuple(venue_fills),
                effective_our_positions,
                effective_venue_positions,
            ),
            report=report,
            tolerances=RunTolerances.of(qty_tolerance, price_tolerance, position_tolerance),
        )
        self.record(run)
        return run
