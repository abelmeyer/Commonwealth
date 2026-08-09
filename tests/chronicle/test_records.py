from __future__ import annotations

from chronicle.records import build_entries
from tests.chronicle.fixtures import ALL_TRIBUTES, ALL_VERDICTS, CRYO_TRIBUTE, GRAVEYARD_TRIBUTE


def test_build_entries_joins_every_tribute_with_its_verdict():
    entries = build_entries(ALL_TRIBUTES, ALL_VERDICTS)
    assert len(entries) == 3
    by_id = {e.tribute.id: e for e in entries}
    assert by_id["T-0001"].latest_verdict.status == "PASS"
    assert by_id["T-0002"].latest_verdict.status == "FAIL"
    assert by_id["T-0003"].latest_verdict.status == "FAIL"


def test_tribute_with_no_verdict_still_produces_an_entry():
    entries = build_entries(ALL_TRIBUTES, verdict_rows=[])
    assert len(entries) == 3
    assert all(e.latest_verdict is None for e in entries)


def test_death_and_cryo_blocks_read_from_embedded_frontmatter():
    entries = build_entries([GRAVEYARD_TRIBUTE, CRYO_TRIBUTE], [])
    by_id = {e.tribute.id: e for e in entries}
    assert by_id["T-0003"].tribute.death.cause == "pbo"
    assert by_id["T-0003"].tribute.death.date == "2026-07-20"
    assert by_id["T-0002"].tribute.cryo.reasons == ("costs_exceed_edge",)


def test_verdict_record_exposes_raw_and_deflated_sharpe():
    entries = build_entries(ALL_TRIBUTES, ALL_VERDICTS)
    victor = next(e for e in entries if e.tribute.id == "T-0001")
    v = victor.latest_verdict
    assert v.raw_sharpe == 1.55
    assert v.deflated_sharpe == 0.91


def test_verdict_record_keeps_every_gate_including_fail():
    entries = build_entries(ALL_TRIBUTES, ALL_VERDICTS)
    dead = next(e for e in entries if e.tribute.id == "T-0003")
    gate_names = {g.gate for g in dead.latest_verdict.gates}
    assert gate_names == {"dsr", "pbo"}
    assert dead.latest_verdict.gate("dsr").status == "FAIL"
    assert dead.latest_verdict.gate("pbo").status == "FAIL"


def test_multiple_verdicts_sort_newest_first():
    older = dict(ALL_VERDICTS[0])
    older = {**older, "judged_at": "2020-01-01T00:00:00Z", "status": "FAIL"}
    newer = ALL_VERDICTS[0]
    entries = build_entries([ALL_TRIBUTES[0]], [older, newer])
    entry = entries[0]
    assert len(entry.verdicts) == 2
    assert entry.latest_verdict.judged_at == newer["judged_at"]
