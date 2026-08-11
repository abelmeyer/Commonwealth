"""The append-only reconciliation journal.

The claim under test is the one the package previously could not make: a
halt-worthy discrepancy is written down, in a form that outlives the process
that found it and that cannot be quietly revised afterwards.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from reconcile import (
    DuplicateReconciliationRun,
    FillRecord,
    OutOfOrderReconciliationRun,
    ReconciliationJournal,
    ReconciliationJournalError,
    ReconciliationRecordError,
    ReconciliationRun,
    ReconciliationScope,
    Tolerance,
)
from village.ledger import AuditLedger

UTC = dt.timezone.utc
REPO_ROOT = Path(__file__).resolve().parents[2]


def scope(venue="kraken", pod="pod-a", hour=14):
    return ReconciliationScope(
        venue=venue,
        pod=pod,
        window_start=dt.datetime(2026, 8, 10, hour - 1, tzinfo=UTC),
        window_end=dt.datetime(2026, 8, 10, hour, tzinfo=UTC),
    )


def at(hour, minute=0):
    return dt.datetime(2026, 8, 10, hour, minute, tzinfo=UTC)


def fill(venue_fill_id, symbol="BTC-USD", side="buy", qty="1", price="100"):
    return FillRecord(
        venue_fill_id=venue_fill_id,
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        price=Decimal(price),
    )


@pytest.fixture
def journal(tmp_path):
    return ReconciliationJournal(tmp_path / "audit.jsonl")


def record_clean(journal, hour=14, scope_=None):
    return journal.reconcile_and_record(
        (fill("v1"),), (fill("v1"),), scope=scope_ or scope(), run_ts=at(hour)
    )


def record_dirty(journal, hour=15, scope_=None, qty="2"):
    return journal.reconcile_and_record(
        (fill("v1"),), (fill("v1", qty=qty),), scope=scope_ or scope(), run_ts=at(hour)
    )


# ------------------------------------------- (a) survives a process restart


def test_a_discrepancy_survives_a_real_process_restart(tmp_path):
    """The failing-if-wrong test for the whole package: a halt found in one
    process is still legible, with its detail intact, in another.

    A fresh interpreter is used rather than a second object in this one — the
    bug being guarded against is "the report existed only in memory", and only
    a new process proves it does not."""
    ledger_path = tmp_path / "audit.jsonl"

    writer = (
        "import datetime as dt\n"
        "from decimal import Decimal\n"
        "from reconcile import FillRecord, ReconciliationJournal, ReconciliationScope\n"
        "UTC = dt.timezone.utc\n"
        f"j = ReconciliationJournal({str(ledger_path)!r})\n"
        "s = ReconciliationScope('kraken', 'pod-a',\n"
        "    dt.datetime(2026, 8, 10, 13, tzinfo=UTC), dt.datetime(2026, 8, 10, 14, tzinfo=UTC))\n"
        "def f(i, q):\n"
        "    return FillRecord(venue_fill_id=i, symbol='BTC-USD', side='buy',\n"
        "                      qty=Decimal(q), price=Decimal('100'))\n"
        "j.reconcile_and_record((f('v1', '1'),), (f('v1', '2'),), scope=s,\n"
        "                       run_ts=dt.datetime(2026, 8, 10, 14, tzinfo=UTC))\n"
    )
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    completed = subprocess.run(
        [sys.executable, "-c", writer], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True
    )
    assert completed.returncode == 0, completed.stderr

    # A brand-new process (this one) opens the same path and asks the question.
    reopened = ReconciliationJournal(ledger_path)
    status = reopened.current_status("kraken/pod-a")

    assert status.halted is True
    assert status.halted_since == at(14)
    assert status.discrepancy_count == 2  # fill-level and position-level
    details = " | ".join(d.detail for d in status.discrepancies)
    assert "ours=1" in details and "venue=2" in details
    assert reopened.runs()[0].halt_trading is True
    assert reopened.verify().ok is True


def test_a_second_journal_object_on_the_same_path_sees_the_same_record(tmp_path):
    first = ReconciliationJournal(tmp_path / "audit.jsonl")
    record_dirty(first, hour=15)

    second = ReconciliationJournal(tmp_path / "audit.jsonl")

    assert second.current_status("kraken/pod-a").halted is True
    assert len(second.runs()) == 1


# ---------------------------------- (b) a clean run is recorded, and is not silence


def test_a_clean_run_is_recorded_and_is_distinguishable_from_no_run(journal):
    """Storing only failures makes silence ambiguous between "we checked and
    it matched" and "the check never ran" — opposite situations."""
    before = journal.current_status("kraken/pod-a")

    assert before.ever_reconciled is False
    assert before.halted is False
    assert journal.runs() == ()
    assert "NEVER RECONCILED" in before.summary()

    record_clean(journal, hour=14)
    after = journal.current_status("kraken/pod-a")

    assert after.ever_reconciled is True
    assert after.halted is False
    assert after.total_runs == 1
    assert after.latest_run_ts == at(14)
    assert after.last_clean_run_ts == at(14)
    assert len(journal.runs()) == 1


