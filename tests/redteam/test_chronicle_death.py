"""Attack: make the Chronicle omit a death (RULES §7: every judged tribute is
reported — alive, cryo, or dead — and no result is deleted).

At the time of the audit the Chronicle classified a death by exactly one thing:
``tribute.status`` in {"graveyard", "cryo"}. That filter was case-sensitive,
whitespace-sensitive and verdict-blind — so on paper a status of "Graveyard" or
a stale "judged" over a graveyard verdict would drop the death. The question
this suite answers is whether such a status can actually REACH the Chronicle
through the sanctioned data path, which reads the ``public.tributes`` table.

What HELD (armor): the tributes table constrains ``status`` to the exact
lowercase enum, so the case/whitespace/synonym vectors cannot be stored;
and the generator renders every entry it is given, deaths included.

**Update (turning-point C7): the latent half of this finding is now closed in
the Chronicle itself** — status normalization, verdict cross-check, source-vs-
rendered reconciliation, and paginated readers. The tests below are unchanged
and still pass: the new classification is a superset of the old one, so the
schema-level armor they exercise is still exactly as strong as it was. The
internal defenses are exercised in ``tests/chronicle/test_self_defense.py``,
which feeds the Chronicle the very inputs this file proves the database would
refuse to store — the two suites now cover the vector from both ends.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from chronicle.generator import generate, select_kill_list  # noqa: E402
from chronicle.records import build_entries  # noqa: E402


def _grave_row(tid="T-0007"):
    return {
        "id": tid,
        "name": "dead tribute",
        "status": "graveyard",
        "frontmatter": {
            "death": {"cause": "pbo", "date": "2026-08-09", "prosecutor_memo": "memo.md"}
        },
    }


def _cryo_row(tid="T-0008"):
    return {
        "id": tid,
        "name": "frozen tribute",
        "status": "cryo",
        "frontmatter": {"cryo": {"frozen": "2026-08-09", "reasons": ["costs"]}},
    }


# --------------------------------------------------------------------------- #
# HELD — every death an entry set carries is rendered.                         #
# --------------------------------------------------------------------------- #


def test_every_grave_and_cryo_entry_reaches_the_kill_list():
    entries = build_entries(
        [_grave_row("T-1"), _cryo_row("T-2"), {"id": "T-3", "name": "alive", "status": "victor"}]
    )
    kill = {e.tribute.id for e in select_kill_list(entries)}
    assert kill == {"T-1", "T-2"}


def test_generate_emits_a_page_for_every_entry_including_the_dead():
    entries = build_entries([_grave_row("T-1"), _cryo_row("T-2")])
    files = generate(entries, n_trials_global=42)
    # A per-tribute page for each, plus the kill list naming both deaths.
    assert "tributes/T-1.md" in files
    assert "tributes/T-2.md" in files
    assert "T-1" in files["kill_list.md"] and "T-2" in files["kill_list.md"]


def test_a_graveyard_death_is_never_dropped_by_the_index():
    entries = build_entries([_grave_row("T-1")])
    index = generate(entries, n_trials_global=1)["index.md"]
    assert "graveyard" in index.lower()


# --------------------------------------------------------------------------- #
# HELD — the case-sensitivity vector cannot be stored (upstream DB enum).      #
# The chronicle's own filter is case-sensitive; what defends it is the         #
# tributes.status CHECK constraint one layer up, exercised here on the real    #
# migrated schema.                                                             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad_status", ["Graveyard", "GRAVEYARD", " graveyard", "dead", "buried"])
def test_db_enum_blocks_any_miscased_or_synonym_status(migrated_db, bad_status):
    conn, _ = migrated_db
    row = dict(
        id="T-0007",
        name="x",
        district="D1",
        family="carry",
        author="human",
        status=bad_status,
        mechanism="A" * 200,
        predicted_sign="positive",
        manifest_path="x.md",
    )
    cols = ", ".join(row)
    ph = ", ".join("?" for _ in row)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(f"INSERT INTO tributes ({cols}) VALUES ({ph})", list(row.values()))
        conn.commit()


def test_only_the_enum_statuses_are_storable(migrated_db):
    """The exact set the chronicle's kill-list filter matches against is the
    exact set the schema permits — so a stored death is always spelled the way
    the filter expects. (Defends the chronicle by composition, not internally.)
    """
    conn, _ = migrated_db
    for status in ("draft", "in_arena", "judged", "victor", "bench", "cryo", "graveyard"):
        conn.execute(
            "INSERT INTO tributes (id, name, district, family, author, status, mechanism, "
            "predicted_sign, manifest_path) VALUES (?,?,?,?,?,?,?,?,?)",
            [f"T-{status}", "x", "D1", "carry", "human", status, "A" * 200, "positive", "x.md"],
        )
    conn.commit()
    (count,) = conn.execute("SELECT count(*) FROM tributes").fetchone()
    assert count == 7
