"""The Testing page's standing RULES §2 DSR re-check row (D-185, D-137 C22) —
rendered by the SHIPPED JavaScript, not re-implemented here (same discipline
as ``test_factors_render.py``).

RULES §2 makes "DSR >= 0.80 with N = full MLflow trial count" a STANDING
condition, never a one-time check at judgment: every later trial anyone
spends in the same family+district scope raises N and can push an
already-judged tribute below the bar with no new evidence about it.
``dsr.json`` is the nightly sweep's own record of that; this suite proves the
Testing page actually shows it, per judged tribute, honestly:

1. **Honest-empty, distinctly worded.** No re-check has ever run (or none
   found a judged tribute) reads as "nothing to re-score", never as
   "could not read".
2. **`unavailable` reads as could-not-read, never as the empty case,** with
   the reason visible.
3. **A live re-check renders real per-tribute rows** — N and DSR moving from
   judgment to today, the status chip, and — for `unreadable`/`decayed` — the
   reason, never hidden behind the chip.
4. **CONTRACT rule 5 holds on the rendered page**: a tribute whose "today"
   figures could not be recomputed shows the missing-value dash, never a
   fabricated zero.
"""
from __future__ import annotations

import html as htmllib
import json
import shutil
import subprocess

import pytest

from tests.capitol_site.conftest import FIXTURES, NOW_ISO, REPO_ROOT, HARNESS, node_binary, requires_node

pytestmark = requires_node


