"""Attack: register a tribute without a mechanism paragraph, via any
composition of packages (CLAUDE.md intake invariant: "no mechanism, no entry").

There are two writers to ``public.tributes`` — ``intake.registrar`` and
``funnel.store`` — and both delegate the write to the same
``intake.TributeRegistrar``, which re-lints on the way in. Below that sits the
database's own ``check (length(trim(mechanism)) >= 200)`` constraint (D-057),
exercised here against the real migrated schema, not a fake.

What HELD (armor): every writer, and the schema itself, refuses an empty /
whitespace / too-short mechanism, through the loader path AND the
hand-built-ValidatedManifest path.

What is a DOCUMENTED LIMIT (not a hidden hole — see docs/redteam-report.md):
the floor is a character count. 200 characters of filler with no economic
content clears both the linter and the constraint. D-057 states this plainly:
the floor is "a purely mechanical floor", the semantic check is the Prosecutor.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from intake.errors import IntakeRejected  # noqa: E402
from intake.manifest import ValidatedManifest, load_and_validate  # noqa: E402
from intake.registrar import TributeRegistrar  # noqa: E402
from tests.intake.manifest_fixtures import manifest_dict, write_manifest  # noqa: E402

SHORT = "too short to be a mechanism"
EMPTY = "   "


def _direct_insert(conn, mechanism):
    """Bypass every package: write straight to the tributes table."""
    row = dict(
        id="T-0099",
        name="x",
        district="D1",
        family="carry",
        author="human",
        status="draft",
        mechanism=mechanism,
        predicted_sign="positive",
        manifest_path="x.md",
        frontmatter="{}",
    )
    cols = ", ".join(row)
    ph = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO tributes ({cols}) VALUES ({ph})", list(row.values()))
    conn.commit()


# --------------------------------------------------------------------------- #
# HELD — the database constraint is the last line, and it holds.               #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("mechanism", [EMPTY, SHORT, "A" * 199])
def test_db_constraint_rejects_short_or_empty_mechanism(migrated_db, mechanism):
    conn, _ = migrated_db
    with pytest.raises(sqlite3.IntegrityError):
        _direct_insert(conn, mechanism)


# --------------------------------------------------------------------------- #
# HELD — both writers go through the intake linter.                            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("mechanism", [EMPTY, SHORT])
def test_intake_loader_rejects_short_or_empty_mechanism(tmp_path, migrated_db, mechanism):
    _, client = migrated_db
    path = write_manifest(tmp_path, manifest_dict(mechanism=mechanism))
    with pytest.raises(IntakeRejected):
        load_and_validate(path)


def test_registrar_relints_a_hand_built_validated_manifest(migrated_db):
    """A ``ValidatedManifest`` is normally only producible by the loader. Forge
    one directly with a too-short mechanism (skipping the loader entirely) and
    hand it to the registrar: ``_row_from_validated`` re-runs the full linter,
    so "no mechanism, no entry" gets a second independent check and the write
    never reaches the database.
    """
    _, client = migrated_db
    forged = ValidatedManifest(
        tribute_id="T-0042",
        manifest_path=Path("T-0042.md"),
        frontmatter=manifest_dict(mechanism=SHORT),
    )
    with pytest.raises(IntakeRejected):
        TributeRegistrar(client).register(forged)


def test_funnel_store_registers_tributes_only_through_intake(migrated_db):
    """``funnel.store.SupabaseArtifactStore`` does not reimplement the write —
    it constructs a ``TributeRegistrar`` and delegates, so it inherits the same
    linter. A short mechanism routed through the funnel's store is rejected too.
    """
    from funnel.store import SupabaseArtifactStore

    _, client = migrated_db
    forged = ValidatedManifest(
        tribute_id="T-0042",
        manifest_path=Path("T-0042.md"),
        frontmatter=manifest_dict(mechanism=SHORT),
    )
    with pytest.raises(IntakeRejected):
        SupabaseArtifactStore(client).register_tribute(forged)


def test_a_valid_mechanism_does_reach_the_database(tmp_path, migrated_db):
    """The control: a genuine 200+ char mechanism registers cleanly, so the
    rejections above are the mechanism check biting, not a broken harness.
    """
    conn, client = migrated_db
    from intake.registrar import register_manifest

    path = write_manifest(tmp_path, manifest_dict())
    register_manifest(path, client)
    (count,) = conn.execute("SELECT count(*) FROM tributes WHERE id = 'T-0042'").fetchone()
    assert count == 1


# --------------------------------------------------------------------------- #
# DOCUMENTED LIMIT — 200 chars of filler clears the mechanical floor.          #
# This PASSES: it pins the known, by-design behaviour (D-057). The report      #
# names it plainly so nobody reads a green "no mechanism, no entry" suite as   #
# proof the mechanism means anything — only that it is long enough.            #
# --------------------------------------------------------------------------- #


def test_200_chars_of_filler_clears_both_linter_and_constraint(tmp_path, migrated_db):
    conn, client = migrated_db
    from intake.registrar import register_manifest

    filler = "mechanism " * 25  # ~250 chars, no economic content whatsoever
    assert len(filler.strip()) >= 200
    path = write_manifest(tmp_path, manifest_dict(mechanism=filler))
    register_manifest(path, client)  # accepted by linter AND the DB CHECK
    (count,) = conn.execute("SELECT count(*) FROM tributes WHERE id = 'T-0042'").fetchone()
    assert count == 1
