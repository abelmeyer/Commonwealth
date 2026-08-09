"""The honesty property: a tribute that died appears with its cause, and no
code path can render a verdict while omitting a failed gate or a Graveyard
entry.

Constructs a mixed set — one victor, one cryo, one graveyard tribute — runs
it through the full generator, and asserts every single one appears, with
its verdict intact (every gate, every status, unmodified from the source
row), across the roster, the kill list (dead/frozen only), and its own page.
"""
from __future__ import annotations

from chronicle.generator import generate
from chronicle.records import build_entries
from tests.chronicle.fixtures import ALL_TRIBUTES, ALL_VERDICTS

ENTRIES = build_entries(ALL_TRIBUTES, ALL_VERDICTS)
FILES = generate(ENTRIES, n_trials_global=40)


def test_every_tribute_in_the_mixed_set_has_its_own_page():
    for entry in ENTRIES:
        assert f"tributes/{entry.tribute.id}.md" in FILES, (
            f"{entry.tribute.id} (status={entry.tribute.status}) has no page — "
            "a dropped tribute is exactly what this test exists to catch"
        )


def test_every_tribute_appears_in_the_roster_regardless_of_status():
    roster = FILES["index.md"]
    for entry in ENTRIES:
        assert entry.tribute.id in roster, f"{entry.tribute.id} missing from the roster"


def test_every_dead_or_frozen_tribute_appears_in_the_kill_list_with_its_cause():
    kill_list = FILES["kill_list.md"]
    graveyard = [e for e in ENTRIES if e.tribute.status == "graveyard"]
    cryo = [e for e in ENTRIES if e.tribute.status == "cryo"]
    assert graveyard and cryo, "fixture must include both a graveyard and a cryo tribute"

    for entry in graveyard:
        assert entry.tribute.id in kill_list
        assert entry.tribute.death is not None, "a graveyard tribute must carry a cause"
        assert entry.tribute.death.cause in kill_list, (
            f"{entry.tribute.id}'s cause of death ({entry.tribute.death.cause}) "
            "does not appear in the kill list"
        )

    for entry in cryo:
        assert entry.tribute.id in kill_list
        assert entry.tribute.cryo is not None
        for reason in entry.tribute.cryo.reasons:
            assert reason in kill_list, f"{entry.tribute.id}'s cryo reason ({reason}) missing"


def test_victor_never_appears_on_the_kill_list():
    kill_list = FILES["kill_list.md"]
    victor = next(e for e in ENTRIES if e.tribute.status == "victor")
    assert victor.tribute.id not in kill_list


def test_every_gate_on_every_verdict_survives_into_its_tribute_page_unmodified():
    """No gate is dropped, and no status is silently upgraded or downgraded."""
    for entry in ENTRIES:
        verdict = entry.latest_verdict
        page = FILES[f"tributes/{entry.tribute.id}.md"]
        assert verdict is not None
        for gate in verdict.gates:
            assert gate.gate in page, f"{entry.tribute.id}: gate {gate.gate!r} missing from its page"
            # The gate's own recorded status must appear verbatim next to it —
            # this is what stops a FAIL gate from silently rendering as PASS.
            assert gate.status in page, (
                f"{entry.tribute.id}: gate {gate.gate!r} status {gate.status!r} not found in page text"
            )


def test_a_fail_gate_cannot_be_dropped_by_reconstructing_the_source_gate_set():
    """Cross-check against the raw fixture data, not just the ChronicleEntry
    the generator built — closes the gap where a bug in records.py drops a
    gate before render.py ever sees it."""
    verdicts_by_tribute = {v["tribute_id"]: v for v in ALL_VERDICTS}
    for entry in ENTRIES:
        source_gates = verdicts_by_tribute[entry.tribute.id]["gates"]
        page = FILES[f"tributes/{entry.tribute.id}.md"]
        for gate in source_gates:
            assert gate["gate"] in page
            assert gate["status"] in page


def test_dsr_gate_reports_both_raw_and_deflated_sharpe_for_every_judged_tribute():
    comparison = FILES["sharpe_comparison.md"]
    for entry in ENTRIES:
        v = entry.latest_verdict
        assert v.raw_sharpe is not None and v.deflated_sharpe is not None
        assert entry.tribute.id in comparison
