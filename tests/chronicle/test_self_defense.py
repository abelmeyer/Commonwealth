"""The Chronicle defends its own completeness (turning-point C7).

``docs/redteam-report.md`` §6 found the Chronicle sound but *dependent*: a death
was classified by ``tribute.status`` matching ``"graveyard"``/``"cryo"``
exactly, and the only thing standing between that exact-match test and a
dropped death was the ``public.tributes.status`` CHECK constraint in a database
one layer up. Every test in this file feeds the Chronicle something that
constraint would have refused — a miscased status, a padded status, a stale
status over a graveyard verdict, a duplicate id — and asserts the Chronicle
itself catches it.

**Each of these fails against the pre-C7 code**, which is the only reason to
write them: the miscased and padded rows silently vanished from the kill list,
the stale row was reported as alive, and the duplicate id overwrote another
tribute's page with no error anywhere.

The armor tests that already existed (``test_honesty.py``,
``tests/redteam/test_chronicle_death.py``) are untouched and still pass — the
new classification is a superset of the old one, never a replacement that
excuses it.
"""
from __future__ import annotations

import pytest

from chronicle.errors import ChronicleReconciliationError
from chronicle.generator import generate, select_kill_list
from chronicle.records import (
    ChronicleEntry,
    TributeRecord,
    build_entries,
    normalize_status,
    verdict_from_row,
)
from chronicle.render import render_index, render_kill_list, render_tribute_page

GRAVEYARD_VERDICT_ROW = {
    "tribute_id": "T-STALE",
    "status": "FAIL",
    "disposition": "graveyard — PBO > 0.5 is permanent death (SPEC §9), no revival",
    "n_trials": 40,
    "gates": [{"gate": "pbo", "spec_step": 4, "status": "FAIL", "value": 0.63}],
    "judged_at": "2026-08-01T00:00:00Z",
}

CRYO_VERDICT_ROW = {
    "tribute_id": "T-FROZEN",
    "status": "FAIL",
    "disposition": (
        "cryochamber — statistical failure at SPEC §8 steps 2-6; "
        "Graveyard-vs-Cryochamber is the integrator's §9 call"
    ),
    "n_trials": 40,
    "gates": [{"gate": "dsr", "spec_step": 3, "status": "FAIL", "value": 0.2}],
    "judged_at": "2026-08-01T00:00:00Z",
}


def _row(tribute_id: str, status, **extra) -> dict:
    row = {"id": tribute_id, "name": f"tribute {tribute_id}", "status": status}
    row.update(extra)
    return row


# --------------------------------------------------------------- normalization


@pytest.mark.parametrize(
    "stored,expected",
    [
        ("graveyard", "graveyard"),
        ("Graveyard", "graveyard"),
        ("GRAVEYARD", "graveyard"),
        (" graveyard", "graveyard"),
        ("graveyard ", "graveyard"),
        ("\tgraveyard\n", "graveyard"),
        ("  Cryo  ", "cryo"),
        ("", None),
        ("   ", None),
        (None, None),
    ],
)
def test_status_normalization_folds_case_and_whitespace(stored, expected):
    assert normalize_status(stored) == expected


def test_a_synonym_is_deliberately_not_normalized_into_a_death():
    """"dead" is not "graveyard". Guessing would be this package deciding what
    somebody else's word meant; the unrecognized status stays visible instead."""
    assert normalize_status("Dead") == "dead"
    assert TributeRecord(id="T-1", status="Dead").status_classification is None


@pytest.mark.parametrize("stored", ["Graveyard", " graveyard ", "GRAVEYARD\n"])
def test_a_miscased_or_padded_death_still_reaches_the_kill_list(stored):
    """The §6 vector. Pre-C7 this entry was classified as neither dead nor
    frozen and fell out of the kill list entirely, while its page still called
    it whatever the source said."""
    entries = build_entries([_row("T-BAD", stored), _row("T-OK", "victor")])

    killed = {e.tribute.id for e in select_kill_list(entries)}

    assert killed == {"T-BAD"}
    assert entries[0].classification == "graveyard"
    assert "T-BAD" in generate(entries, n_trials_global=1)["kill_list.md"]


