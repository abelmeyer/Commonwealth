"""The audit ledger is append-only, and these tests prove it (D-030 primitive 4).

"Append-only" is a claim, so it is broken into claims a test can actually
settle:

1. Appending never disturbs bytes already written — snapshot the file, append
   more (from a second instance, too), assert the old bytes are still a prefix.
2. The writer has no other mode. The ``O_APPEND``-only property is enforced by
   source scan in ``test_no_execution_capability.py``; here we check the
   observable half — reopening an existing ledger extends it rather than
   truncating it, including across a process-like restart.
3. Editing history is *detectable*. In-process code cannot stop someone with a
   text editor, so the ledger makes tampering evident instead: every mutation a
   text editor could make — edit, delete, reorder, forge, truncate the head —
   breaks the hash chain, and ``verify()`` names the record where it broke.
4. A broken chain stops new appends, so a tampered ledger cannot be quietly
   extended into a plausible-looking one.
"""
from __future__ import annotations

import json

import pytest

from village.errors import LedgerError, LedgerTampered
from village.ledger import GENESIS_HASH, AuditLedger


def records(count, start=0):
    return [{"kind": "gate_decision", "order_id": f"ord-{i}", "allowed": False} for i in range(start, start + count)]


def test_append_and_read_round_trip(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")

    for record in records(3):
        ledger.append(record)

    stored = ledger.read_records()
    assert [r["order_id"] for r in stored] == ["ord-0", "ord-1", "ord-2"]
    assert ledger.verify().ok


def test_the_ledger_creates_its_parent_directory(tmp_path):
    ledger = AuditLedger(tmp_path / "nested" / "deeper" / "audit.jsonl")

    ledger.append({"kind": "gate_decision"})

    assert ledger.verify().ok
    assert len(ledger.read_records()) == 1


def test_first_record_chains_to_genesis(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")

    entry = ledger.append({"kind": "gate_decision"})

    assert entry.seq == 0
    assert entry.prev_hash == GENESIS_HASH


def test_earlier_bytes_are_never_disturbed(tmp_path):
    """The core append-only assertion, made on the bytes themselves."""
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(3):
        ledger.append(record)

    prefix = path.read_bytes()

    for record in records(3, start=3):
        ledger.append(record)

    assert path.read_bytes().startswith(prefix)
    assert path.read_bytes() != prefix
    assert ledger.verify().ok


def test_a_second_instance_extends_rather_than_truncates(tmp_path):
    """Stands in for a process restart, and for a second writer on the same
    file. Opening an existing ledger must never empty it."""
    path = tmp_path / "audit.jsonl"
    AuditLedger(path).append({"kind": "gate_decision", "order_id": "first"})
    prefix = path.read_bytes()

    second = AuditLedger(path)
    second.append({"kind": "gate_decision", "order_id": "second"})

    assert path.read_bytes().startswith(prefix)
    assert [r["order_id"] for r in second.read_records()] == ["first", "second"]
    assert second.verify().ok


def test_interleaved_writers_keep_one_valid_chain(tmp_path):
    path = tmp_path / "audit.jsonl"
    a, b = AuditLedger(path), AuditLedger(path)

    a.append({"writer": "a", "n": 0})
    b.append({"writer": "b", "n": 1})
    a.append({"writer": "a", "n": 2})
    b.append({"writer": "b", "n": 3})

    assert [r["n"] for r in a.read_records()] == [0, 1, 2, 3]
    assert a.verify().ok


def test_sequence_numbers_are_contiguous(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")
    for record in records(5):
        ledger.append(record)

    assert [e.seq for e in ledger.read_entries()] == [0, 1, 2, 3, 4]


# ------------------------------------------------------- tamper detection


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_editing_a_record_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(3):
        ledger.append(record)

    lines = _lines(path)
    tampered = json.loads(lines[1])
    tampered["record"]["allowed"] = True  # the edit somebody would actually make
    lines[1] = json.dumps(tampered, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = ledger.verify()

    assert result.ok is False
    assert result.broken_at == 1
    assert "modified" in result.reason


def test_deleting_a_record_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(3):
        ledger.append(record)

    lines = _lines(path)
    del lines[1]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = ledger.verify()

    assert result.ok is False
    assert result.broken_at == 1


def test_deleting_the_first_record_is_detected(tmp_path):
    """Trimming the head is the cheapest way to hide the start of a session."""
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(3):
        ledger.append(record)

    lines = _lines(path)
    path.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")

    result = ledger.verify()

    assert result.ok is False
    assert result.broken_at == 0


def test_reordering_records_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(3):
        ledger.append(record)

    lines = _lines(path)
    lines[0], lines[1] = lines[1], lines[0]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert ledger.verify().ok is False


def test_a_forged_appended_record_is_detected(tmp_path):
    """Someone appending a well-formed-looking line by hand cannot know the
    chain hash they would need, and guessing one is what sha256 is for."""
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    ledger.append({"kind": "gate_decision", "order_id": "real"})

    forged = {
        "seq": 1,
        "prev_hash": "0" * 64,
        "record": {"kind": "gate_decision", "order_id": "forged", "allowed": True},
        "v": 1,
        "record_hash": "f" * 64,
    }
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(forged) + "\n")

    result = ledger.verify()

    assert result.ok is False
    assert result.broken_at == 1


def test_a_corrupt_line_fails_verification_rather_than_being_skipped(tmp_path):
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    ledger.append({"kind": "gate_decision"})
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("{not json at all\n")

    result = ledger.verify()

    assert result.ok is False
    assert "JSON" in result.reason


def test_a_tampered_ledger_refuses_further_appends(tmp_path):
    """Otherwise a tampered ledger quietly becomes a plausible one again."""
    path = tmp_path / "audit.jsonl"
    ledger = AuditLedger(path)
    for record in records(2):
        ledger.append(record)

    lines = _lines(path)
    tampered = json.loads(lines[-1])
    tampered["record"]["allowed"] = True
    lines[-1] = json.dumps(tampered, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(LedgerTampered):
        ledger.append({"kind": "gate_decision", "order_id": "after-tamper"})


def test_append_rejects_an_unserialisable_record(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")

    with pytest.raises(LedgerError):
        ledger.append({"when": object()})

    assert ledger.read_records() == []


def test_append_rejects_nan(tmp_path):
    """Bare ``NaN`` is not JSON. A record nobody can re-read is not an audit
    record, so it is refused at write time rather than discovered at audit time."""
    ledger = AuditLedger(tmp_path / "audit.jsonl")

    with pytest.raises(LedgerError):
        ledger.append({"quantity": float("nan")})


def test_append_rejects_a_non_mapping(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")

    with pytest.raises(LedgerError):
        ledger.append(["not", "a", "mapping"])


def test_append_to_an_impossible_path_raises_rather_than_silently_dropping(tmp_path):
    directory = tmp_path / "audit.jsonl"
    directory.mkdir()
    ledger = AuditLedger(directory)

    with pytest.raises(LedgerError):
        ledger.append({"kind": "gate_decision"})


def test_verify_on_an_empty_ledger_is_ok(tmp_path):
    result = AuditLedger(tmp_path / "audit.jsonl").verify()

    assert result.ok is True
    assert result.entries == 0


def test_verify_never_raises_on_a_broken_file(tmp_path):
    """An auditor asking "is this intact?" must always get an answer."""
    path = tmp_path / "audit.jsonl"
    path.write_bytes(b"\xff\xfe not even text\n")

    result = AuditLedger(path).verify()

    assert result.ok is False
    assert result.reason
