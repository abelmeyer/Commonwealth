"""The daily record is append-only, one day per day, forward only.

Three properties, each tested for biting rather than for existing:

1. Earlier bytes never change, and a tampered record is detectable — inherited
   from ``village.ledger`` and re-checked here because this package is now
   relying on it for evidence rather than for an audit trail.
2. A day is written once. The duplicate is the dangerous case: it looks exactly
   like a legitimate record and doubles that day's weight in every statistic.
3. Days move forward. Back-filling is how a record gets curated without anyone
   writing anything false.
"""
from __future__ import annotations

import pytest

from bench.errors import DuplicateShadowDay, OutOfOrderShadowDay, ShadowJournalError
from bench.journal import ShadowJournal
from bench.records import EXIT_PROPOSAL_KIND, SHADOW_DAY_KIND

from tests.bench.conftest import TRIBUTE, make_day


def test_a_day_is_written_and_read_back_identically(journal):
    day = make_day("2026-08-03", realized_pnl=-42.0, fees=3.0)

    journal.append(day)

    assert journal.days(TRIBUTE) == (day,)
    assert journal.verify().ok


def test_the_same_day_cannot_be_written_twice(journal):
    journal.append(make_day("2026-08-03"))

    with pytest.raises(DuplicateShadowDay, match="already has a shadow record for 2026-08-03"):
        journal.append(make_day("2026-08-03", realized_pnl=-999.0))

    assert len(journal.days(TRIBUTE)) == 1


def test_a_refused_day_leaves_the_journal_byte_for_byte_unchanged(journal, journal_path):
    journal.append(make_day("2026-08-03"))
    before = journal_path.read_bytes()

    with pytest.raises(DuplicateShadowDay):
        journal.append(make_day("2026-08-03"))

    assert journal_path.read_bytes() == before


def test_an_earlier_day_cannot_be_back_filled(journal):
    journal.append(make_day("2026-08-05"))

    with pytest.raises(OutOfOrderShadowDay, match="refusing to back-fill 2026-08-03"):
        journal.append(make_day("2026-08-03"))


def test_a_gap_is_allowed_because_a_missed_day_is_a_fact_not_a_lie(journal):
    """Refusing the day after a gap would force a caller to either fabricate the
    missing day or stop recording. The gap survives into
    ``ShadowPerformance.missing_days``, where it is counted."""
    journal.append(make_day("2026-08-03"))
    journal.append(make_day("2026-08-07"))

    assert [day.date for day in journal.days(TRIBUTE)] == ["2026-08-03", "2026-08-07"]


def test_two_tributes_do_not_block_each_other(journal):
    """The forward-only rule is per tribute. A global rule would make one
    tribute's late write reject another's on-time one."""
    journal.append(make_day("2026-08-05", tribute_id="T-0001"))
    journal.append(make_day("2026-08-03", tribute_id="T-0002"))

    assert [day.date for day in journal.days("T-0001")] == ["2026-08-05"]
    assert [day.date for day in journal.days("T-0002")] == ["2026-08-03"]
    assert journal.tributes() == ("T-0001", "T-0002")


def test_earlier_bytes_are_still_a_prefix_after_later_appends(journal, journal_path):
    journal.append(make_day("2026-08-03"))
    snapshot = journal_path.read_bytes()

    ShadowJournal(journal_path).append(make_day("2026-08-04"))

    assert journal_path.read_bytes().startswith(snapshot)


def test_editing_a_written_day_breaks_the_chain(journal, journal_path):
    journal.append(make_day("2026-08-03", realized_pnl=-500.0))
    journal.append(make_day("2026-08-04"))

    doctored = journal_path.read_text(encoding="utf-8").replace("-500.0", "500.0")
    journal_path.write_text(doctored, encoding="utf-8")

    verification = journal.verify()
    assert not verification.ok
    assert "modified after it was written" in verification.reason


def test_a_journal_sharing_the_execution_ledger_reads_only_its_own_records(ledger, adapter):
    """One chain can hold the orders, the fills and the daily summary. Reads
    filter on ``kind``, so a shared ledger costs nothing and buys the ability to
    check a day's counts against the order records that precede it."""
    journal = ShadowJournal(ledger)
    ledger.append({"kind": "execution_order", "order_id": "x", "status": "filled"})

    journal.append(make_day("2026-08-03"))

    assert len(journal.days(TRIBUTE)) == 1
    kinds = [record["kind"] for record in ledger.read_records()]
    assert kinds == ["execution_order", SHADOW_DAY_KIND]


def test_only_shadow_days_go_in(journal):
    with pytest.raises(ShadowJournalError, match="only ShadowDay records"):
        journal.append({"date": "2026-08-03"})


def test_last_date_reports_the_frontier(journal):
    assert journal.last_date(TRIBUTE) is None

    journal.append(make_day("2026-08-03"))
    journal.append(make_day("2026-08-06"))

    assert journal.last_date(TRIBUTE) == "2026-08-06"


def test_a_proposal_is_chained_after_the_days_it_cites(journal, ledger_path):
    """The point of putting the memo in the same chain: its position proves
    which days existed when it was filed, so it cannot be back-dated onto a
    record that grew afterwards."""

    class _Proposal:
        def as_record(self):
            return {
                "kind": EXIT_PROPOSAL_KIND,
                "tribute_id": TRIBUTE,
                "to_status": "graveyard",
                "applied": False,
            }

    journal.append(make_day("2026-08-03"))
    entry = journal.record_proposal(_Proposal())
    journal.append(make_day("2026-08-04"))

    assert entry.seq == 1
    assert journal.proposals(TRIBUTE)[0]["applied"] is False
    assert journal.verify().ok


def test_a_non_proposal_is_refused(journal):
    class _NotAProposal:
        def as_record(self):
            return {"kind": "something_else"}

    with pytest.raises(ShadowJournalError, match="expected a 'bench_exit_proposal' record"):
        journal.record_proposal(_NotAProposal())

    with pytest.raises(ShadowJournalError, match="must provide as_record"):
        journal.record_proposal(object())
