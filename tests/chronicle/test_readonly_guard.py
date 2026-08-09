"""The read-only invariant (mirrors ``tests/mission_control/test_readonly_guard.py``).

Chronicle is a research-log generator, not a system-of-record writer: it must
never call an insert/update/delete/upsert/rpc method on the Supabase client.
"""
from __future__ import annotations

from pathlib import Path

import pytest

WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc")
GUARDED_MODULES = tuple(sorted(str(p) for p in Path("chronicle").glob("*.py")))


def test_guard_discovers_the_whole_package():
    assert len(GUARDED_MODULES) >= 5, f"expected the full package, found {GUARDED_MODULES}"
    assert "chronicle/reader.py" in GUARDED_MODULES
    assert "chronicle/generator.py" in GUARDED_MODULES


def _write_capable_calls(source: str) -> "list[str]":
    return [name for name in WRITE_METHOD_NAMES if f".{name}(" in source]


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_module_contains_no_write_capable_supabase_calls(path):
    source = Path(path).read_text()
    assert _write_capable_calls(source) == [], f"{path} must never call a write-capable Supabase method"


@pytest.mark.parametrize("path", GUARDED_MODULES)
def test_guard_bites_on_a_planted_write(path, tmp_path):
    real_source = Path(path).read_text()
    planted_source = real_source + "\n\n_evil = None\n_evil.insert({'unauthorized': True}).execute()\n"
    planted_file = tmp_path / Path(path).name
    planted_file.write_text(planted_source)

    violations = _write_capable_calls(planted_file.read_text())

    assert violations == ["insert"], "the guard failed to catch a planted write-capable call"
