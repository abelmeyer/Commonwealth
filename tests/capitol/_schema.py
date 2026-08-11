"""A minimal JSON Schema validator, written here on purpose.

``jsonschema`` is not in ``requirements-core``, ``requirements-dev`` or any
other requirements file this repo installs, and the Track CA charter forbids
adding a third-party dependency for the Capitol. So the subset of JSON Schema
the snapshot contracts actually use is implemented here, in the test helpers,
where it costs nothing at run time.

Supported keywords — everything ``capitol/export/schemas/*.schema.json`` uses
and nothing more, so an unsupported keyword raises instead of being silently
ignored (a validator that quietly skips a rule is worse than no validator):

    type (incl. lists), const, enum, required, properties,
    additionalProperties (bool), items, minLength, pattern, not, oneOf

``test_schemas.py`` self-tests this module against documents it MUST reject.
"""
from __future__ import annotations

import re
from typing import Any, List, Mapping, Optional, Sequence

_SUPPORTED = frozenset(
    {
        "$schema",
        "$id",
        "title",
        "description",
        "type",
        "const",
        "enum",
        "required",
        "properties",
        "additionalProperties",
        "items",
        "minLength",
        "pattern",
        "not",
        "oneOf",
    }
)

_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


class UnsupportedSchemaKeyword(AssertionError):
    """The schema uses a keyword this validator does not implement.

    Raised rather than ignored: a snapshot contract silently unenforced is the
    exact failure the schemas exist to prevent.
    """


def validate(document: Any, schema: "Mapping[str, Any]") -> "List[str]":
    """Return every violation as a human-readable string; ``[]`` means valid."""
    errors: "List[str]" = []
    _check(document, schema, "$", errors)
    return errors


def assert_valid(document: Any, schema: "Mapping[str, Any]", label: str = "") -> None:
    errors = validate(document, schema)
    assert not errors, f"{label or 'document'} violates its schema:\n  " + "\n  ".join(errors)


def _check(value: Any, schema: "Mapping[str, Any]", path: str, errors: "List[str]") -> None:
    unknown = set(schema) - _SUPPORTED
    if unknown:
        raise UnsupportedSchemaKeyword(f"{path}: unsupported schema keyword(s) {sorted(unknown)}")

    if "type" in schema and not _matches_type(value, schema["type"]):
        errors.append(f"{path}: expected type {schema['type']!r}, got {type(value).__name__}")
        return

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']!r}")
    if "minLength" in schema and isinstance(value, str) and len(value) < schema["minLength"]:
        errors.append(f"{path}: shorter than minLength {schema['minLength']}")
    if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
        errors.append(f"{path}: {value!r} does not match {schema['pattern']!r}")

    if "not" in schema and not validate(value, schema["not"]):
        errors.append(f"{path}: matched a schema it must not match ({schema['not']!r})")

    if "oneOf" in schema:
        matched = [i for i, branch in enumerate(schema["oneOf"]) if not validate(value, branch)]
        if len(matched) != 1:
            errors.append(
                f"{path}: matched {len(matched)} oneOf branches {matched}, expected exactly 1"
            )

    if isinstance(value, dict):
        _check_object(value, schema, path, errors)
    elif isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{index}]", errors)


def _check_object(
    value: "Mapping[str, Any]", schema: "Mapping[str, Any]", path: str, errors: "List[str]"
) -> None:
    for key in schema.get("required", ()):
        if key not in value:
            errors.append(f"{path}: missing required property {key!r}")
    properties = schema.get("properties") or {}
    for key, sub_value in value.items():
        if key in properties:
            _check(sub_value, properties[key], f"{path}.{key}", errors)
        elif schema.get("additionalProperties") is False:
            errors.append(f"{path}: property {key!r} is not allowed here")
        elif isinstance(schema.get("additionalProperties"), dict):
            _check(sub_value, schema["additionalProperties"], f"{path}.{key}", errors)


def _matches_type(value: Any, expected: "Any") -> bool:
    names: "Sequence[str]" = [expected] if isinstance(expected, str) else list(expected)
    for name in names:
        check = _TYPE_CHECKS.get(name)
        if check is None:
            raise UnsupportedSchemaKeyword(f"unsupported type name {name!r}")
        if check(value):
            return True
    return False


def load_schema(schemas_dir: Any, name: str) -> "Optional[dict]":
    """Read ``<schemas_dir>/<name>.schema.json``; None when there is no schema."""
    import json
    from pathlib import Path

    path = Path(schemas_dir) / f"{name}.schema.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
