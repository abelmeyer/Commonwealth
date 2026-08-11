"""RULES §1: "Each tribute's manifest snapshots its exact holdout dates at entry."

That sentence was unimplemented until D-120 — nothing computed the dates, so
there was no boundary any reader could have enforced even if it wanted to.
These tests pin the half that makes the other half possible: registration, and
only registration, crystallizes the boundary; it lands in the system of
record AND back in the git-tracked manifest; and re-registering does not
silently move it.
"""
from __future__ import annotations

import pandas as pd
import pytest

from holdout import MANIFEST_KEY, HoldoutBoundary
from intake.manifest import load_and_validate
from intake.registrar import TributeRegistrar, register_manifest, snapshot_into_manifest_text
from tests.intake.fakes import FakeSupabaseClient
from tests.intake.manifest_fixtures import manifest_dict, write_manifest

REGISTERED = pd.Timestamp("2026-08-12 04:55:00", tz="UTC")


def test_registration_writes_the_crystallized_boundary_into_the_record(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    client = FakeSupabaseClient()

    row = TributeRegistrar(client).register(load_and_validate(path), registered_at=REGISTERED)

    snapshot = row["frontmatter"][MANIFEST_KEY]
    boundary = HoldoutBoundary.from_snapshot(snapshot)
    assert boundary.district == "D1"
    assert boundary.registered_at == REGISTERED
    assert boundary.forward_boundary == REGISTERED


def test_a_d2_registration_carries_the_fixed_window_not_a_forward_boundary(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(district="D2"))
    row = TributeRegistrar(FakeSupabaseClient()).register(
        load_and_validate(path), registered_at=REGISTERED
    )
    boundary = HoldoutBoundary.from_snapshot(row["frontmatter"][MANIFEST_KEY])
    assert boundary.forward_boundary is None
    assert str(boundary.locked_intervals[0][0].date()) == "2024-07-01"


def test_the_snapshot_is_written_back_into_the_manifest_file(tmp_path):
    """RULES §1 says the MANIFEST snapshots the dates — so the git-tracked
    document must carry them, not only the database row."""
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    register_manifest(path, FakeSupabaseClient(), registered_at=REGISTERED)

    reloaded = load_and_validate(path)
    boundary = HoldoutBoundary.from_snapshot(reloaded.frontmatter[MANIFEST_KEY])
    assert boundary.forward_boundary == REGISTERED


def test_write_back_preserves_the_authors_document(tmp_path):
    """The snapshot is inserted textually rather than by re-dumping the YAML:
    a pre-registration document that quietly reorders its own keys or drops
    the author's comments is the opposite of what RULES §1 is for."""
    data = manifest_dict(district="D1")
    path = write_manifest(tmp_path, data)
    before = path.read_text(encoding="utf-8")
    register_manifest(path, FakeSupabaseClient(), registered_at=REGISTERED)
    after = path.read_text(encoding="utf-8")

    for line in before.splitlines():
        if line.strip() and not line.strip().startswith("---"):
            assert line in after, f"registration dropped a line the author wrote: {line!r}"


def test_re_registering_replaces_the_block_instead_of_appending_a_second(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    register_manifest(path, FakeSupabaseClient(), registered_at=REGISTERED)
    later = REGISTERED + pd.Timedelta(days=3)
    register_manifest(path, FakeSupabaseClient(), registered_at=later)

    text = path.read_text(encoding="utf-8")
    assert text.count(f"{MANIFEST_KEY}:") == 1
    boundary = HoldoutBoundary.from_snapshot(load_and_validate(path).frontmatter[MANIFEST_KEY])
    assert boundary.forward_boundary == later


def test_snapshot_insertion_is_idempotent_on_text():
    text = "---\nid: T-0002\nstatus: draft\n---\n\nbody\n"
    snap = {"district": "D1", "registered_at": REGISTERED.isoformat(), "locked_intervals": []}
    once = snapshot_into_manifest_text(text, snap)
    twice = snapshot_into_manifest_text(once, snap)
    assert once == twice


def test_registration_overwrites_a_forged_snapshot(tmp_path):
    """THE guard that actually holds. A linter cannot tell who typed a YAML
    key, so "you may not crystallize your own boundary" is enforced the only
    way it honestly can be: registration recomputes the boundary from the
    registration instant and replaces whatever the file claimed. Here an
    author grants themselves a forward boundary a year into the future and
    registration takes it straight back."""
    forged = {
        "district": "D1",
        "registered_at": "2027-08-12T00:00:00+00:00",
        "forward_boundary": "2027-08-12T00:00:00+00:00",
        "locked_intervals": [],
    }
    path = write_manifest(tmp_path, manifest_dict(district="D1", holdout_snapshot=forged))

    row = TributeRegistrar(FakeSupabaseClient()).register(
        load_and_validate(path), registered_at=REGISTERED
    )

    boundary = HoldoutBoundary.from_snapshot(row["frontmatter"][MANIFEST_KEY])
    assert boundary.forward_boundary == REGISTERED, "the forged boundary survived registration"
    assert boundary.registered_at == REGISTERED


def test_registration_without_write_back_leaves_the_file_untouched(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    before = path.read_text(encoding="utf-8")
    register_manifest(path, FakeSupabaseClient(), registered_at=REGISTERED, write_back=False)
    assert path.read_text(encoding="utf-8") == before


# --- D-121: two blockers the schema audit found by RUNNING intake -----------


def test_a_yaml_parsed_date_does_not_break_the_write(tmp_path):
    """THE blocker that would have failed T-0002's registration live.

    PyYAML turns an unquoted ``created: 2026-08-09`` into a ``datetime.date``;
    PostgREST serializes the row with ``json.dumps``, which refuses it — so
    registration died with a TypeError before the request was ever sent. Every
    test passed because every fixture quoted its dates. The real manifest does
    not.
    """
    import datetime
    import json

    data = manifest_dict(district="D1")
    data["created"] = datetime.date(2026, 8, 9)  # exactly what the parser yields
    path = write_manifest(tmp_path, data)

    row = TributeRegistrar(FakeSupabaseClient()).register(
        load_and_validate(path), registered_at=REGISTERED
    )

    json.dumps(row)  # the assertion IS that this does not raise
    assert row["frontmatter"]["created"] == "2026-08-09"


def test_re_registering_preserves_the_original_holdout_boundary(tmp_path):
    """A locked boundary must never move because someone fixed a typo.

    RULES §1 crystallizes "at entry" — the FIRST entry. Recomputing on every
    upsert meant two registrations of one manifest produced two different
    boundaries, which is the exact failure D-120's own docstring names. The
    preserved value comes from the system of record, not the file, so a
    hand-forged manifest is still ignored.
    """
    path = write_manifest(tmp_path, manifest_dict(district="D1"))
    client = FakeSupabaseClient()
    registrar = TributeRegistrar(client)

    first = registrar.register(load_and_validate(path), registered_at=REGISTERED)
    later = REGISTERED + pd.Timedelta(days=3)
    second = registrar.register(load_and_validate(path), registered_at=later)

    assert second["frontmatter"][MANIFEST_KEY] == first["frontmatter"][MANIFEST_KEY]
    assert HoldoutBoundary.from_snapshot(second["frontmatter"][MANIFEST_KEY]).forward_boundary == (
        REGISTERED
    ), "a re-registration moved a locked holdout boundary"
