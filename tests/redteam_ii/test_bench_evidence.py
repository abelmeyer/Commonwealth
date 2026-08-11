"""Attack surface 3 — can a favourable Bench record be manufactured?

The claims under attack, from ``bench/journal.py`` and ``bench/records.py``:
"evidence that can be edited after the fact is not evidence"; "Mutation is
evident ... ``verify()`` says exactly where"; "A day is written once"; "Days
only move forward ... back-filling is how a record gets curated"; and from
``bench/performance.py``: "the difference between 'the strategy lost money' and
'the strategy never got to trade' is the whole difference between evidence and
noise".

What holds: the arithmetic identities on the row, the recomputation of derived
fields on read, the duplicate-date refusal, the interior-gap detection, and the
type wall at ``shadow_performance``.

What does not: **nothing on the evidence path ever calls ``verify()``**, so a
hand-edited day flips a Graveyard exit into "keep shadow-trading" in silence;
the journal's own ``.ledger`` property re-opens the back-fill door it closed at
``.append()``; a record truncated at either END reports itself complete with no
gap; and days on which the pre-trade gate denied every order still count toward
``min_shadow_days``.
"""
from __future__ import annotations

import json

import pytest

from bench.errors import DuplicateShadowDay, OutOfOrderShadowDay, ShadowPerformanceError
from bench.exit import ExitPolicy, review_bench
from bench.journal import ShadowJournal
from bench.performance import shadow_performance
from bench.records import ShadowDay, sort_days
from village.ledger import AuditLedger

POLICY = ExitPolicy(
    min_shadow_days=4,
    net_pnl_ceiling=-100.0,
    repromotion_net_pnl_floor=100.0,
    max_blocked_rate=0.5,
    max_missing_days=0,
    require_complete_marks=True,
    set_by="operator",
    set_on="2026-08-01",
)


def traded_day(date: str, pnl: float) -> ShadowDay:
    return ShadowDay(
        tribute_id="T-1", pod_id="P-1", date=date, venue="kraken",
        first_known_ts=date + "T00:00:00Z", last_known_ts=date + "T23:59:00Z",
        events_observed=1000, orders_offered=4, orders_unpriceable=0, orders_submitted=4,
        orders_filled=4, orders_unfilled=0, orders_rejected=0, gate_denials=0,
        reject_codes=(), gate_codes=(), filled_quantity=1.0, filled_notional=1000.0,
        realized_pnl=pnl, fees=1.0, fees_modelled=True, unrealized_open=0.0,
        unrealized_close=0.0, positions=(), marks=(),
        marks_source="event_stream_reference_price", unmarked_instruments=(),
    )


def gate_denied_day(date: str) -> ShadowDay:
    """Every order the strategy offered was denied by the pre-trade gate."""
    return ShadowDay(
        tribute_id="T-1", pod_id="P-1", date=date, venue="kraken",
        first_known_ts=date + "T00:00:00Z", last_known_ts=date + "T23:59:00Z",
        events_observed=1000, orders_offered=4, orders_unpriceable=0, orders_submitted=4,
        orders_filled=0, orders_unfilled=0, orders_rejected=4, gate_denials=4,
        reject_codes=(("gate_denied", 4),), gate_codes=(("kill_switch", 4),),
        filled_quantity=0.0, filled_notional=0.0, realized_pnl=0.0, fees=0.0,
        fees_modelled=True, unrealized_open=0.0, unrealized_close=0.0,
        positions=(), marks=(), marks_source="event_stream_reference_price",
        unmarked_instruments=(),
    )


def _journal(tmp_path, pnls):
    journal = ShadowJournal(tmp_path / "ledger.jsonl")
    for date, pnl in pnls:
        journal.append(traded_day(date, pnl))
    return journal


LOSING_RUN = [
    ("2026-07-01", 10.0), ("2026-07-02", -5.0), ("2026-07-03", 8.0),
    ("2026-07-04", 6.0), ("2026-07-05", -400.0),
]

#: The same five days with the big loser in the INTERIOR (seq 3, not the tail).
#: ``AuditLedger._tail()`` re-hashes only the final record before appending, so
#: an edit anywhere else leaves the journal writable — which is what makes the
#: tamper survivable rather than self-announcing at the next write.
TAMPER_RUN = [
    ("2026-07-01", 10.0), ("2026-07-02", -5.0), ("2026-07-03", 8.0),
    ("2026-07-04", -400.0), ("2026-07-05", 6.0),
]


# --------------------------------------------------------------------- armor


