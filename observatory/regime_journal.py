"""The append-only regime-reading series (SPEC §13).

The Observatory's engine is stateless, and until this module existed its
readings were stored nowhere. That left three holes: the quarterly memo's
regime-history section could only render whatever a caller happened to hand
it, the visual layer had no regime series to draw, and — the one that
matters — nobody could ever audit **when the system believed a regime
changed**. A regime history reconstructed after the fact by re-running the
engine over old data is exactly the kind of after-the-fact story a reader of
the final paper would be right to distrust. This journal is the record that
makes it checkable.

**No new storage format.** Records go into ``village.ledger.AuditLedger`` —
the same hash-chained, ``O_APPEND`` JSONL ledger the pre-trade gate, the
paper adapter and ``bench.journal`` already write to, whose append-only
property is enforced and independently tested there (D-030 primitive 4).
Reusing it buys the same three things it bought the Bench: mutation is
*evident* (editing, deleting or reordering a reading breaks the chain and
:meth:`verify` says where), one chain can hold the whole story, and there is
no second append-only implementation to get subtly wrong.

**Immutability discipline — a reading, once written, is never revised.**

If the engine later disagrees about a past period — recalibrated thresholds,
a corrected input series, a backfill over data that arrived late — that
disagreement is a **NEW record with a later ``known_ts``**, never an edit to
the old one. Both readings stay in the series forever, and the pair is the
interesting artefact: it says the system changed its mind about that period,
and exactly when. Same doctrine as the append-only Ledger and DECISIONS.md.

Three refusals enforce it, on top of the ledger's own:

1. :class:`~observatory.errors.RegimeReadingRevision` — a record already
   exists for this ``(as_of, known_ts)``. Two different beliefs about the
   same period at the same instant of knowledge is a rewrite, not a changed
   mind; and an identical re-append silently double-counts that reading in
   everything downstream.
2. :class:`~observatory.errors.BackdatedRegimeReading` — ``known_ts`` may
   never precede a ``known_ts`` already in the journal. Backdating is how a
   regime history gets curated without anyone writing anything provably
   false. Readings for many different ``as_of`` periods may share one
   ``known_ts`` (that is what an honest backfill looks like: ninety periods
   all of which became known today), and that is allowed.
3. :class:`~observatory.timeseries.TwoTimestampViolation` — ``known_ts``
   before ``as_of``, refused at record construction
   (:mod:`observatory.regime_records`).

There is no update method and no delete method, and there is no file write
anywhere in this module: every byte goes out through ``AuditLedger``'s single
``O_APPEND`` path. ``tests/observatory/test_regime_journal.py`` scans this
source for the primitives that would be needed to do otherwise, and plants a
violation in a copy to prove the scan bites.

**The empty journal reads as "no history yet" — never as a regime.**

:meth:`records` and :meth:`readings` return ``()``; :meth:`latest` returns
``None``; :meth:`status` returns ``EMPTY`` with a note. Nothing in this
module has a default label, and ``calm`` in particular is a *measured*
verdict of this engine, not a fallback: a missing measurement that renders as
a measured calm is the single most dangerous thing this module could ship.
:meth:`status` distinguishes ``EMPTY`` ("the store works and truthfully holds
nothing yet") from ``UNAVAILABLE`` ("we could not read it"), because those are
different facts and collapsing them is how a broken series comes to render as
a quiet one — the same rule, and the same vocabulary, as
capitol/CONTRACT.md §3.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd

from observatory.engine import RegimeReading
from observatory.errors import (
    BackdatedRegimeReading,
    RegimeJournalError,
    RegimeReadingRevision,
    RegimeRecordError,
)
from observatory.regime_records import REGIME_READING_KIND, RegimeRecord
from observatory.timeseries import TwoTimestampViolation
from village.errors import LedgerError
from village.ledger import AuditLedger, LedgerVerification

#: Where the series lives by default. Under ``data/`` (gitignored) like every
#: other generated artefact; named once here so a writer and a reader in two
#: different processes cannot drift onto two different files.
DEFAULT_JOURNAL_PATH = Path("data/observatory/regime_readings.jsonl")

#: capitol/CONTRACT.md §3's three states, spelled the same way so the snapshot
#: exporter can pass one straight through into ``provenance.status``.
LIVE = "live"
EMPTY = "empty"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class HistoryStatus:
    """What the series can honestly say about itself right now.

    ``note`` is required whenever ``status`` is not ``LIVE`` — the reader of
    a memo or a dashboard is owed the reason, not a blank panel.
    """

    status: str
    count: int
    note: str = ""

    @property
    def has_history(self) -> bool:
        return self.status == LIVE and self.count > 0


def _require_utc(name: str, value: Any) -> pd.Timestamp:
    ts = value if isinstance(value, pd.Timestamp) else pd.Timestamp(value)
    if ts.tzinfo is None:
        raise RegimeJournalError(f"{name} must be tz-aware (UTC), got a naive timestamp {value!r}")
    return ts


class RegimeJournal:
    """Append-only, hash-chained series of Observatory regime readings.

    Reads re-read the file every time and cache nothing, exactly as
    ``AuditLedger`` re-reads its own tail: a second process that appended a
    reading this one did not know about is seen, rather than silently missed.
    At one record per evaluation that is the right trade.
    """

    def __init__(self, ledger: "Union[AuditLedger, str, Path]" = DEFAULT_JOURNAL_PATH) -> None:
        self._ledger = ledger if isinstance(ledger, AuditLedger) else AuditLedger(ledger)

    @property
    def ledger(self) -> AuditLedger:
        return self._ledger

    @property
    def path(self) -> Path:
        return self._ledger.path

    # ------------------------------------------------------------------ reads

    def _raw_records(self) -> "List[Dict[str, Any]]":
        try:
            return [
                record
                for record in self._ledger.read_records()
                if isinstance(record, dict) and record.get("kind") == REGIME_READING_KIND
            ]
        except LedgerError as exc:
            raise RegimeJournalError(
                f"regime journal {self.path} could not be read: {exc}"
            ) from exc

    def _all_records(self) -> "Tuple[RegimeRecord, ...]":
        """Every reading in the file, in the order it was written.

        Rebuilt through ``RegimeRecord.from_record``, which revalidates and
        recomputes the derived ``regime_id`` rather than trusting the stored
        one — so a record edited on disk raises here instead of quietly
        becoming a data point. It raises rather than skipping: a reading this
        module cannot vouch for must not silently shorten the history.
        """
        out = []
        for index, raw in enumerate(self._raw_records()):
            try:
                out.append(RegimeRecord.from_record(raw))
            except (RegimeRecordError, TwoTimestampViolation) as exc:
                raise RegimeJournalError(
                    f"regime journal {self.path} record {index} is not readable: {exc}"
                ) from exc
        return tuple(out)

    def records(
        self,
        *,
        start: "Optional[pd.Timestamp]" = None,
        end: "Optional[pd.Timestamp]" = None,
        known_by: "Optional[pd.Timestamp]" = None,
    ) -> "Tuple[RegimeRecord, ...]":
        """Readings within a window, **oldest first** by ``(as_of, known_ts)``.

        ``start`` / ``end`` bound ``as_of`` inclusively — the period the
        readings are about. Both default to unbounded.

        ``known_by`` bounds ``known_ts``: only readings the system actually
        held by that instant. **Omitting it is not neutral.** Without it you
        get every belief ever recorded about the window, including ones
        formed long afterwards — correct for a retrospective memo, and
        look-ahead for anything that simulates decisions taken at the time.
        This parameter is how a caller asks the question "what did we
        believe then?" rather than "what do we believe now about then?".

        An empty journal returns ``()``. So does a window with nothing in it.
        Neither is a regime, and neither is ``calm``.
        """
        if start is not None:
            start = _require_utc("start", start)
        if end is not None:
            end = _require_utc("end", end)
        if known_by is not None:
            known_by = _require_utc("known_by", known_by)
        if start is not None and end is not None and end < start:
            raise RegimeJournalError(f"window end {end!r} precedes start {start!r}")

        selected = [
            record
            for record in self._all_records()
            if (start is None or record.as_of >= start)
            and (end is None or record.as_of <= end)
            and (known_by is None or record.known_ts <= known_by)
        ]
        return tuple(sorted(selected, key=lambda r: (r.as_of, r.known_ts)))

    def readings(self, **window) -> "Tuple[RegimeReading, ...]":
        """:meth:`records`, downgraded to plain engine ``RegimeReading``s.

        For a caller that genuinely cannot take the record type. Lossy: the
        result no longer says when each reading became known, so a backfilled
        label is indistinguishable from a live one. The memo renderer takes
        records directly and shows that column — prefer :meth:`records`.
        """
        return tuple(record.reading() for record in self.records(**window))

    def latest(self, *, known_by: "Optional[pd.Timestamp]" = None) -> "Optional[RegimeRecord]":
        """The most recent reading by ``(as_of, known_ts)``, or ``None``.

        ``None`` means "no reading on record", and callers must render it as
        that. It does not mean ``calm``; this method will never invent a
        label, because a store that answers "calm" when it has never been
        written to would let a missing measurement pass for a measured one.
        """
        found = self.records(known_by=known_by)
        return found[-1] if found else None

    def status(self) -> HistoryStatus:
        """``LIVE`` / ``EMPTY`` / ``UNAVAILABLE`` — never raises.

        A caller assembling a memo section or a snapshot file needs an answer
        even when the file is corrupt, and "we could not read it" is an
        answer; a traceback is not. ``UNAVAILABLE`` also covers a journal
        whose hash chain does not verify: a tampered series must not render
        as a live one.
        """
        try:
            records = self._all_records()
        except RegimeJournalError as exc:
            return HistoryStatus(status=UNAVAILABLE, count=0, note=str(exc))

        verification = self._ledger.verify()
        if not verification.ok:
            return HistoryStatus(
                status=UNAVAILABLE,
                count=len(records),
                note=(
                    f"regime journal {self.path} does not verify: {verification.reason} — "
                    "a record was edited, deleted, reordered or forged after it was written"
                ),
            )
        if not records:
            return HistoryStatus(
                status=EMPTY,
                count=0,
                note=(
                    f"no regime readings recorded yet at {self.path}. The Observatory "
                    "engine is stateless; a reading exists in this series only once a "
                    "caller has evaluated a period and appended it. Render this as 'no "
                    "history yet' — it is not a regime, and it is not calm."
                ),
            )
        return HistoryStatus(status=LIVE, count=len(records))

    def verify(self) -> LedgerVerification:
        """Walk the underlying hash chain. Never raises."""
        return self._ledger.verify()

    # ----------------------------------------------------------------- writes

    def append(self, reading: RegimeReading, *, known_ts: pd.Timestamp) -> RegimeRecord:
        """Stamp an engine reading with when it became known and write it.

        ``known_ts`` is required and never defaulted to the wall clock: this
        module reads no clock, so "when we knew it" is a fact the caller
        states (from its run's own clock) and a test can control.
        """
        return self.append_record(RegimeRecord.from_reading(reading, known_ts=known_ts))

    def append_record(self, record: RegimeRecord) -> RegimeRecord:
        """Write one reading. Refuses a revision or a backdated ``known_ts``.

        The checks run before the write and the write is the ledger's single
        ``O_APPEND`` path, so a refusal leaves the journal byte-for-byte
        unchanged and an accepted reading is fsynced before this returns.
        """
        if not isinstance(record, RegimeRecord):
            raise RegimeJournalError(
                f"only RegimeRecord readings go in the regime journal, got "
                f"{type(record).__name__}"
            )

        existing = self._all_records()
        for previous in existing:
            if previous.as_of == record.as_of and previous.known_ts == record.known_ts:
                raise RegimeReadingRevision(
                    f"a reading for as_of={record.as_of.isoformat()} known at "
                    f"{record.known_ts.isoformat()} is already on record (label "
                    f"{previous.label!r}); a reading is never revised. If the engine now "
                    f"disagrees, append it as a NEW record with a later known_ts and let "
                    "both stand"
                )
        if existing:
            latest_known = max(previous.known_ts for previous in existing)
            if record.known_ts < latest_known:
                raise BackdatedRegimeReading(
                    f"the journal already holds a reading known at "
                    f"{latest_known.isoformat()}; refusing to insert one claiming to have "
                    f"been known at {record.known_ts.isoformat()}. known_ts only moves "
                    "forward, so the file's order is the order the system actually formed "
                    "its beliefs — backdating is how that record gets curated"
                )

        try:
            self._ledger.append(record.as_record())
        except LedgerError as exc:
            raise RegimeJournalError(
                f"regime reading as_of={record.as_of.isoformat()} could not be recorded: {exc}"
            ) from exc
        return record
