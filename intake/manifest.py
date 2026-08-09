"""Parse and validate a tribute manifest — the only entry point into intake.

Delegates ALL schema/enum/mechanism checking to ``tools.lint_manifests`` (the
existing, reviewed linter — this package imports it, never reimplements it,
per D-056/D-057). The output of :func:`load_and_validate` is a
:class:`ValidatedManifest`, which is the only object :mod:`intake.registrar`
accepts for a write — there is no way to reach the database from a manifest
that has not passed through this function.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools import lint_manifests as linter

from intake.errors import IntakeRejected


@dataclass(frozen=True)
class ValidatedManifest:
    """A manifest that has already passed ``tools.lint_manifests`` in full.

    Frozen and only ever constructed by :func:`load_and_validate` — treat
    the presence of an instance as proof the manifest was validated.
    """

    tribute_id: str
    manifest_path: Path
    frontmatter: "dict[str, Any]"


def load_and_validate(path: "str | Path") -> ValidatedManifest:
    """Parse ``path`` and run it through the full SPEC §7 linter.

    Raises :class:`intake.errors.IntakeRejected` (carrying every linter error
    string, e.g. a missing or too-short mechanism paragraph) if the manifest
    fails any check. Never returns a partially-valid result.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8")

    try:
        data = linter.parse_frontmatter(text)
    except linter.ManifestError as exc:
        raise IntakeRejected(path, exc.errors) from exc

    errors = linter.validate_manifest(data)
    if errors:
        raise IntakeRejected(path, errors)

    return ValidatedManifest(tribute_id=data["id"], manifest_path=path, frontmatter=data)
