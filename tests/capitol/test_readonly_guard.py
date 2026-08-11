"""The read-only invariant for ``capitol/`` (D-030, D-019, D-045).

Cloned from ``tests/mission_control/test_readonly_guard.py`` — the package it
guarded is deleted the moment this track merges (D-119), and the invariant is
not deleted with it. Same recursive discovery for the same reason: a
hand-maintained module list guards only the files someone remembered to add,
and the module where a write would most plausibly appear is the one nobody
remembers.

Two halves, and the second is the one that matters. The first asserts no
write-capable Supabase call exists anywhere under ``capitol/``. The second
plants such a call into a throwaway copy of every real module and asserts the
scan trips on it — because a guard that has never been observed to fail is
indistinguishable from a guard that cannot.
"""
from __future__ import annotations

from pathlib import Path

import pytest

WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CAPITOL = REPO_ROOT / "capitol"

#: Recursive: ``capitol/site/`` and any future sub-package is covered the day
#: it lands, not the day someone recalls this tuple exists.
GUARDED_MODULES = tuple(sorted(str(p.relative_to(REPO_ROOT)) for p in CAPITOL.glob("**/*.py")))


def test_guard_discovers_the_whole_package():
    """If the package moves or the glob breaks, fail loudly rather than
    silently guarding nothing."""
    assert len(GUARDED_MODULES) >= 8, f"expected the full package, found {GUARDED_MODULES}"
    for expected in (
        "capitol/export/envelope.py",
        "capitol/export/readers.py",
        "capitol/export/runner.py",
        "capitol/export/snapshots.py",
        "capitol/export/__main__.py",
    ):
        assert expected in GUARDED_MODULES, f"{expected} is not being guarded"


def _write_capable_calls(source: str) -> "list[str]":
    return [name for name in WRITE_METHOD_NAMES if f".{name}(" in source]


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_module_contains_no_write_capable_supabase_calls(path):
    source = (REPO_ROOT / path).read_text(encoding="utf-8")
    assert _write_capable_calls(source) == [], (
        f"{path} must never call a write-capable Supabase method — the Capitol is read-only "
        "forever (D-030)"
    )


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_guard_bites_on_a_planted_write(path, tmp_path):
    """Prove the guard can actually fail.

    A copy of the real module's source, with ``.insert(...)`` appended, is
    written to a scratch file (never the real one) and the same check the test
    above runs must flag it.
    """
    real_source = (REPO_ROOT / path).read_text(encoding="utf-8")
    planted = real_source + "\n\n_evil = None\n_evil.insert({'unauthorized': True}).execute()\n"
    planted_file = tmp_path / Path(path).name
    planted_file.write_text(planted, encoding="utf-8")

    assert _write_capable_calls(planted_file.read_text(encoding="utf-8")) == ["insert"], (
        "the guard failed to catch a planted write-capable call"
    )


def test_no_module_imports_mission_control():
    """``capitol`` must import NOTHING from ``mission_control`` (D-119).

    That package is deleted in the commit right after this track merges. An
    import of it would not fail a type check or a lint run — it would fail at
    the operator's next export, silently, on the machine where the dashboard is
    the thing telling them whether anything is wrong.
    """
    offenders = []
    for path in GUARDED_MODULES:
        source = (REPO_ROOT / path).read_text(encoding="utf-8")
        if "mission_control" not in source:
            continue
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith(("import mission_control", "from mission_control")):
                offenders.append(f"{path}: {stripped}")
    assert offenders == [], (
        "capitol must not import mission_control — that package is deleted right after this "
        f"lands (D-119): {offenders}"
    )


def test_import_guard_bites_on_a_planted_import(tmp_path):
    """The no-import scan must be able to fail too."""
    planted = tmp_path / "planted.py"
    planted.write_text("from mission_control.data import MissionControlReader\n", encoding="utf-8")
    offenders = [
        line.strip()
        for line in planted.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith(("import mission_control", "from mission_control"))
    ]
    assert offenders, "the no-import guard failed to catch a planted mission_control import"


def test_capitol_modules_import_without_mission_control_on_the_path(monkeypatch):
    """Strongest form of the same claim: the import actually resolves without it.

    ``sys.modules`` is poisoned so that any attempt to import
    ``mission_control`` raises, then the whole exporter is imported fresh. A
    transitive import — one this file's text scan could not see — fails here.
    """
    import importlib
    import sys

    for name in [n for n in sys.modules if n == "capitol" or n.startswith("capitol.")]:
        monkeypatch.delitem(sys.modules, name, raising=False)

    class _Forbidden:
        def __getattr__(self, item):
            raise AssertionError("capitol imported mission_control (D-119 forbids it)")

    monkeypatch.setitem(sys.modules, "mission_control", _Forbidden())

    for module in (
        "capitol.export",
        "capitol.export.arena_map",
        "capitol.export.envelope",
        "capitol.export.local_sources",
        "capitol.export.provenance",
        "capitol.export.readers",
        "capitol.export.runner",
        "capitol.export.snapshots",
    ):
        importlib.import_module(module)
