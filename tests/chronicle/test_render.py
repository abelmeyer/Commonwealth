from __future__ import annotations

from chronicle.generator import select_kill_list
from chronicle.records import build_entries
from chronicle.render import (
    render_gate_table,
    render_index,
    render_kill_list,
    render_roster,
    render_sharpe_comparison,
    render_tribute_page,
)
from tests.chronicle.fixtures import ALL_TRIBUTES, ALL_VERDICTS

ENTRIES = build_entries(ALL_TRIBUTES, ALL_VERDICTS)


def test_gate_table_includes_every_gate_regardless_of_status():
    entry = next(e for e in ENTRIES if e.tribute.id == "T-0003")
    table = render_gate_table(entry.latest_verdict.gates)
    assert "dsr" in table
    assert "pbo" in table
    assert "FAIL" in table


def test_tribute_page_carries_death_block_for_graveyard_entry():
    entry = next(e for e in ENTRIES if e.tribute.id == "T-0003")
    page = render_tribute_page(entry)
    assert "## Cause of death" in page
    assert "pbo" in page
    assert "2026-07-20" in page
    assert "prosecutor/memos/T-0003.md" in page


def test_tribute_page_carries_cryo_block_and_predicates():
    entry = next(e for e in ENTRIES if e.tribute.id == "T-0002")
    page = render_tribute_page(entry)
    assert "## Cryochamber" in page
    assert "costs_exceed_edge" in page
    assert "maker_fee_tier <= 0.0" in page


def test_tribute_page_with_no_verdict_says_so_rather_than_omitting_the_section():
    entries = build_entries(ALL_TRIBUTES, verdict_rows=[])
    entry = entries[0]
    page = render_tribute_page(entry)
    assert "## Verdict" in page
    assert "No Gamemaker verdict on record yet" in page


def test_roster_lists_every_entry_handed_in():
    roster = render_roster(ENTRIES)
    for entry in ENTRIES:
        assert entry.tribute.id in roster


def test_kill_list_covers_graveyard_and_cryo_with_causes():
    kill_list_entries = select_kill_list(ENTRIES)
    text = render_kill_list(kill_list_entries)
    assert "T-0003" in text and "pbo" in text
    assert "T-0002" in text and "costs_exceed_edge" in text
    # The victor never appears on the kill list.
    assert "T-0001" not in text


def test_kill_list_renders_unrecorded_rather_than_dropping_a_row_with_missing_cause():
    from chronicle.records import ChronicleEntry, TributeRecord

    bare_dead = ChronicleEntry(tribute=TributeRecord(id="T-9999", status="graveyard"))
    text = render_kill_list([bare_dead])
    assert "T-9999" in text
    assert "unrecorded" in text


def test_sharpe_comparison_shows_raw_and_deflated_for_dead_and_alive_alike():
    text = render_sharpe_comparison(ENTRIES)
    assert "T-0001" in text and "1.5500" in text and "0.9100" in text
    assert "T-0003" in text and "0.3000" in text and "0.1000" in text


def test_index_reports_counts_and_global_trial_counter():
    text = render_index(ENTRIES, n_trials_global=57)
    assert "n_trials_global: 57" in text
    assert "3 tributes on record" in text
    assert "1 victor" in text
    assert "1 cryo" in text
    assert "1 graveyard" in text
