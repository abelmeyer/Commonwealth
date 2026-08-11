"""Is the system halted right now, since when, and for what?

A halt that requires scanning history to discover is a halt someone will
miss, so the answer has to be one cheap call — and it has to stay right
across a sequence of dirty, clean and dirty-again runs, which is where a
naive "first failure I can find" implementation gets the ``since`` wrong by
hours.
"""
import datetime as dt
import json
from decimal import Decimal

import pytest

from reconcile import (
    Discrepancy,
    DiscrepancyCategory,
    FillRecord,
    HaltIndex,
    HaltStatus,
    ReconciliationJournal,
    ReconciliationRecordError,
    ReconciliationScope,
)

UTC = dt.timezone.utc


def scope(venue="kraken", pod="pod-a"):
    return ReconciliationScope(
        venue=venue,
        pod=pod,
        window_start=dt.datetime(2026, 8, 10, 13, tzinfo=UTC),
        window_end=dt.datetime(2026, 8, 10, 14, tzinfo=UTC),
    )


def at(hour):
    return dt.datetime(2026, 8, 10, hour, tzinfo=UTC)


def fill(venue_fill_id="v1", qty="1"):
    return FillRecord(
        venue_fill_id=venue_fill_id,
        symbol="BTC-USD",
        side="buy",
        qty=Decimal(qty),
        price=Decimal("100"),
    )


@pytest.fixture
def journal(tmp_path):
    return ReconciliationJournal(tmp_path / "audit.jsonl")


def clean(journal, hour, scope_=None):
    return journal.reconcile_and_record(
        (fill(),), (fill(),), scope=scope_ or scope(), run_ts=at(hour)
    )


def dirty(journal, hour, scope_=None, qty="2"):
    return journal.reconcile_and_record(
        (fill(),), (fill(qty=qty),), scope=scope_ or scope(), run_ts=at(hour)
    )


# ------------------------------------------ (d) dirty -> clean -> dirty


def test_the_halt_query_is_right_across_dirty_clean_dirty(journal):
    """The sequence that breaks the obvious implementation. The clean run in
    the middle is evidence that whatever the first run found stopped
    disagreeing; dating the second halt from the first would misreport how
    long the system has been broken."""
    key = "kraken/pod-a"

    dirty(journal, 14)
    first = journal.current_status(key)
    assert first.halted is True
    assert first.halted_since == at(14)
    assert first.consecutive_halting_runs == 1
    assert first.last_clean_run_ts is None

    clean(journal, 15)
    middle = journal.current_status(key)
    assert middle.halted is False
    assert middle.halted_since is None
    assert middle.consecutive_halting_runs == 0
    assert middle.last_clean_run_ts == at(15)
    assert middle.discrepancies == ()

    dirty(journal, 16)
    second = journal.current_status(key)
    assert second.halted is True
    assert second.halted_since == at(16), "a new halt is dated from the new failure"
    assert second.consecutive_halting_runs == 1
    assert second.last_clean_run_ts == at(15)
    assert second.total_runs == 3

    assert journal.status_from_journal(key) == second, "the cache agrees with the record"


def test_an_unbroken_stretch_of_failures_is_dated_from_its_first(journal):
    clean(journal, 13)
    dirty(journal, 14)
    dirty(journal, 15, qty="3")
    dirty(journal, 16, qty="4")

    status = journal.current_status("kraken/pod-a")

    assert status.halted is True
    assert status.halted_since == at(14)
    assert status.consecutive_halting_runs == 3
    assert status.last_clean_run_ts == at(13)
    assert status.latest_run_ts == at(16)
    assert "venue=4" in " | ".join(d.detail for d in status.discrepancies)


def test_the_status_carries_the_fully_specific_detail_not_just_a_category(journal):
    dirty(journal, 14)

    status = journal.current_status("kraken/pod-a")

    assert status.discrepancy_count == 2
    assert status.category_counts() == {"quantity_mismatch": 2}
    for discrepancy in status.discrepancies:
        assert "ours=1" in discrepancy.detail
        assert "venue=2" in discrepancy.detail
    assert "HALTED since 2026-08-10T14:00:00+00:00" in status.summary()


