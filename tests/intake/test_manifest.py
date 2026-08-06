"""intake.manifest.load_and_validate — the only entry point into intake.

Proves the hard CLAUDE.md invariant: a manifest lacking a mechanism paragraph
cannot become a ValidatedManifest, and rejection is loud (raises with the
reason), never a silent skip.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from intake.errors import IntakeRejected  # noqa: E402
from intake.manifest import ValidatedManifest, load_and_validate  # noqa: E402
from tests.intake.manifest_fixtures import manifest_dict, write_manifest  # noqa: E402


def test_valid_manifest_loads(tmp_path):
    path = write_manifest(tmp_path, manifest_dict())
    validated = load_and_validate(path)
    assert isinstance(validated, ValidatedManifest)
    assert validated.tribute_id == "T-0042"
    assert validated.frontmatter["mechanism"] == manifest_dict()["mechanism"]


def test_missing_mechanism_raises_loudly(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(mechanism=""))
    with pytest.raises(IntakeRejected) as excinfo:
        load_and_validate(path)
    assert "mechanism" in str(excinfo.value)
    assert any("mechanism" in e for e in excinfo.value.errors)


def test_absent_mechanism_key_raises_loudly(tmp_path):
    data = manifest_dict()
    del data["mechanism"]
    path = write_manifest(tmp_path, data)
    with pytest.raises(IntakeRejected) as excinfo:
        load_and_validate(path)
    assert any("mechanism" in e for e in excinfo.value.errors)


def test_short_mechanism_below_floor_raises_loudly(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(mechanism="Momentum works because investors underreact."))
    with pytest.raises(IntakeRejected) as excinfo:
        load_and_validate(path)
    assert any("mechanism" in e for e in excinfo.value.errors)


def test_template_placeholder_mechanism_raises_loudly(tmp_path):
    data = manifest_dict(
        mechanism="One-paragraph economic mechanism: who pays us and why they "
        "keep doing it. REQUIRED. No mechanism, no entry."
    )
    path = write_manifest(tmp_path, data)
    with pytest.raises(IntakeRejected) as excinfo:
        load_and_validate(path)
    assert any("mechanism" in e for e in excinfo.value.errors)


def test_no_mechanism_never_returns_a_validated_manifest(tmp_path):
    """Even if a caller ignores the exception type, there is no return value
    to mistake for success — the function either raises or returns a fully
    validated manifest, never something in between."""
    path = write_manifest(tmp_path, manifest_dict(mechanism=""))
    try:
        result = load_and_validate(path)
    except IntakeRejected:
        result = None
    assert result is None


def test_missing_frontmatter_raises_loudly(tmp_path):
    path = tmp_path / "bad.md"
    path.write_text("no frontmatter here\n", encoding="utf-8")
    with pytest.raises(IntakeRejected):
        load_and_validate(path)


def test_bad_enum_field_raises_loudly(tmp_path):
    path = write_manifest(tmp_path, manifest_dict(district="D9"))
    with pytest.raises(IntakeRejected) as excinfo:
        load_and_validate(path)
    assert any("district" in e for e in excinfo.value.errors)
