"""The append-only daily shadow record.

SPEC §9 says re-promotion from the Bench requires *benched shadow performance*,
not stale backtests. That makes the daily record a piece of evidence, and
evidence that can be edited after the fact is not evidence. So this module does
not define a new storage format: it writes :class:`~bench.records.ShadowDay`
records into ``village.ledger.AuditLedger`` — the same hash-chained, O_APPEND
JSONL ledger the pre-trade gate and the paper adapter already write to, and the
same one whose append-only property is enforced and independently tested there
(:mod:`village.ledger`, D-030 primitive 4).

Reusing it buys three things that a bespoke CSV would not:

* **Mutation is evident.** Editing, deleting or reordering a day breaks the
  chain, and ``verify()`` says exactly where. It does not make the file
  immutable — nothing in a process can do that — it makes a curated shadow
  record detectable, which is the property that matters when the record is
  about to be used to kill a strategy.
* **One chain can hold the whole story.** Point this journal at the adapter's
  ledger and the orders, the fills and the daily summaries interleave in one
  ordered, verifiable sequence — so "this day says we filled 14 orders" can be
  checked against the 14 order records that precede it. Reads filter on
  ``kind``, so sharing costs nothing.
* **No second append-only implementation to get subtly wrong.**

Two refusals on top of the ledger's own, both specific to a *daily* series:

1. **A day is written once** (:class:`~bench.errors.DuplicateShadowDay`).
   Re-running a day and appending it again would double-count it in every
   downstream statistic, and the duplicate is indistinguishable from a
   legitimate record once written.
2. **Days only move forward** (:class:`~bench.errors.OutOfOrderShadowDay`).
   Back-filling is how a record gets curated without anyone lying: the days
   that flatter a tribute are easy to reconstruct later, the ones that do not
   are easy to leave out. If a day was genuinely missed, that gap is itself a
   fact about the evidence — :mod:`bench.performance` counts it and
   :mod:`bench.exit` can refuse to propose an exit on a record with holes.

Both checks re-read the journal on every append, exactly as ``AuditLedger``
re-reads its own tail rather than caching it. That is O(n) per write and it is
the right trade at one write per tribute per day: a second process appending a
day this one did not know about is caught, rather than silently accepted.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple, Union

from bench.errors import DuplicateShadowDay, OutOfOrderShadowDay, ShadowJournalError
from bench.records import EXIT_PROPOSAL_KIND, SHADOW_DAY_KIND, ShadowDay
from village.errors import LedgerError
from village.ledger import AuditLedger, LedgerEntry, LedgerVerification


class ShadowJournal:
    """Append-only daily P&L records for benched tributes.

    One journal may hold many tributes; every read is filtered by
    ``tribute_id``. The ordering rule is per tribute, not global — two benched
    tributes writing their own days in their own order is normal, and a global
    rule would make one tribute's late write reject another's on-time one.
    """

    def __init__(self, ledger: "Union[AuditLedger, str, Path]") -> None:
        if ledger is None:
            raise ShadowJournalError(
                "a journal is required; a Bench with nowhere to write its daily record "
                "produces evidence that exists only in memory"
            )
        self._ledger = ledger if isinstance(ledger, AuditLedger) else AuditLedger(ledger)

    @property
    def ledger(self) -> AuditLedger:
        return self._ledger

    @property
    def path(self) -> Path:
        return self._ledger.path

    # ------------------------------------------------------------------ reads

    def _records(self) -> "Tuple[dict, ...]":
        try:
            return tuple(
                record
                for record in self._ledger.read_records()
                if isinstance(record, dict) and record.get("kind") == SHADOW_DAY_KIND
            )
        except LedgerError as exc:
            raise ShadowJournalError(f"shadow journal {self.path} could not be read: {exc}") from exc

    def days(self, tribute_id: str) -> "Tuple[ShadowDay, ...]":
        """Every recorded day for one tribute, oldest first.

        Rebuilt through :meth:`ShadowDay.from_record`, which recomputes the
        derived fields rather than trusting the stored ones — so a day whose
        ``net_pnl`` was edited to disagree with its components raises here
        instead of quietly becoming a data point.
        """
        return tuple(
            ShadowDay.from_record(record)
            for record in self._records()
            if record.get("tribute_id") == tribute_id
        )

    def tributes(self) -> "Tuple[str, ...]":
        return tuple(sorted({str(record.get("tribute_id", "")) for record in self._records()}))

    def last_date(self, tribute_id: str) -> "Optional[str]":
        """The latest date recorded for ``tribute_id``, or None if it has none."""
        dates = [
            str(record.get("date", ""))
            for record in self._records()
            if record.get("tribute_id") == tribute_id
        ]
        return max(dates) if dates else None

    def recorded_dates(self, tribute_id: str) -> "Dict[str, int]":
        """``date -> ledger seq`` for one tribute, for auditing a specific day."""
        found = {}
        try:
            entries = self._ledger.read_entries()
        except LedgerError as exc:  # pragma: no cover - covered by _records's path
            raise ShadowJournalError(f"shadow journal {self.path} could not be read: {exc}") from exc
        for entry in entries:
            record = entry.record
            if not isinstance(record, dict):  # pragma: no cover - ledger guarantees dicts
                continue
            if record.get("kind") == SHADOW_DAY_KIND and record.get("tribute_id") == tribute_id:
                found[str(record.get("date"))] = entry.seq
        return found

    def verify(self) -> LedgerVerification:
        """Walk the underlying hash chain. Never raises."""
        return self._ledger.verify()

    # ----------------------------------------------------------------- writes

    def append(self, day: ShadowDay) -> LedgerEntry:
        """Write one day. Refuses a duplicate or a backwards step.

        The checks run before the write, and the write is the ledger's own
        single ``O_APPEND`` path — so a refusal leaves the journal byte-for-byte
        unchanged, and an accepted day is fsynced before this returns.
        """
        if not isinstance(day, ShadowDay):
            raise ShadowJournalError(
                f"only ShadowDay records go in the shadow journal, got {type(day).__name__}"
            )

        existing = self.recorded_dates(day.tribute_id)
        if day.date in existing:
            raise DuplicateShadowDay(
                f"{day.tribute_id} already has a shadow record for {day.date} "
                f"(ledger seq {existing[day.date]}); a day is written once, because a second "
                "record for it double-counts that day everywhere downstream"
            )
        latest = max(existing) if existing else None
        if latest is not None and day.date < latest:
            raise OutOfOrderShadowDay(
                f"{day.tribute_id} already has a shadow record for {latest}; refusing to "
                f"back-fill {day.date}. A missed day stays missing and is counted as a gap "
                "in the evidence — back-filling is how a record gets curated"
            )

        try:
            return self._ledger.append(day.as_record())
        except LedgerError as exc:
            raise ShadowJournalError(
                f"shadow day {day.tribute_id} {day.date} could not be recorded: {exc}"
            ) from exc

    def record_proposal(self, proposal) -> LedgerEntry:
        """File a Bench-exit proposal into the same chain as its evidence.

        Deliberately duck-typed on ``as_record()`` rather than importing
        :mod:`bench.exit`: the journal's job is to write records, and a storage
        module that knows about the decision module is a storage module that
        will eventually want an opinion about the decision.

        The chain position is the point. A proposal appended here sits after
        every daily record that existed when it was filed and before every one
        appended later, so "the memo cited twelve days" is checkable against
        the twelve records preceding it. It is **not** an approval and it moves
        nothing — ``applied`` is False in the payload and this package has no
        code that sets it True.
        """
        try:
            payload = proposal.as_record()
        except AttributeError:
            raise ShadowJournalError(
                f"a proposal must provide as_record(), got {type(proposal).__name__}"
            ) from None
        if not isinstance(payload, dict) or payload.get("kind") != EXIT_PROPOSAL_KIND:
            raise ShadowJournalError(
                f"expected a {EXIT_PROPOSAL_KIND!r} record, got {payload!r}"
            )
        try:
            return self._ledger.append(payload)
        except LedgerError as exc:
            raise ShadowJournalError(f"exit proposal could not be recorded: {exc}") from exc

    def proposals(self, tribute_id: str) -> "Tuple[dict, ...]":
        """Every filed proposal for one tribute, oldest first, as written."""
        try:
            records = self._ledger.read_records()
        except LedgerError as exc:
            raise ShadowJournalError(f"shadow journal {self.path} could not be read: {exc}") from exc
        return tuple(
            record
            for record in records
            if isinstance(record, dict)
            and record.get("kind") == EXIT_PROPOSAL_KIND
            and record.get("tribute_id") == tribute_id
        )