# ----------------------------------------------------------- scope isolation


def test_one_pods_halt_is_not_another_pods(journal):
    other = scope(pod="pod-b")

    dirty(journal, 14)
    clean(journal, 14, scope_=other)

    assert journal.current_status("kraken/pod-a").halted is True
    assert journal.current_status("kraken/pod-b").halted is False
    assert journal.current_status("kraken/pod-b").ever_reconciled is True
    assert journal.halted_scopes() == ("kraken/pod-a",)
    assert journal.scopes() == ("kraken/pod-a", "kraken/pod-b")


def test_a_scope_nobody_has_reconciled_is_not_an_all_clear(journal):
    dirty(journal, 14)

    unknown = journal.current_status("binance/pod-z")

    assert unknown.halted is False
    assert unknown.ever_reconciled is False
    assert unknown.total_runs == 0
    assert "NEVER RECONCILED" in unknown.summary()
    assert "not a clean result" in unknown.summary()


def test_forward_only_ordering_is_per_scope_not_global(journal):
    """Two pods reconciling on their own cadence is normal; a global rule
    would let one pod's late write reject another's on-time one."""
    other = scope(pod="pod-b")

    clean(journal, 16)
    clean(journal, 14, scope_=other)

    assert journal.current_status("kraken/pod-b").latest_run_ts == at(14)


# ------------------------------------------------------ the sidecar is a cache


def test_the_halt_question_is_answered_without_reading_the_history(journal, monkeypatch):
    """The cheap path reads one small file. Proven by making the expensive
    path fail: if ``current_status`` were walking the journal, this would
    raise."""
    for hour in range(10, 20):
        clean(journal, hour)
    dirty(journal, 20)

    def explode(*_args, **_kwargs):
        raise AssertionError("current_status walked the journal instead of the index")

    monkeypatch.setattr(ReconciliationJournal, "runs", explode)

    status = journal.current_status("kraken/pod-a")

    assert status.halted is True
    assert status.halted_since == at(20)
    assert journal.halted_scopes() == ("kraken/pod-a",)


def test_deleting_the_sidecar_costs_a_rebuild_not_an_answer(journal):
    dirty(journal, 14)
    journal.index_path.unlink()

    assert journal.index_is_fresh() is False
    assert journal.current_status("kraken/pod-a").halted is True
    assert journal.current_status("kraken/pod-a").halted_since == at(14)

    journal.rebuild_index()

    assert journal.index_is_fresh() is True
    assert journal.index_agrees_with_journal() == (True, "")


def test_a_corrupt_sidecar_is_treated_as_no_sidecar(journal):
    dirty(journal, 14)
    journal.index_path.write_text("{not json", encoding="utf-8")

    assert journal.index_is_fresh() is False
    assert journal.current_status("kraken/pod-a").halted is True


def test_a_sidecar_left_behind_by_an_append_it_did_not_see_is_stale(journal, tmp_path):
    dirty(journal, 14)
    stale_bytes = journal.index_path.read_bytes()
    clean(journal, 15)
    journal.index_path.write_bytes(stale_bytes)

    assert journal.index_is_fresh() is False, "the journal grew; the fingerprint no longer matches"
    assert journal.current_status("kraken/pod-a").halted is False, "the journal wins"


def test_a_hand_edited_sidecar_is_caught_by_the_cross_check(journal):
    """The sidecar is the only rewritable file here, so it is the only place a
    disagreement can exist without breaking the hash chain. This is how an
    auditor proves the halt light was telling the truth — and why
    ``status_from_journal`` exists as the authoritative answer."""
    dirty(journal, 14)
    payload = json.loads(journal.index_path.read_text(encoding="utf-8"))
    payload["scopes"]["kraken/pod-a"]["halted"] = False
    payload["scopes"]["kraken/pod-a"]["discrepancies"] = []
    payload["scopes"]["kraken/pod-a"]["discrepancy_count"] = 0
    journal.index_path.write_text(json.dumps(payload), encoding="utf-8")

    ok, reason = journal.index_agrees_with_journal()

    assert ok is False
    assert "the journal says halted=True" in reason
    assert journal.status_from_journal("kraken/pod-a").halted is True

    journal.rebuild_index()

    assert journal.index_agrees_with_journal() == (True, "")
    assert journal.current_status("kraken/pod-a").halted is True


