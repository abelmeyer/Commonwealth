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
GUARDED_MODULES = ("mission_control/data.py", "mission_control/realtime.py")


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