def test_a_clean_run_records_what_it_compared_and_under_what_tolerance(journal):
    journal.reconcile_and_record(
        (fill("v1"), fill("v2")),
        (fill("v1"), fill("v2")),
        scope=scope(),
        run_ts=at(14),
        position_tolerance=Tolerance(Decimal("0.001"), reason="venue rounds to 1e-3"),
    )

    stored = journal.runs()[0]

    assert stored.clean is True
    assert stored.counts.our_fills == stored.counts.venue_fills == 2
    assert stored.counts.our_positions == stored.counts.venue_positions == 1
    assert stored.tolerances.position.value == Decimal("0.001")
    assert stored.tolerances.position.reason == "venue rounds to 1e-3"
    assert stored.tolerances.all_exact is False


def test_the_recorded_verdict_is_the_one_reconcile_computed(journal):
    """Persistence must not change what counts as a discrepancy."""
    from reconcile import reconcile

    ours = (fill("v1"), fill("v2", qty="2"))
    theirs = (fill("v1", side="sell"), fill("v2", qty="2"))
    in_memory = reconcile(ours, theirs)

    recorded = journal.reconcile_and_record(ours, theirs, scope=scope(), run_ts=at(14))

    assert recorded.report.to_dict() == in_memory.to_dict()
    assert journal.runs()[0].discrepancies == in_memory.discrepancies


# ------------------------------------------- (c) a record cannot be mutated


def test_an_identical_run_cannot_be_written_twice(journal):
    run = record_dirty(journal, hour=15)

    with pytest.raises(DuplicateReconciliationRun) as excinfo:
        journal.record(run)

    assert "written once" in str(excinfo.value)
    assert len(journal.runs()) == 1


def test_a_run_cannot_be_back_dated_behind_an_existing_one(journal):
    """The one way to rewrite the halt history without touching a byte of an
    existing record: slip a clean run in behind a dirty one."""
    record_dirty(journal, hour=15)

    with pytest.raises(OutOfOrderReconciliationRun) as excinfo:
        record_clean(journal, hour=14)

    assert "Back-dating" in str(excinfo.value)
    assert journal.current_status("kraken/pod-a").halted is True


def test_a_refused_write_leaves_the_journal_byte_for_byte_unchanged(journal):
    run = record_dirty(journal, hour=15)
    before = journal.path.read_bytes()

    with pytest.raises(DuplicateReconciliationRun):
        journal.record(run)
    with pytest.raises(OutOfOrderReconciliationRun):
        record_clean(journal, hour=14)

    assert journal.path.read_bytes() == before


def test_earlier_bytes_are_never_rewritten_by_a_later_run(journal):
    record_clean(journal, hour=14)
    prefix = journal.path.read_bytes()

    record_dirty(journal, hour=15)
    record_clean(journal, hour=16)

    assert journal.path.read_bytes().startswith(prefix)


def test_editing_a_recorded_run_on_disk_breaks_the_chain_and_says_where(journal):
    record_dirty(journal, hour=15)
    record_clean(journal, hour=16)
    assert journal.verify().ok is True

    lines = journal.path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["record"]["summary"] = "kraken/pod-a clean at 2026-08-10T15:00:00+00:00"
    lines[0] = json.dumps(first, sort_keys=True, separators=(",", ":"))
    journal.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    verification = journal.verify()

    assert verification.ok is False
    assert verification.broken_at == 0
    assert "modified after it was written" in verification.reason