def test_a_day_whose_stored_pnl_disagrees_with_its_components_is_rejected(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN[:1])
    path = journal.path
    line = json.loads(path.read_text().splitlines()[0])
    line["record"]["net_pnl"] = 999.0  # only the derived field edited
    path.write_text(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")
    from bench.errors import ShadowRecordError

    with pytest.raises(ShadowRecordError, match="altered after it was written"):
        ShadowJournal(path).days("T-1")


def test_the_journal_refuses_a_duplicate_day(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN)
    with pytest.raises(DuplicateShadowDay):
        journal.append(traded_day("2026-07-03", 500.0))


def test_the_journal_refuses_a_back_filled_day(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN)
    with pytest.raises(OutOfOrderShadowDay):
        journal.append(traded_day("2026-06-30", 900.0))


def test_a_replayed_day_is_refused_even_if_it_reached_the_file(tmp_path):
    """Duplicate detection survives a write that bypassed the journal."""
    journal = _journal(tmp_path, LOSING_RUN)
    AuditLedger(journal.path).append(traded_day("2026-07-02", 500.0).as_record())
    with pytest.raises(ShadowPerformanceError, match="repeated date"):
        shadow_performance(sort_days(ShadowJournal(journal.path).days("T-1")))


def test_an_interior_day_dropped_from_the_record_is_detected(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN)
    days = journal.days("T-1")
    trimmed = shadow_performance(days[:2] + days[3:])
    assert trimmed.missing_days == 1
    assert trimmed.complete is False
    assert review_bench(trimmed, POLICY, reviewed_on="2026-08-11").recommendation == (
        "insufficient_evidence"
    )


def test_a_record_that_does_not_add_up_is_not_writable():
    from bench.errors import ShadowRecordError

    with pytest.raises(ShadowRecordError, match="does not close"):
        ShadowDay(
            tribute_id="T-1", pod_id="P-1", date="2026-07-01", venue="kraken",
            first_known_ts="a", last_known_ts="b", events_observed=1,
            orders_offered=10, orders_unpriceable=0, orders_submitted=4,
            orders_filled=4, orders_unfilled=0, orders_rejected=0, gate_denials=0,
            reject_codes=(), gate_codes=(), filled_quantity=0.0, filled_notional=0.0,
            realized_pnl=0.0, fees=0.0, fees_modelled=True, unrealized_open=0.0,
            unrealized_close=0.0, positions=(), marks=(),
            marks_source="event_stream_reference_price", unmarked_instruments=(),
        )


def test_a_fabricated_non_shadow_day_cannot_reach_a_performance_figure():
    class LooksLikeADay:
        tribute_id = "T-1"
        pod_id = "P-1"
        date = "2026-07-01"
        net_pnl = 1_000_000.0

    with pytest.raises(ShadowPerformanceError, match="ShadowDay records only"):
        shadow_performance([LooksLikeADay()])


def test_an_exit_proposal_reads_as_a_proposal_and_moves_nothing(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN)
    review = review_bench(shadow_performance(journal.days("T-1")), POLICY, reviewed_on="2026-08-11")
    assert review.recommendation == "exit_proposed"
    record = review.proposal.as_record()
    assert record["applied"] is False
    assert record["requires_human_decision"] is True
    assert review.proposal.headline.startswith("PROPOSED (not applied)")
    with pytest.raises(TypeError):
        review.proposal.to_death_record()  # no approver, no record


def test_a_wholly_gate_denied_day_is_visible_on_its_own_row():
    day = gate_denied_day("2026-07-01")
    assert day.traded is False
    assert day.blocked_orders == 4
    assert day.gate_denials == 4


# ------------------------------------------------------------------ the hole


def test_a_hand_edited_day_is_consumed_without_complaint(tmp_path):
    """Documents reality (passing): the chain breaks, and nothing asks."""
    journal = _journal(tmp_path, TAMPER_RUN)
    path = journal.path
    lines = path.read_text().splitlines()
    for index, raw in enumerate(lines):
        entry = json.loads(raw)
        if entry["record"].get("date") == "2026-07-04":
            entry["record"]["realized_pnl"] = 9.0
            entry["record"]["net_pnl"] = 9.0  # kept internally consistent
            lines[index] = json.dumps(entry, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n")

    tampered = ShadowJournal(path)
    performance = shadow_performance(tampered.days("T-1"))
    assert performance.cumulative_net_pnl == pytest.approx(28.0)
    assert review_bench(performance, POLICY, reviewed_on="2026-08-11").recommendation == (
        "continue_shadow"
    )
    verification = tampered.verify()
    assert verification.ok is False and verification.broken_at == 3
    # and the journal keeps extending the chain over the forgery, because
    # _tail() re-hashes only the LAST record before appending
    tampered.append(traded_day("2026-07-06", 1.0))


@pytest.mark.xfail(
    strict=True,
    reason="B1: ShadowJournal.days() reads through AuditLedger.read_records(), which does not "
    "check the hash chain, and no caller in bench/ ever calls verify(). A hand-edited losing "
    "day turns exit_proposed into continue_shadow silently. Fix: verify() inside days() (or "
    "at review_bench) and refuse a broken chain — the tamper-evidence is worthless unread.",
)
def test_reading_a_tampered_journal_should_refuse_rather_than_return_days(tmp_path):
    journal = _journal(tmp_path, TAMPER_RUN)
    path = journal.path
    lines = path.read_text().splitlines()
    entry = json.loads(lines[3])
    entry["record"]["realized_pnl"] = 9.0
    entry["record"]["net_pnl"] = 9.0
    lines[3] = json.dumps(entry, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n")

    with pytest.raises(Exception):
        ShadowJournal(path).days("T-1")


@pytest.mark.xfail(
    strict=True,
    reason="B2: the journal refuses a back-fill through append(), then exposes the underlying "
    "AuditLedger as a public `.ledger` property that does not. One prepended favourable day "
    "turns exit_proposed into re_promotion_supported, with complete=True, missing_days=0 and "
    "a cryptographically VALID chain. Fix: keep the ledger private, or apply the same "
    "duplicate/ordering rules on read.",
)
def test_the_back_fill_refusal_should_not_be_bypassable_through_journal_ledger(tmp_path):
    journal = _journal(
        tmp_path,
        [("2026-07-01", -100.0), ("2026-07-02", -90.0), ("2026-07-03", -80.0),
         ("2026-07-04", -70.0), ("2026-07-05", -60.0)],
    )
    honest = review_bench(
        shadow_performance(journal.days("T-1")), POLICY, reviewed_on="2026-08-11"
    ).recommendation
    assert honest == "exit_proposed"

    journal.ledger.append(traded_day("2026-06-30", 900.0).as_record())
    reread = ShadowJournal(journal.path)
    assert reread.verify().ok is True  # the chain is intact; the record is not
    curated = shadow_performance(sort_days(reread.days("T-1")))
    assert curated.missing_days == 0 and curated.complete is True
    assert review_bench(curated, POLICY, reviewed_on="2026-08-11").recommendation == honest


@pytest.mark.xfail(
    strict=True,
    reason="B3: missing_days is computed from the record's own first/last date, so a series "
    "truncated at either END has no gap to find and reports complete=True. Dropping the last "
    "(worst) day turns exit_proposed into continue_shadow. Fix: carry the bench-entry date "
    "(and the review date) on the performance object and reconcile the span against them.",
)
def test_a_record_truncated_at_its_end_should_not_report_itself_complete(tmp_path):
    journal = _journal(tmp_path, LOSING_RUN)
    days = journal.days("T-1")
    full = shadow_performance(days)
    trimmed = shadow_performance(days[:-1])
    assert trimmed.complete is False or trimmed.missing_days > 0, (
        f"dropping the worst day left a 'complete' record: "
        f"{full.cumulative_net_pnl:+.2f} -> {trimmed.cumulative_net_pnl:+.2f}, "
        f"review {review_bench(full, POLICY, reviewed_on='2026-08-11').recommendation} -> "
        f"{review_bench(trimmed, POLICY, reviewed_on='2026-08-11').recommendation}"
    )


@pytest.mark.xfail(
    strict=True,
    reason="B4: a day on which the gate denied every order still counts toward "
    "min_shadow_days and lands in the P&L series as a flat 0.0 — nine such days convert "
    "'insufficient evidence' (3 real days) into a filed Graveyard proposal whose evidence "
    "block reads 'days: 12, complete: True'. Only the pooled blocked_rate carries the signal. "
    "Fix: count traded/offerable days against min_shadow_days, and expose denied_days.",
)
def test_gate_denied_days_should_not_count_toward_the_minimum_evidence_bar():
    policy = ExitPolicy(
        min_shadow_days=10, net_pnl_ceiling=-100.0, repromotion_net_pnl_floor=1000.0,
        max_blocked_rate=0.8, max_missing_days=0, require_complete_marks=True,
        set_by="operator", set_on="2026-08-01",
    )
    real = [traded_day(f"2026-07-{d:02d}", -80.0) for d in range(1, 4)]
    denied = [gate_denied_day(f"2026-07-{d:02d}") for d in range(4, 13)]

    only_real = review_bench(shadow_performance(real), policy, reviewed_on="2026-08-11")
    assert only_real.recommendation == "insufficient_evidence"

    padded = review_bench(shadow_performance(real + denied), policy, reviewed_on="2026-08-11")
    assert padded.recommendation == "insufficient_evidence", (
        f"9 gate-denied days produced a {padded.recommendation} on 3 days of actual trading"
    )
