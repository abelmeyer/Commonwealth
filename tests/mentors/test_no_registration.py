"""A Mentor DRAFTS; it never registers (CLAUDE.md, SPEC §10, task charter).

Proved the same way ``tests/mission_control/test_readonly_guard.py`` proves
Mission Control never gains a write path: a static source scan for the
forbidden imports and calls, PLUS a test that plants a violation in a
throwaway copy to prove the scan can actually fail and is not a guard that
always trivially passes.

Three things are checked because there are three ways this package could
quietly stop being a Mentor:

1. It could import ``cornucopia.trials`` and read or increment the MLflow
   trial counter directly instead of taking a snapshot from the caller.
2. It could import ``intake.registrar`` (or construct a Supabase client
   itself) and register a manifest instead of only ever writing one to disk
   as a draft.
3. It could import a real LLM SDK and stop being text-in/text-out only.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

REPO_ROOT = Path(__file__).resolve().parents[2]
MENTORS_DIR = REPO_ROOT / "mentors"
MENTORS_MODULES = sorted(MENTORS_DIR.glob("*.py"))

FORBIDDEN_IMPORT_PREFIXES = (
    "cornucopia",  # trial counter and everything else in the data layer
    "intake",  # the Supabase registration path
    "supabase",  # a real database client
    "mlflow",  # the trial-counter backend directly
    "openai",
    "anthropic",
    "requests",
    "httpx",
    "urllib",
)

WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc", "register_trial")


def _imported_module_names(source: str) -> "list[str]":
    tree = ast.parse(source)
    names: "list[str]" = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def _forbidden_imports(source: str) -> "list[str]":
    violations = []
    for name in _imported_module_names(source):
        top = name.split(".")[0]
        if top in FORBIDDEN_IMPORT_PREFIXES:
            violations.append(name)
    return violations


def _write_capable_calls(source: str) -> "list[str]":
    return [name for name in WRITE_METHOD_NAMES if f".{name}(" in source]


@pytest.mark.parametrize("path", MENTORS_MODULES, ids=lambda p: p.name)
def test_module_imports_nothing_that_could_register_or_reach_a_network(path):
    source = path.read_text(encoding="utf-8")
    assert _forbidden_imports(source) == [], f"{path} must never import a registration/network path"


@pytest.mark.parametrize("path", MENTORS_MODULES, ids=lambda p: p.name)
def test_module_contains_no_write_capable_calls(path):
    source = path.read_text(encoding="utf-8")
    assert _write_capable_calls(source) == [], f"{path} must never call a write-capable method"


def test_mentors_package_has_no_cornucopia_trials_dependency_at_all():
    """Belt-and-suspenders over the per-file scan above: across every module
    in the package, no *import statement* (as opposed to prose in a
    docstring explaining that none exists) may reference ``cornucopia`` at
    all — the trial counter or anything else in the data layer."""
    all_imports = [
        name
        for path in MENTORS_MODULES
        for name in _imported_module_names(path.read_text(encoding="utf-8"))
    ]
    assert not any(name == "cornucopia" or name.startswith("cornucopia.") for name in all_imports)


# --- prove the guard can actually fail, not just always pass ------------------


@pytest.mark.parametrize("path", MENTORS_MODULES, ids=lambda p: p.name)
def test_import_guard_bites_on_a_planted_forbidden_import(path, tmp_path):
    real_source = path.read_text(encoding="utf-8")
    planted_source = real_source + "\n\nfrom cornucopia.trials import TrialRegistry  # planted violation\n"
    planted_file = tmp_path / path.name
    planted_file.write_text(planted_source, encoding="utf-8")

    violations = _forbidden_imports(planted_file.read_text(encoding="utf-8"))

    assert violations == ["cornucopia.trials"], "the guard failed to catch a planted forbidden import"


def test_write_call_guard_bites_on_a_planted_write():
    planted_source = "_evil = None\n_evil.upsert({'unauthorized': True}).execute()\n"
    assert _write_capable_calls(planted_source) == ["upsert"]
