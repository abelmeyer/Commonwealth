"""Every emitted snapshot validates against its committed JSON Schema.

Two layers, and the first exists because the second would otherwise prove
nothing: the validator in ``_schema.py`` is itself tested against documents it
MUST reject. A validator that returns "no errors" for everything would make
every schema test below green while enforcing nothing at all.
"""
from __future__ import annotations

import json

import pytest

from capitol.export.runner import SNAPSHOT_NAMES
from tests.capitol import _schema

# --------------------------------------------------------------------------
# The validator must be able to fail
# --------------------------------------------------------------------------


def test_validator_rejects_a_wrong_type():
    assert _schema.validate("nope", {"type": "object"})


def test_validator_rejects_a_missing_required_property():
    errors = _schema.validate({}, {"type": "object", "required": ["name"]})
    assert any("name" in e for e in errors)


def test_validator_rejects_an_unexpected_property():
    schema = {"type": "object", "additionalProperties": False, "properties": {"a": {}}}
    assert _schema.validate({"a": 1, "b": 2}, schema)


def test_validator_rejects_a_bad_enum_and_const():
    assert _schema.validate("maybe", {"enum": ["live", "empty"]})
    assert _schema.validate(2, {"const": 1})


def test_validator_rejects_a_bad_pattern():
    assert _schema.validate("2026-08-11", {"type": "string", "pattern": "^[0-9]{4}$"})


def test_validator_does_not_accept_a_float_as_an_integer():
    """``677.0`` is an integer to the JSON Schema spec and a red flag here: a
    count parsed as a float means the parser fell through to the wrong branch."""
    assert _schema.validate(677.0, {"type": "integer"})
    assert _schema.validate(677, {"type": "integer"}) == []


def test_validator_enforces_not_and_oneof():
    """The three-state rule is expressed with ``not`` and ``oneOf``; if the
    validator ignored either, every snapshot would pass regardless of status."""
    assert _schema.validate({"note": "x"}, {"not": {"required": ["note"]}})
    two_branches = {"oneOf": [{"type": "object"}, {"required": []}]}
    assert _schema.validate({}, two_branches), "matching two branches must fail oneOf"


def test_validator_refuses_to_silently_skip_an_unknown_keyword():
    with pytest.raises(_schema.UnsupportedSchemaKeyword):
        _schema.validate({"a": 1}, {"type": "object", "minProperties": 5})


def test_validator_accepts_a_document_that_should_pass():
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["status"],
        "properties": {"status": {"enum": ["live"]}},
    }
    assert _schema.validate({"status": "live"}, schema) == []


# --------------------------------------------------------------------------
# The schemas themselves
# --------------------------------------------------------------------------


@pytest.mark.parametrize("name", SNAPSHOT_NAMES)
def test_every_snapshot_has_a_committed_schema(name, schemas_dir):
    assert (schemas_dir / f"{name}.schema.json").is_file(), (
        f"{name}.json is written with no schema to check it against"
    )


@pytest.mark.parametrize("name", SNAPSHOT_NAMES)
def test_schema_declares_its_own_identity(name, schemas_dir):
    schema = _schema.load_schema(schemas_dir, name)
    assert schema["properties"]["name"]["const"] == name
    assert schema["properties"]["schema_version"]["const"] == 1
    assert schema["required"] == ["schema_version", "name", "provenance", "data"]


@pytest.mark.parametrize("name", SNAPSHOT_NAMES)
def test_schemas_share_one_envelope(name, schemas_dir):
    """The envelope is copied into ten files; drift between them would let one
    snapshot quietly stop carrying provenance, or stop requiring a note."""
    reference = _schema.load_schema(schemas_dir, "meta")
    schema = _schema.load_schema(schemas_dir, name)
    assert schema["properties"]["provenance"] == reference["properties"]["provenance"]
    assert schema["required"] == reference["required"]
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize("name", SNAPSHOT_NAMES)
def test_the_schema_requires_a_note_whenever_the_status_is_not_live(name, schemas_dir):
    """CONTRACT rule 3, checked as behaviour rather than by reading the file:
    a non-live snapshot with no note must fail its own schema."""
    schema = _schema.load_schema(schemas_dir, name)
    for status in ("empty", "unavailable"):
        document = {
            "schema_version": 1,
            "name": name,
            "provenance": {
                "generated_at_utc": "2026-08-11T09:00:00Z",
                "git_sha": None,
                "git_dirty": None,
                "source": "test",
                "status": status,
            },
            "data": {},
        }
        assert _schema.validate(document, schema), (
            f"{name}.schema.json accepts a {status} snapshot with no note"
        )


def test_the_trials_schema_forbids_a_global_n_it_could_not_measure(schemas_dir):
    """The named CONTRACT case, hand-forged. Without this, "every emitted file
    validates" could be green because the schema permits everything."""
    schema = _schema.load_schema(schemas_dir, "trials")
    forged = {
        "schema_version": 1,
        "name": "trials",
        "provenance": {
            "generated_at_utc": "2026-08-11T09:00:00Z",
            "git_sha": None,
            "git_dirty": None,
            "source": "forged",
            "status": "unavailable",
            "note": "no credentials",
        },
        "data": {"global_n": 0, "by_scope": [], "counter_of_record": "MLflow"},
    }
    assert _schema.validate(forged, schema), (
        "an 'unavailable' trials snapshot carrying global_n: 0 must fail its schema"
    )

    forged["provenance"]["status"] = "empty"
    forged["provenance"]["note"] = "the mirror was read and is empty"
    assert _schema.validate(forged, schema) == [], (
        "the same zero is legitimate once we have actually looked"
    )


def test_real_export_validates_against_every_schema(real_export, schemas_dir):
    for path in real_export.paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        schema = _schema.load_schema(schemas_dir, path.stem)
        assert schema is not None, f"no schema for {path.name}"
        _schema.assert_valid(document, schema, label=path.name)


def test_empty_world_export_validates_against_every_schema(empty_export, schemas_dir):
    """The empty world is the shape most likely to break a schema — omitted
    keys everywhere — and is exactly the shape shipping today."""
    for path in empty_export.paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        _schema.assert_valid(
            document, _schema.load_schema(schemas_dir, path.stem), label=f"empty:{path.name}"
        )
