"""Structural proof of the Round 10 charter's hard constraints.

"NO registration, NO trial spend, NO fixtures/real backtests — evaluating a
slate hypothesis against real data is the funnel's job, spends a real
trial, and is operator-gated. A worker that 'just checks' one on real data
has contaminated the slate."

These tests make that a property of the source tree, not a promise: no
module under ``tributes/`` (or its tests) can import the trial counter, the
intake registrar, the PIT loaders, the storage layer, or touch
``fixtures/``. If a future edit adds such an import, this fails before any
reviewer has to notice.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TRIBUTES_SOURCES = sorted((REPO_ROOT / "tributes").rglob("*.py"))
TEST_SOURCES = sorted((REPO_ROOT / "tests" / "tributes").rglob("*.py"))

# Module roots whose import from tributes/ would mean registration, trial
# spend, or a real-data read. Matched as `import X` / `from X` prefixes.
FORBIDDEN_IMPORT_ROOTS = [
    "mlflow",            # trial spend
    "intake",            # registration
    "arcticdb",          # the real store
    "cornucopia.loaders",  # PIT loaders over the real store
    "cornucopia.trials",   # the trial counter
    "funnel",            # the operator-gated evaluation pipeline
    "supabase",          # the system of record
]

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_][\w.]*)", re.MULTILINE)


def _imports_of(path: Path) -> list[str]:
    return _IMPORT_RE.findall(path.read_text(encoding="utf-8"))


def test_tributes_package_exists_and_is_nonempty():
    assert len(TRIBUTES_SOURCES) >= 5  # 4 strategies + package inits


@pytest.mark.parametrize("path", TRIBUTES_SOURCES + TEST_SOURCES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_forbidden_imports(path):
    hits = [
        imp
        for imp in _imports_of(path)
        for root in FORBIDDEN_IMPORT_ROOTS
        if imp == root or imp.startswith(root + ".")
    ]
    assert hits == [], f"{path}: forbidden import(s) {hits} — slate contamination path"


@pytest.mark.parametrize("path", TRIBUTES_SOURCES + TEST_SOURCES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_fixture_or_data_paths(path):
    """No module here may even name the real-data locations."""
    text = path.read_text(encoding="utf-8")
    if path.name == "test_no_contamination.py":
        pytest.skip("this guard names the paths in order to forbid them")
    for needle in ("fixtures/real", "data/arctic"):
        assert needle not in text, f"{path}: references {needle!r} — real-data path"