def test_a_normalized_status_is_reported_not_quietly_corrected():
    """Normalizing without saying so trades a silent drop for a silent edit.
    The recorded spelling survives on the entry, on its page, and in the index."""
    entries = build_entries([_row("T-BAD", " Graveyard ")])
    tribute = entries[0].tribute

    assert tribute.status == "graveyard"
    assert tribute.status_as_recorded == " Graveyard "
    assert tribute.status_was_normalized

    files = generate(entries, n_trials_global=1)
    assert "Source discrepancy" in files["tributes/T-BAD.md"]
    assert "Graveyard" in files["tributes/T-BAD.md"]
    assert "n_source_discrepancies: 1" in files["index.md"]
    assert "Source discrepancies" in files["index.md"]


# ------------------------------------------------- the verdict cross-check


def test_a_stale_status_cannot_hide_a_graveyard_verdict():
    """The §6 "stale judged over a graveyard verdict" vector.

    The tribute row says ``judged``; its own verdict says the tribute is in the
    graveyard. Pre-C7 the Chronicle read only the status, so this death was
    reported nowhere: not on the kill list, not in the index counts.
    """
    entries = build_entries([_row("T-STALE", "judged")], [GRAVEYARD_VERDICT_ROW])
    entry = entries[0]

    assert entry.tribute.status_classification is None
    assert entry.verdict_classification == "graveyard"
    assert entry.classification == "graveyard"
    assert entry.status_disagreement is not None

    files = generate(entries, n_trials_global=1)
    assert "T-STALE" in files["kill_list.md"]
    assert "1 graveyard" in files["index.md"]
    assert "Source discrepancies" in files["index.md"]


def test_a_cryo_verdict_is_not_read_as_a_graveyard_by_substring():
    """The real cryochamber disposition contains the word "Graveyard" — in the
    sentence "Graveyard-vs-Cryochamber is the integrator's §9 call". Only the
    LEADING word is read, so this verdict classifies as cryo. A substring match
    would report a frozen tribute as permanently dead, which is a fabricated
    death, and the mirror image of the omission this file is about."""
    verdict = verdict_from_row(CRYO_VERDICT_ROW)

    assert verdict.implied_disposition == "cryo"


def test_a_verdict_that_claims_no_death_is_not_a_disagreement():
    """A graveyard tribute whose latest verdict passed the statistics was killed
    by the Prosecutor at SPEC §8 step 7 — the normal path. Flagging it would
    make the discrepancy report noise, and a noisy report gets ignored."""
    passing = {
        "tribute_id": "T-DEAD",
        "status": "PASS",
        "disposition": "continues to SPEC §8 step 7 (Prosecutor); not alive until …",
        "judged_at": "2026-08-01T00:00:00Z",
    }
    entry = build_entries([_row("T-DEAD", "graveyard")], [passing])[0]

    assert entry.classification == "graveyard"
    assert entry.status_disagreement is None


def test_the_newest_verdict_wins_over_an_older_death():
    """SPEC §9 re-entry: every judgment is kept, none overwritten. A tribute
    re-entered and re-judged is not dead because a superseded verdict killed it
    — but the older verdict is still on its page."""
    old_death = dict(GRAVEYARD_VERDICT_ROW, tribute_id="T-BACK", judged_at="2026-01-01T00:00:00Z")
    new_pass = {
        "tribute_id": "T-BACK",
        "status": "PASS",
        "disposition": "continues to SPEC §8 step 7 (Prosecutor)",
        "judged_at": "2026-08-01T00:00:00Z",
    }
    entry = build_entries([_row("T-BACK", "in_arena")], [old_death, new_pass])[0]

    assert entry.verdict_classification is None
    assert entry.classification is None


