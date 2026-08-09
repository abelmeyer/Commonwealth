"""Primitive 4 — the append-only audit ledger.

SPEC §12 / D-030: "a full **audit ledger** (append-only) of every order, fill,
and gate decision." This module implements the gate-decision half; fills join
the same chain when the execution shell lands, using :meth:`AuditLedger.append`
with a different ``kind``.

Append-only is claimed by a lot of log files that are merely *usually* appended
to. Here it means three separate, independently testable things:

1. **The writer cannot do anything else.** Every write goes through a single
   ``os.open`` with ``O_WRONLY | O_APPEND | O_CREAT``, then ``os.write``.
   ``O_APPEND``
   makes the kernel place every write at the current end of file, so there is
   no seek to get wrong and no interleaving hazard between two writers. The
   module never opens a path for writing any other way: no truncating open,
   no read-write open, no seek, no unlink, no rename.
   ``tests/village/test_no_execution_capability.py`` enforces that by scanning
   this source, and proves the scan bites by planting a violation in a copy.
2. **Earlier bytes never change.** ``tests/village/test_ledger.py`` snapshots
   the file's bytes, appends more records (including from a second
   ``AuditLedger`` instance), and asserts the earlier bytes are still a prefix.
3. **After-the-fact edits are detectable.** Each record carries ``seq`` and the
   hash of the record before it, and hashes that pair together with its own
   payload. Editing, deleting, reordering or forging a record breaks the chain
   at that point, and :meth:`AuditLedger.verify` says exactly where.

The chain does not make the file *immutable* — anyone with write access to the
disk can overwrite it, and no in-process code can prevent that. It makes
mutation **evident**, which is the property an audit trail actually needs: the
question "was this record written at the time it claims, in the order it
claims?" gets a checkable answer.

Format: one JSON object per line (JSONL), so a truncated final write costs at
most the last record and every other line stays parseable.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union

from village.errors import LedgerError, LedgerTampered

#: ``prev_hash`` of the first record. Any value but this in record 0 means the
#: head of the ledger was removed.
GENESIS_HASH = "0" * 64

LEDGER_VERSION = 1


def canonical_json(payload: "Mapping[str, Any]") -> str:
    """Deterministic JSON: sorted keys, no whitespace, no NaN/Infinity.

    ``allow_nan=False`` matters — Python's default emits bare ``NaN``, which is
    not JSON, cannot be re-read by a strict parser, and would put a record into
    the chain that nobody can verify later.
    """
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def _hash_record(seq: int, prev_hash: str, record: "Mapping[str, Any]") -> str:
    envelope = {"seq": seq, "prev_hash": prev_hash, "record": record, "v": LEDGER_VERSION}
    return hashlib.sha256(canonical_json(envelope).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    """One verified line of the ledger."""

    seq: int
    prev_hash: str
    record: "Dict[str, Any]"
    record_hash: str

    def as_line(self) -> str:
        return canonical_json(
            {
                "seq": self.seq,
                "prev_hash": self.prev_hash,
                "record": self.record,
                "v": LEDGER_VERSION,
                "record_hash": self.record_hash,
            }
        )


@dataclass(frozen=True)
class LedgerVerification:
    """Result of :meth:`AuditLedger.verify`."""

    ok: bool
    entries: int
    reason: str = ""
    broken_at: "Optional[int]" = None


class AuditLedger:
    """Append-only, hash-chained JSONL record of gate decisions.

    The ledger keeps no open handle between calls and caches no tail: the
    previous hash is re-read from disk on every append. That is slower than an
    in-memory tail and it is the right trade — it means a second writer (a
    restarted process, a second pod, a manual entry) cannot silently fork the
    chain, and that a chain already broken on disk is caught at the next append
    rather than at the next audit.
    """

    def __init__(self, path: "Union[str, Path]") -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    # ---------------------------------------------------------------- reads

    def _read_lines(self) -> "List[str]":
        try:
            with open(str(self._path), "r", encoding="utf-8") as handle:
                return [line for line in handle.read().splitlines() if line.strip()]
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise LedgerError(f"audit ledger {self._path} could not be read: {exc}") from exc
        except UnicodeDecodeError as exc:
            raise LedgerError(f"audit ledger {self._path} is not valid UTF-8: {exc}") from exc

    def read_entries(self) -> "List[LedgerEntry]":
        """Parse every line. Raises :class:`LedgerError` on a malformed line."""
        entries = []
        for index, line in enumerate(self._read_lines()):
            try:
                loaded = json.loads(line)
            except ValueError as exc:
                raise LedgerError(f"audit ledger line {index} is not valid JSON: {exc}") from exc
            if not isinstance(loaded, dict):
                raise LedgerError(f"audit ledger line {index} is not a JSON object")
            missing = {"seq", "prev_hash", "record", "record_hash"} - set(loaded)
            if missing:
                raise LedgerError(
                    f"audit ledger line {index} is missing field(s): {', '.join(sorted(missing))}"
                )
            if not isinstance(loaded["record"], dict):
                raise LedgerError(f"audit ledger line {index} has a non-object record")
            entries.append(
                LedgerEntry(
                    seq=loaded["seq"],
                    prev_hash=loaded["prev_hash"],
                    record=loaded["record"],
                    record_hash=loaded["record_hash"],
                )
            )
        return entries

    def read_records(self) -> "List[Dict[str, Any]]":
        return [entry.record for entry in self.read_entries()]

    def verify(self) -> LedgerVerification:
        """Walk the chain. Never raises — an unreadable ledger is a failed
        verification, which is the same thing an auditor needs to hear."""
        try:
            entries = self.read_entries()
        except LedgerError as exc:
            return LedgerVerification(ok=False, entries=0, reason=str(exc), broken_at=None)

        expected_prev = GENESIS_HASH
        for position, entry in enumerate(entries):
            if entry.seq != position:
                return LedgerVerification(
                    ok=False,
                    entries=len(entries),
                    reason=f"sequence break: line {position} claims seq {entry.seq}",
                    broken_at=position,
                )
            if entry.prev_hash != expected_prev:
                return LedgerVerification(
                    ok=False,
                    entries=len(entries),
                    reason=(
                        f"chain break at seq {entry.seq}: prev_hash {entry.prev_hash!r} "
                        f"does not match the preceding record hash {expected_prev!r}"
                    ),
                    broken_at=position,
                )
            try:
                recomputed = _hash_record(entry.seq, entry.prev_hash, entry.record)
            except (ValueError, TypeError) as exc:
                return LedgerVerification(
                    ok=False,
                    entries=len(entries),
                    reason=f"record at seq {entry.seq} cannot be hashed: {exc}",
                    broken_at=position,
                )
            if recomputed != entry.record_hash:
                return LedgerVerification(
                    ok=False,
                    entries=len(entries),
                    reason=f"record at seq {entry.seq} was modified after it was written",
                    broken_at=position,
                )
            expected_prev = entry.record_hash

        return LedgerVerification(ok=True, entries=len(entries))

    def _tail(self) -> "Tuple[int, str]":
        """``(next_seq, prev_hash)``, refusing to extend a broken chain."""
        entries = self.read_entries()
        if not entries:
            return 0, GENESIS_HASH
        last = entries[-1]
        if last.seq != len(entries) - 1:
            raise LedgerTampered(
                f"audit ledger {self._path} has a sequence break at its tail "
                f"(last seq {last.seq}, {len(entries)} lines) — refusing to append"
            )
        recomputed = _hash_record(last.seq, last.prev_hash, last.record)
        if recomputed != last.record_hash:
            raise LedgerTampered(
                f"audit ledger {self._path} tail record (seq {last.seq}) was modified "
                "after it was written — refusing to append"
            )
        return last.seq + 1, last.record_hash

    # --------------------------------------------------------------- writes

    def append(self, record: "Mapping[str, Any]") -> LedgerEntry:
        """Append one record and return the entry as written.

        Raises :class:`LedgerError` if the record is not JSON-serialisable, if
        the existing chain is broken, or if the write fails for any reason. The
        gate turns that raise into a DENY: an unrecordable decision is not a
        decision we may act on.
        """
        if not isinstance(record, MappingABC):
            raise LedgerError(f"ledger record must be a mapping, got {type(record).__name__}")

        next_seq, prev_hash = self._tail()
        payload = dict(record)
        try:
            record_hash = _hash_record(next_seq, prev_hash, payload)
        except (ValueError, TypeError) as exc:
            raise LedgerError(f"ledger record is not serialisable: {exc}") from exc

        entry = LedgerEntry(
            seq=next_seq, prev_hash=prev_hash, record=payload, record_hash=record_hash
        )
        self._append_line(entry.as_line())
        return entry

    def _append_line(self, line: str) -> None:
        """The only write in this package.

        ``O_APPEND`` is the whole mechanism: the kernel positions every write
        at end-of-file atomically, so this cannot overwrite an existing record
        even if two processes write at the same instant. ``O_CREAT`` is paired
        with no truncate flag, so opening an existing ledger never empties it.
        """
        data = (line + "\n").encode("utf-8")
        try:
            parent = self._path.parent
            if str(parent) and not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self._path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        except OSError as exc:
            raise LedgerError(f"audit ledger {self._path} could not be opened: {exc}") from exc
        try:
            written = os.write(fd, data)
            if written != len(data):  # pragma: no cover - short write on a regular file
                raise LedgerError(
                    f"audit ledger {self._path} short write: {written} of {len(data)} bytes"
                )
            os.fsync(fd)
        except OSError as exc:
            raise LedgerError(f"audit ledger {self._path} could not be written: {exc}") from exc
        finally:
            os.close(fd)
