"""intake.registrar — writes a validated manifest to the fake Supabase
system-of-record. No live database is ever touched; see tests/intake/fakes.py
for the fake ``supabase-py`` query-builder chain.

Proves: (1) a valid manifest registers cleanly; (2) re-running intake on the
same manifest is idempotent (no duplicate row); (3) a manifest lacking a
mechanism paragraph cannot be registered through ANY path in this module —
not the convenience wrapper, not the registrar with a hand-built
(loader-bypassing) ValidatedManifest, not the registrar with the wrong type
entirely — and every rejection is a loud raise, never a silent no-op.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from intake.errors import IntakeRejected  # noqa: E402
from intake.manifest import ValidatedManifest, load_and_validate  # noqa: E402
from intake.registrar import TributeRegistrar, register_manifest  # noqa: E402
from tests.intake.fakes import FakeSupabaseClient  # noqa: E402
from tests.intake.manifest_fixtures import manifest_dict, write_manifest  # noqa: E402


def test_register_manifest_writes_a_row(tmp_path):
    path = write_manifest(tmp_path, manifest_dict())
    client = FakeSupabaseClient()

    row = register_manifest(path, client)

    assert row["id"] == "T-0042"
    assert row["mechanism"] == manifest_dict()["mechanism"]
    stored = client.rows("tributes")
    assert len(stored) == 1
    assert stored[0]["id"] == "T-0042"


def test_registration_is_idempotent(tmp_path):
    path = write_manifest(tmp_path, manifest_dict())
    client = FakeSupabaseClient()

    register_manifest(path, client)
    register_manifest(path, client)
    register_manifest(path, client)

    stored = client.rows("tributes")
    assert len(stored) == 1, "re-running intake on the same manifest must not duplicate the row"


def test_reregistering_after_manifest_edit_updates_the_same_row(tmp_path):
    client = FakeSupabaseClient()
    path = write_manifest(tmp_path, manifest_dict(status="draft"))
    register_manifest(path, client)

    path = write_manifest(tmp_path, manifest_dict(status="in_arena"))
    register_manifest(path, client)

    stored = client.rows("tributes")
    assert len(stored) == 1
    assert stored[0]["status"] == "in_arena"


def test_manifest_without_mechanism_cannot_be_registered_via_convenience_wrapper(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(mechanism=""))
    client = FakeSupabaseClient()

    with pytest.raises(IntakeRejected):
        register_manifest(path, client)
    assert client.rows("tributes") == []


def test_manifest_without_mechanism_cannot_be_registered_via_registrar_directly(tmp_path):
    """Even calling load_and_validate + TributeRegistrar.register explicitly
    (skipping the convenience wrapper) is blocked at the loader."""
    path = write_manifest(tmp_path, manifest_dict(mechanism=""))
    client = FakeSupabaseClient()

    with pytest.raises(IntakeRejected):
        validated = load_and_validate(path)
        TributeRegistrar(client).register(validated)
    assert client.rows("tributes") == []


def test_hand_built_validated_manifest_bypassing_loader_still_rejected_at_write(tmp_path):
    """A ValidatedManifest is only ever supposed to come from load_and_validate,
    but nothing in the type system stops someone from constructing one by hand.
    The registrar re-validates at write time, so even this path is blocked."""
    path = write_manifest(tmp_path, manifest_dict())
    bad_frontmatter = dict(manifest_dict(mechanism=""))
    forged = ValidatedManifest(tribute_id="T-0042", manifest_path=path, frontmatter=bad_frontmatter)
    client = FakeSupabaseClient()

    with pytest.raises(IntakeRejected):
        TributeRegistrar(client).register(forged)
    assert client.rows("tributes") == []


def test_register_rejects_non_validated_manifest_argument(tmp_path):
    client = FakeSupabaseClient()
    with pytest.raises(TypeError):
        TributeRegistrar(client).register(manifest_dict())  # a raw dict, not a ValidatedManifest
    assert client.rows("tributes") == []


def test_short_mechanism_below_floor_cannot_be_registered(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(mechanism="Too short to be a real mechanism."))
    client = FakeSupabaseClient()

    with pytest.raises(IntakeRejected):
        register_manifest(path, client)
    assert client.rows("tributes") == []


def test_registered_row_carries_full_frontmatter_for_lossless_queries(tmp_path):
    path = write_manifest(tmp_path, manifest_dict())
    client = FakeSupabaseClient()

    row = register_manifest(path, client)

    assert row["frontmatter"]["entry_rules"] == manifest_dict()["entry_rules"]
    assert row["manifest_path"] == str(path)
