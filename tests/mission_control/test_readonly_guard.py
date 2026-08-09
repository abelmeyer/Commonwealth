"""The read-only invariant (D-045/D-019/D-030), extended to the realtime path (D-070 follow-up).

``tests/mission_control/test_data.py`` already scans ``data.py`` for
write-capable Supabase method names. This module (1) applies the same scan to
``realtime.py`` so the Realtime subscription path is covered too, and
(2) proves the scan is not a guard that can never fail: it plants a write
call into a throwaway copy of the source and asserts the scan trips on it.
Nothing here ever edits the real, committed source files.
"""
from __future__ import annotations

from pathlib import Path

import pytest

WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc")
# EVERY module in the package, discovered rather than listed (integrator
# follow-up to the #41 review). A hand-maintained list guards only the files
# someone remembered to add: app.py — the module holding the UI and the client,
# where a write would most plausibly appear later — was unguarded for exactly
# that reason. Discovery means a module added to the package is covered the day
# it lands, not the day someone recalls this tuple exists.
#
# Recursive ("**/*.py"), not "*.py": a flat glob only sees mission_control/'s
# direct children, so mission_control/pages/ (SPEC §15 sub-pages) would land
# unguarded despite this docstring's own claim otherwise — the same silent
# gap the #41 follow-up closed for app.py, one directory level deeper.
GUARDED_MODULES = tuple(sorted(str(p) for p in Path("mission_control").glob("**/*.py")))


def test_guard_discovers_the_whole_package():
    """If the package moves or the glob breaks, the guard must fail loudly
    rather than silently guarding nothing."""
    assert len(GUARDED_MODULES) >= 5, f"expected the full package, found {GUARDED_MODULES}"
    assert "mission_control/app.py" in GUARDED_MODULES
    assert "mission_control/data.py" in GUARDED_MODULES
    assert "mission_control/realtime.py" in GUARDED_MODULES


def test_guard_discovers_the_pages_subpackage():
    """The recursive glob must reach mission_control/pages/, not just the
    package's top-level files — a flat glob would silently skip it."""
    assert any(p.startswith("mission_control/pages/") for p in GUARDED_MODULES), (
        f"expected mission_control/pages/*.py in the guarded set, found {GUARDED_MODULES}"
    )


def _write_capable_calls(source: str) -> "list[str]":
    """The same check ``test_data.py`` inlines, extracted so this file can
    exercise it against both real source and a planted-violation fixture."""
    return [name for name in WRITE_METHOD_NAMES if f".{name}(" in source]


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_module_contains_no_write_capable_supabase_calls(path):
    source = Path(path).read_text()
    assert _write_capable_calls(source) == [], f"{path} must never call a write-capable Supabase method"


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_guard_bites_on_a_planted_write(path, tmp_path):
    """Prove the guard can actually fail, not just always pass.

    A copy of the real module's source, with `.insert(...)` appended, is
    written to a scratch file (never the real one) and the same check the
    tests above run must flag it.
    """
    real_source = Path(path).read_text()
    planted_source = real_source + "\n\n_evil = None\n_evil.insert({'unauthorized': True}).execute()\n"
    planted_file = tmp_path / Path(path).name
    planted_file.write_text(planted_source)

    violations = _write_capable_calls(planted_file.read_text())

    assert violations == ["insert"], "the guard failed to catch a planted write-capable call"