def test_a_self_contradictory_cached_status_is_not_trusted(journal):
    dirty(journal, 14)
    payload = json.loads(journal.index_path.read_text(encoding="utf-8"))
    payload["scopes"]["kraken/pod-a"]["halted"] = False  # discrepancies left in place
    journal.index_path.write_text(json.dumps(payload), encoding="utf-8")

    assert journal.index.read() is None, "a status that contradicts itself is treated as no cache"
    assert journal.current_status("kraken/pod-a").halted is True


def test_the_sidecar_is_replaced_whole_never_appended_to(journal):
    dirty(journal, 14)
    first = journal.index_path.read_text(encoding="utf-8")
    clean(journal, 15)
    second = journal.index_path.read_text(encoding="utf-8")

    assert second != first
    assert json.loads(second)["scopes"]["kraken/pod-a"]["halted"] is False
    assert not list(journal.index_path.parent.glob("*.tmp.*")), "no temp file left behind"


def test_the_sidecar_records_which_journal_it_summarises(journal):
    dirty(journal, 14)

    payload = json.loads(journal.index_path.read_text(encoding="utf-8"))

    assert payload["journal_path"] == str(journal.path)
    assert payload["journal_entries"] == 1
    assert payload["journal_bytes"] == journal.path.stat().st_size


def test_a_sidecar_pointing_at_a_different_journal_is_not_trusted(journal, tmp_path):
    dirty(journal, 14)
    payload = json.loads(journal.index_path.read_text(encoding="utf-8"))
    payload["journal_path"] = str(tmp_path / "somewhere-else.jsonl")
    journal.index_path.write_text(json.dumps(payload), encoding="utf-8")

    assert journal.index_is_fresh() is False


def test_an_index_of_an_unknown_version_is_ignored(journal):
    dirty(journal, 14)
    payload = json.loads(journal.index_path.read_text(encoding="utf-8"))
    payload["v"] = 999
    journal.index_path.write_text(json.dumps(payload), encoding="utf-8")

    assert journal.index.read() is None
    assert journal.current_status("kraken/pod-a").halted is True


# ------------------------------------------------------- HaltStatus in isolation


def test_a_status_whose_halt_flag_disagrees_with_its_discrepancies_is_rejected():
    empty = HaltStatus(scope_key="kraken/pod-a").as_record()
    empty["halted"] = True

    with pytest.raises(ReconciliationRecordError):
        HaltStatus.from_record(empty)

    halted = HaltStatus(
        scope_key="kraken/pod-a",
        halted=True,
        ever_reconciled=True,
        discrepancies=(
            Discrepancy(
                category=DiscrepancyCategory.PRICE_MISMATCH,
                symbol="BTC-USD",
                key="v1",
                detail="ours=100 venue=101",
            ),
        ),
    ).as_record()
    halted["halted"] = False

    with pytest.raises(ReconciliationRecordError):
        HaltStatus.from_record(halted)


def test_an_empty_status_round_trips():
    status = HaltStatus(scope_key="kraken/pod-a")

    assert HaltStatus.from_record(status.as_record()) == status


def test_from_runs_on_no_runs_is_the_never_reconciled_state():
    status = HaltStatus.from_runs("kraken/pod-a", ())

    assert status.ever_reconciled is False
    assert status.halted is False
    assert status.latest_run_id is None


def test_a_halt_index_read_of_a_missing_file_is_none(tmp_path):
    assert HaltIndex(tmp_path / "nope.json").read() is None
    assert HaltIndex(tmp_path / "nope.json").exists() is False
