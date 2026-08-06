"""Intake exceptions. Rejection is always loud: raise with the reason, never
a silent skip or a swallowed return value."""
from __future__ import annotations

from pathlib import Path
from typing import Union


class IntakeRejected(Exception):
    """A manifest failed validation and cannot be registered.

    Carries the full list of linter error strings (``tools.lint_manifests``
    errors, e.g. missing/short mechanism, bad enum, missing field) so the
    caller sees exactly why, not just that something failed.
    """

    def __init__(self, path: Union[str, Path], errors: "list[str]") -> None:
        self.path = Path(path)
        self.errors = list(errors)
        joined = "; ".join(self.errors) if self.errors else "(no errors given)"
        super().__init__(f"{self.path}: rejected at intake — {joined}")