def test_a_halt_flag_flipped_on_disk_raises_rather_than_reading_as_an_all_clear(journal):
    record_dirty(journal, hour=15)

    line = json.loads(journal.path.read_text(encoding="utf-8").splitlines()[0])
    line["record"]["halt_trading"] = False
    line["record"]["clean"] = True
    line["record"]["discrepancy_count"] = 0
    journal.path.write_text(
        json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    with pytest.raises(ReconciliationRecordError):
        journal.runs()
    with pytest.raises(ReconciliationRecordError):
        journal.status_from_journal("kraken/pod-a")
    assert journal.verify().ok is False


def test_the_journal_refuses_to_extend_a_chain_that_is_already_broken(journal):
    record_dirty(journal, hour=15)
    journal.path.write_text(
        journal.path.read_text(encoding="utf-8").replace("quantity_mismatch", "price_mismatch"),
        encoding="utf-8",
    )

    with pytest.raises(ReconciliationJournalError):
        record_clean(journal, hour=16)


def test_there_is_no_write_path_that_is_not_an_append(journal):
    """The positive half of the append-only claim: this module never opens a
    file itself — every record goes through the ledger's single ``O_APPEND``
    write, whose guarantee is enforced and tested in ``village/``."""
    source = (REPO_ROOT / "reconcile" / "journal.py").read_text(encoding="utf-8")

    assert "os.open(" not in source
    assert "os.remove" not in source
    assert ".unlink(" not in source
    assert "AuditLedger" in source


# ----------------------------------------------------------- shared chains


def test_runs_ignore_records_of_other_kinds_in_a_shared_ledger(tmp_path):
    """One chain can hold the orders, the fills and the reconciliations; reads
    filter on ``kind`` so sharing costs nothing."""
    ledger = AuditLedger(tmp_path / "audit.jsonl")
    ledger.append({"kind": "village_gate_decision", "decision": "ALLOW"})
    journal = ReconciliationJournal(ledger)
    record_dirty(journal, hour=15)
    ledger.append({"kind": "village_gate_decision", "decision": "DENY"})

    assert len(journal.runs()) == 1
    assert journal.current_status("kraken/pod-a").halted is True
    assert len(ledger.read_records()) == 3
    assert journal.verify().ok is True


def test_a_run_lands_in_the_same_chain_as_the_orders_that_preceded_it(tmp_path):
    ledger = AuditLedger(tmp_path / "audit.jsonl")
    ledger.append({"kind": "village_gate_decision", "decision": "ALLOW"})
    journal = ReconciliationJournal(ledger)
    run = record_dirty(journal, hour=15)

    assert journal.recorded_run_ids()[run.run_id] == 1


# --------------------------------------------------------------- wiring


def test_the_halt_index_cannot_be_the_journal_itself(tmp_path):
    path = tmp_path / "audit.jsonl"

    with pytest.raises(ReconciliationJournalError) as excinfo:
        ReconciliationJournal(path, halt_index=path)

    assert "cannot be the same file" in str(excinfo.value)


def test_a_journal_with_nowhere_to_write_is_refused():
    with pytest.raises(ReconciliationJournalError) as excinfo:
        ReconciliationJournal(None)

    assert "only in memory" in str(excinfo.value)


def test_only_reconciliation_runs_go_in(journal):
    with pytest.raises(ReconciliationJournalError):
        journal.record({"kind": "reconciliation_run"})


def test_a_scope_is_required_to_be_a_scope(journal):
    with pytest.raises(ReconciliationRecordError):
        journal.reconcile_and_record((), (), scope="kraken/pod-a", run_ts=at(14))


def test_the_run_timestamp_defaults_to_now_and_is_utc(journal):
    before = dt.datetime.now(UTC)
    run = journal.reconcile_and_record((fill("v1"),), (fill("v1"),), scope=scope())
    after = dt.datetime.now(UTC)

    assert before <= run.run_ts <= after
    assert run.run_ts.tzinfo is not None


def test_explicit_positions_are_reconciled_and_counted(journal):
    run = journal.reconcile_and_record(
        (fill("v1"),),
        (fill("v1"),),
        scope=scope(),
        run_ts=at(14),
        our_positions={"BTC-USD": Decimal("1"), "ETH-USD": Decimal("3")},
        venue_positions={"BTC-USD": Decimal("1"), "ETH-USD": Decimal("4")},
    )

    assert run.halt_trading is True
    assert run.counts.our_positions == run.counts.venue_positions == 2
    assert any("ETH-USD" in d.detail for d in run.discrepancies)