def test_a_verdict_row_with_no_disposition_does_not_mask_the_judgment_beneath_it():
    """A blank ``disposition`` column is an absence of information, not a
    statement that the tribute lives. Reading only the newest row would let one
    empty column bury the graveyard verdict under it."""
    blank = {"tribute_id": "T-STALE", "disposition": "  ", "judged_at": "2026-09-01T00:00:00Z"}
    entry = build_entries([_row("T-STALE", "judged")], [blank, GRAVEYARD_VERDICT_ROW])[0]

    assert entry.verdicts[0].judged_at == "2026-09-01T00:00:00Z"
    assert entry.classification == "graveyard"


def test_graveyard_beats_cryo_when_the_two_sources_disagree():
    """Both sections are on the kill list, so nothing is hidden either way; only
    one of the two directions understates a death."""
    entry = build_entries([_row("T-FROZEN", "cryo")], [dict(GRAVEYARD_VERDICT_ROW, tribute_id="T-FROZEN")])[0]

    assert entry.classification == "graveyard"
    assert "graveyard" in entry.status_disagreement
    assert "T-FROZEN" in render_kill_list([entry])


# ------------------------------------------------------- count reconciliation


def test_a_duplicate_tribute_id_stops_the_build_instead_of_overwriting_a_page():
    """The row that WOULD have been silently dropped.

    ``generate`` keys pages by ``tributes/<id>.md``, so two rows sharing an id
    produce one page and one tribute disappears — no error, no gap, nothing to
    notice. Pre-C7 this returned four entries and three pages and looked fine.
    """
    rows = [_row("T-1", "victor"), _row("T-2", "graveyard"), _row("T-1", "graveyard")]

    with pytest.raises(ChronicleReconciliationError, match="duplicate tribute id"):
        build_entries(rows)


def test_the_duplicate_would_in_fact_have_been_dropped():
    """Proves the previous test is guarding a real loss and not a hypothesis:
    hand-built entries bypass ``build_entries``' check and reach ``generate``,
    which counts pages against entries and refuses for the same reason."""
    entries = (
        ChronicleEntry(tribute=TributeRecord(id="T-1", status="victor")),
        ChronicleEntry(tribute=TributeRecord(id="T-1", status="graveyard")),
    )

    with pytest.raises(ChronicleReconciliationError, match="page-path collision"):
        generate(entries, n_trials_global=1)


def test_a_row_without_an_id_is_named_rather_than_crashing_obscurely():
    with pytest.raises(ChronicleReconciliationError, match="no id"):
        build_entries([{"name": "anonymous", "status": "graveyard"}])


def test_generate_reconciles_the_rendered_output_not_just_the_entry_list(monkeypatch):
    """The reconciliation reads the rendered text, so it survives a renderer
    that starts dropping rows. Simulated by a roster renderer that skips the
    last entry — the kind of bug no amount of re-counting entries would see."""
    import chronicle.render as render_module

    real_render_roster = render_module.render_roster
    monkeypatch.setattr(
        render_module,
        "render_roster",
        lambda entries: real_render_roster(list(entries)[:-1]),
    )

    entries = build_entries([_row("T-1", "victor"), _row("T-2", "victor")])

    with pytest.raises(ChronicleReconciliationError, match="missing from the rendered roster"):
        generate(entries, n_trials_global=1)


def test_a_clean_chronicle_reports_no_discrepancies_and_renders_as_before():
    """No false positives: canonical statuses in agreement with their verdicts
    produce no discrepancy section anywhere, so the section appearing in a diff
    always means something real was found."""
    entries = build_entries(
        [_row("T-1", "victor"), _row("T-2", "graveyard")],
        [dict(GRAVEYARD_VERDICT_ROW, tribute_id="T-2")],
    )

    files = generate(entries, n_trials_global=1)

    assert "Source discrepanc" not in files["index.md"]
    assert "Source discrepanc" not in files["kill_list.md"]
    assert "Source discrepancy" not in files["tributes/T-2.md"]
    assert "n_source_discrepancies: 0" in files["index.md"]
    assert render_index(entries, 1) == files["index.md"]
    assert render_tribute_page(entries[0]) == files["tributes/T-1.md"]
