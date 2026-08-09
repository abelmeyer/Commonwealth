"""The CLAUDE.md invariant, checked structurally rather than promised.

"LLM-based components (Mentors, Prosecutor, audits, MiroFish) have ZERO write
access to orders, allocations, or risk config."

A comment saying so is worth nothing the day someone adds a convenience import.
These tests read the package's own source and assert the shape that makes the
invariant true: no I/O, no network, no subprocess, no imports outside this
package, and one outbound seam that can only exchange text. If a future change
needs any of that, one of these tests fails and the change becomes a decision
instead of an accident.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

import prosecutor
from prosecutor import Prosecutor, ScriptedLlmClient
from prosecutor.llm import LlmClient
from tests.prosecutor.fixtures import defective_dossier

PACKAGE_DIR = Path(prosecutor.__file__).resolve().parent
MODULES = sorted(PACKAGE_DIR.glob("*.py"))

#: Everything this package is allowed to import. Notably absent: the execution,
#: risk and allocation paths, anything that touches Supabase or MLflow, and any
#: HTTP client. The Prosecutor reads a dossier and returns an argument.
ALLOWED_IMPORT_ROOTS = {
    "prosecutor",  # itself
    "__future__", "ast", "dataclasses", "datetime", "enum", "json", "typing",
}

#: Names whose presence would mean the package can reach outside itself.
FORBIDDEN_NAMES = (
    "open", "exec", "eval", "compile", "__import__", "input",
)
FORBIDDEN_IMPORT_ROOTS = {
    "os", "sys", "io", "pathlib", "shutil", "subprocess", "socket", "http",
    "urllib", "requests", "httpx", "sqlite3", "psycopg2", "supabase", "mlflow",
    "boto3", "anthropic", "openai",
}


def module_trees():
    for path in MODULES:
        yield path, ast.parse(path.read_text(encoding="utf-8"))


def test_the_package_is_not_empty():
    """Guards the tests below from passing by finding nothing to check."""
    assert len(MODULES) >= 6


def test_the_package_imports_nothing_outside_its_allowlist():
    for path, tree in module_trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [(node.module or "").split(".")[0]] if node.level == 0 else []
            else:
                continue
            for root in roots:
                assert root in ALLOWED_IMPORT_ROOTS, (
                    f"{path.name} imports {root!r}, which is outside the Prosecutor's "
                    "allowlist — see the CLAUDE.md zero-write-access invariant"
                )
                assert root not in FORBIDDEN_IMPORT_ROOTS


def test_the_package_performs_no_io_and_evaluates_nothing():
    for path, tree in module_trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in FORBIDDEN_NAMES, (
                    f"{path.name} calls {node.func.id}() — the Prosecutor returns its "
                    "filing; the caller persists it"
                )
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"write", "write_text", "write_bytes", "system"}, (
                    f"{path.name} calls .{node.attr}() — this package stores nothing"
                )


def test_the_llm_seam_can_only_exchange_text():
    """The whole capability surface granted to a model, in one assertion."""
    methods = [
        name
        for name, _ in inspect.getmembers(LlmClient, inspect.isfunction)
        if not name.startswith("_")
    ]
    assert methods == ["complete"]
    signature = inspect.signature(ScriptedLlmClient.complete)
    assert list(signature.parameters) == ["self", "prompt", "system"]
    # Annotations are strings under `from __future__ import annotations`.
    assert signature.return_annotation == "str"
    assert signature.parameters["prompt"].annotation == "str"


def test_the_package_ships_no_real_client():
    """No credentials, no endpoints, no SDK. Wiring a model is a human decision."""
    source = "\n".join(path.read_text(encoding="utf-8") for path in MODULES)
    for token in ("api_key", "API_KEY", "https://", "Bearer ", "os.environ", "getenv"):
        assert token not in source, f"{token!r} appears in the Prosecutor package"


def test_a_prosecutor_never_needs_a_client_to_work():
    assert Prosecutor().file(defective_dossier()).charges


def test_the_filing_is_returned_not_stored(tmp_path, monkeypatch):
    """A filing round-trip touches no filesystem entry the test did not make."""
    monkeypatch.chdir(tmp_path)
    Prosecutor(ScriptedLlmClient(["{}", "{}"]), clock=lambda: "t").file(defective_dossier())
    assert list(tmp_path.iterdir()) == []


# --- immutability -------------------------------------------------------------


def test_the_record_cannot_be_edited_after_filing():
    filing = Prosecutor(clock=lambda: "t").file(defective_dossier())
    with pytest.raises(Exception):
        filing.charges = ()
    with pytest.raises(Exception):
        filing.charges[0].severity = "minor"


def test_a_charge_without_evidence_cannot_be_constructed():
    from prosecutor.charges import Charge, Persona, Severity

    with pytest.raises(ValueError, match="cites no evidence"):
        Charge(
            code="VIBES",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL,
            claim="It just feels overfit.",
            reasoning="",
        )
