"""Filing the run to the system of record — and reporting what would not fit.

The interesting behaviour here is not the writes that succeed. It is
:data:`funnel.store.VERDICT_OUTCOMES`: ``public.verdicts.outcome`` is
constrained to ``victor|bench|cryo|graveyard``, so a **judged** tribute — the
best outcome the funnel can reach — has no row it can legally occupy. RULES §7
says every judged tribute is reported with its trial count, and the v1 schema
cannot yet hold that report.

The funnel's response is to say so, on every affected run, rather than to
coerce the outcome into a status the tribute does not hold. These tests pin
that behaviour so the gap stays visible until the schema closes it.
"""
from __future__ import annotations

import pytest

from funnel.rehearsal import honest_sweep, overfit_sweep, regime_failure_sweep
from funnel.store import NullStore, StoreReceipt, VERDICT_OUTCOMES
from tests.funnel.fakes import build_rig


def _run(tmp_path, sweep, tribute_id):
    rig = build_rig(tmp_path, sweep=sweep, tribute_id=tribute_id, with_store=True)
    return rig.run(), rig.supabase


# --- what gets written -------------------------------------------------------


def test_the_tribute_row_is_written_through_intake_and_nowhere_else(tmp_path):
    record, client = _run(tmp_path, honest_sweep(), "T-0901")
    rows = client.rows("tributes")
    assert len(rows) == 1
    assert rows[0]["id"] == "T-0901"
    assert rows[0]["mechanism"].startswith("Perpetual longs pay")
    assert rows[0]["manifest_path"].endswith("T-0901.md")


def test_every_registered_trial_is_mirrored(tmp_path):
    record, client = _run(tmp_path, honest_sweep(), "T-0902")
    rows = client.rows("trials")
    assert len(rows) == record.n_trials_registered == 5
    assert {r["mlflow_run_id"] for r in rows} == {t.run_id for t in record.trials}
    assert all(r["kind"] == "sweep_cell" for r in rows)
    assert all(r["tribute_id"] == "T-0902" for r in rows)


def test_the_trials_mirror_is_idempotent_and_cannot_inflate_anything(tmp_path):
    """``public.trials`` is a mirror for joins; N is read from MLflow (SPEC §3).

    Re-filing the same run must not double any row that could be mistaken for
    a count.
    """
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0903", with_store=True)
    record = rig.run()
    rig.funnel.config.store.file_run(
        record, family="carry", district="D1", git_sha="deadbee",
        data_start="2026-01-01", data_end="2026-01-31",
    )
    assert len(rig.supabase.rows("trials")) == 5


def test_each_transition_is_appended_to_the_lifecycle_log(tmp_path):
    _, client = _run(tmp_path, regime_failure_sweep(), "T-0904")
    rows = client.rows("lifecycle_events")
    assert [(r["from_status"], r["to_status"]) for r in rows] == [("in_arena", "cryo")]
    assert rows[0]["actor"] == "gamemaker"
    assert "regimes" in rows[0]["reason"]


@pytest.mark.parametrize(
    "sweep, outcome",
    [(regime_failure_sweep(), "cryo"), (overfit_sweep(), "graveyard")],
    ids=["cryo", "graveyard"],
)
def test_a_death_writes_a_verdict_row_with_its_trial_count(tmp_path, sweep, outcome):
    record, client = _run(tmp_path, sweep, "T-0905")
    rows = client.rows("verdicts")
    assert len(rows) == 1
    assert rows[0]["outcome"] == outcome
    assert rows[0]["n_trials"] == record.trial_count_after == 5  # RULES §7
    assert rows[0]["prosecutor_memo"] == "artifacts/T-0905/prosecution.memo.md"
    assert rows[0]["pbo"] is not None


# --- and what does not --------------------------------------------------------


def test_a_judged_tribute_now_gets_its_verdict_row(tmp_path):
    """The clean run is the one that used to go unrecorded.

    v1's CHECK admitted only victor|bench|cryo|graveyard, so every tribute that
    PASSED the gauntlet had its verdict refused — the successful runs were the
    ones missing from the system of record, which inverts RULES §7. The
    ``verdict_evidence`` migration (applied 2026-09-06) admits ``judged`` and
    ``VERDICT_OUTCOMES`` matches it; this test is the assertion that both sides
    moved, because moving only one relocates the refusal rather than fixing it.
    """
    record, client = _run(tmp_path, honest_sweep(), "T-0906")

    assert "judged" in VERDICT_OUTCOMES
    rows = client.rows("verdicts")
    assert len(rows) == 1
    assert rows[0]["outcome"] == "judged"
    assert rows[0]["n_trials"] == record.trial_count_after  # RULES §7

    assert "verdicts" not in dict(record.store_receipt.skipped)
    # The transition itself is still on the record and in the lifecycle log.
    assert [(r["from_status"], r["to_status"]) for r in client.rows("lifecycle_events")] == [
        ("in_arena", "judged")
    ]


def test_the_receipt_reports_the_counts_it_did_write(tmp_path):
    record, _ = _run(tmp_path, overfit_sweep(), "T-0907")
    assert record.store_receipt.written == {
        "trials": 5,
        "lifecycle_events": 1,
        "verdicts": 1,
    }


def test_a_tribute_that_died_before_the_sweep_files_no_trials(tmp_path):
    from funnel.rehearsal import audit_response

    rig = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0908",
        audit=audit_response(lookahead="FAIL"),
        with_store=True,
    )
    record = rig.run()
    assert rig.supabase.rows("trials") == []
    # No trial in scope means no legal verdicts row either (n_trials > 0).
    assert rig.supabase.rows("verdicts") == []
    assert "verdicts" in dict(record.store_receipt.skipped)
    assert rig.supabase.rows("lifecycle_events")[0]["to_status"] == "graveyard"


# --- the default ---------------------------------------------------------------


def test_without_a_store_the_record_is_the_artifact(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0909").run()
    assert isinstance(record.store_receipt, StoreReceipt)
    assert record.store_receipt.written == {}
    assert dict(record.store_receipt.skipped)["*"].startswith("no store configured")
    assert record.artifacts  # everything is still on the record


def test_the_null_store_registers_nothing(tmp_path):
    assert NullStore().register_tribute(object()) is None