def _render_dir(directory):
    proc = subprocess.run(
        [node_binary(), str(HARNESS), str(directory), NOW_ISO],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _populated_copy(tmp_path, name="world"):
    world_dir = tmp_path / name
    shutil.copytree(FIXTURES / "populated", world_dir)
    return world_dir


def _write(world_dir, name, doc):
    (world_dir / f"{name}.json").write_text(json.dumps(doc, indent=2, sort_keys=True))


def _live_verdicts(world_dir, rows):
    doc = json.loads((world_dir / "verdicts.json").read_text())
    doc["provenance"]["status"] = "live"
    doc["provenance"].pop("note", None)
    doc["data"]["verdicts"] = rows
    _write(world_dir, "verdicts", doc)


def _live_dsr(world_dir, rows, generated_at="2026-08-11T04:30:00Z"):
    doc = json.loads((world_dir / "dsr.json").read_text())
    doc["provenance"]["status"] = "live"
    doc["provenance"]["generated_at_utc"] = generated_at
    doc["provenance"]["as_of"] = generated_at
    doc["provenance"].pop("note", None)
    doc["data"]["rows"] = rows
    _write(world_dir, "dsr", doc)


def test_the_empty_world_reads_as_nothing_to_rescore_not_could_not_read(tmp_path):
    """The empty fixture world: no re-check has run and no tribute is judged.
    Both collapse to the same honest sentence — the site never invents a
    distinction the snapshot's own `status` does not carry."""
    result = _render_dir(FIXTURES / "empty")
    markup = htmllib.unescape(result["pages"]["testing"])

    assert result["dsr"]["state"] == "empty"
    assert "No judged tribute yet — the nightly re-check has nothing to re-score." in markup
    section = markup.split("The standing DSR re-check")[-1][:600]
    assert "COULD NOT READ" not in section


def test_unavailable_dsr_reads_as_could_not_read_distinct_from_empty(tmp_path):
    result = _render_dir(FIXTURES / "unavailable")
    markup = htmllib.unescape(result["pages"]["testing"])

    assert result["dsr"]["state"] == "unavailable"
    assert "the dsr_recheck artifact could not be read on this machine" in markup
    assert "No judged tribute yet — the nightly re-check has nothing to re-score." not in markup
    assert "COULD NOT READ" in markup


def test_a_live_recheck_shows_clears_decayed_unreadable_with_reason_and_n_and_dsr(tmp_path):
    world_dir = _populated_copy(tmp_path)
    _live_verdicts(world_dir, [
        {"tribute_id": "TG-001", "outcome": "no_graduation", "holdout_status": "not_run",
         "graduation_blockers": ["holdout locked (RULES §1)"], "gates": [{"gate": "dsr", "status": "PASS"}],
         "dsr": 0.91, "n_trials": 12, "raw_sharpe": 1.4},
        {"tribute_id": "TG-002", "outcome": "no_graduation", "holdout_status": "not_run",
         "graduation_blockers": [], "gates": [], "dsr": 0.85, "n_trials": 9, "raw_sharpe": 1.1},
        {"tribute_id": "TG-003", "outcome": "no_graduation", "holdout_status": "not_run",
         "graduation_blockers": [], "gates": [], "dsr": 0.82, "n_trials": 20, "raw_sharpe": 0.9},
    ])
    _live_dsr(world_dir, [
        {"tribute_id": "TG-001", "status": "clears", "family": "fam-a", "district": "D1",
         "n_at_judgment": 12, "dsr_at_judgment": 0.91, "n_today": 14, "dsr_today": 0.86,
         "still_clears": True},
        {"tribute_id": "TG-002", "status": "decayed", "family": "fam-a", "district": "D1",
         "n_at_judgment": 9, "dsr_at_judgment": 0.85, "n_today": 30, "dsr_today": 0.62,
         "still_clears": False, "frozen": True, "detail": "DSR fell below 0.80 at N=30"},
        {"tribute_id": "TG-003", "status": "unreadable", "family": "fam-b", "district": "D2",
         "n_at_judgment": 20, "dsr_at_judgment": 0.82,
         "detail": "per-period returns not persisted for this tribute (D-185)"},
    ])

    result = _render_dir(world_dir)
    markup = result["pages"]["testing"]
    plain = htmllib.unescape(markup)

    rows = {r["tribute_id"]: r for r in result["dsr"]["rows"]}
    assert rows["TG-001"]["status"] == "clears"
    assert rows["TG-001"]["n_at_judgment"] == "12" and rows["TG-001"]["n_today"] == "14"
    assert rows["TG-001"]["dsr_at_judgment"] == "0.91" and rows["TG-001"]["dsr_today"] == "0.86"
    assert rows["TG-002"]["status"] == "decayed"
    assert rows["TG-002"]["frozen"] is True
    assert rows["TG-003"]["status"] == "unreadable"
    # CONTRACT rule 5: TG-003 could not be recomputed, so the "today" figures
    # are OMITTED by the exporter and must render as the missing-value dash,
    # never a fabricated zero.
    assert rows["TG-003"]["n_today"] == "—"
    assert rows["TG-003"]["dsr_today"] == "—"

    assert "CLEARS" in plain
    assert "DECAYED" in plain
    assert "UNREADABLE" in plain
    assert "frozen" in plain.lower()
    assert "DSR fell below 0.80 at N=30" in plain
    assert "per-period returns not persisted for this tribute (D-185)" in plain
    # N and DSR moving from judgment to today, for the tribute that recomputed
    assert "12" in plain and "14" in plain and "0.91" in plain and "0.86" in plain
    # the run's own timestamp reaches the page
    assert "2026-08-11" in plain


def test_a_judged_tribute_missing_from_the_sweep_reads_not_yet_rechecked(tmp_path):
    """A tribute the nightly sweep has not covered yet (dsr.json carries no
    row for it) is neither `not judged` (it is) nor a fabricated pass/fail —
    its own honest phrase."""
    world_dir = _populated_copy(tmp_path)
    _live_verdicts(world_dir, [
        {"tribute_id": "TG-001", "outcome": "no_graduation", "holdout_status": "not_run",
         "graduation_blockers": [], "gates": [], "dsr": 0.9, "n_trials": 5, "raw_sharpe": 1.0},
    ])
    _live_dsr(world_dir, [])  # ran, but has not covered this tribute (edge case)
    # an empty rows list with status "live" would be a live-but-empty snapshot
    # inconsistency, so make it the honest "empty" case instead: ran, found
    # nothing currently judged/ALIVE to re-check.
    doc = json.loads((world_dir / "dsr.json").read_text())
    doc["provenance"]["status"] = "empty"
    doc["provenance"]["note"] = "the last re-check ran and found no tribute currently judged/ALIVE"
    _write(world_dir, "dsr", doc)

    result = _render_dir(world_dir)
    plain = htmllib.unescape(result["pages"]["testing"])
    assert "not yet re-checked" in plain
    assert "not judged" not in plain.split("not yet re-checked")[0][-200:]


def test_the_glossary_explainer_carries_the_standing_bar_plain_english_line(tmp_path):
    result = _render_dir(FIXTURES / "populated")
    plain = htmllib.unescape(result["pages"]["testing"])
    assert "the bar rises with every new trial in the same family" in plain
    assert "re-checked nightly" in plain
