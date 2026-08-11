"""Shared fixtures: one real export of this repo, plus an empty-world export.

The real export is session-scoped and runs ``--offline`` for two reasons.
First, it makes the suite deterministic on a machine that happens to have
Supabase credentials in ``.env`` — otherwise these tests would pass or fail
depending on whose laptop they run on. Second, no-credentials is the state the
Capitol actually runs in today, so it is the state under test.

The cost calibration (~20 s, and only where ``pyarrow`` is installed) is
measured once and handed to every export that needs it. That keeps the
determinism test honest — it compares two exports over the SAME real
measurements, floats and all — without paying for the measurement twice.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pytest

from capitol.export.local_sources import SourceUnavailable, read_calibration_report
from capitol.export.runner import export_all
from capitol.export.snapshots import ExportContext

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMAS_DIR = REPO_ROOT / "capitol" / "export" / "schemas"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def schemas_dir() -> Path:
    return SCHEMAS_DIR


@pytest.fixture(scope="session")
def calibration_loader():
    """The real calibration measurement, taken at most once for the whole run.

    On CI there is no ``pyarrow``, so this legitimately caches the
    ``SourceUnavailable`` and every export sees calibration as unavailable —
    which is itself a state the tests assert on rather than skip over.
    """
    cached: "dict[str, Any]" = {}

    def loader(_repo_root: Path) -> "Mapping[str, Any]":
        if "error" in cached:
            raise SourceUnavailable(str(cached["error"]))
        if "report" not in cached:
            try:
                cached["report"] = read_calibration_report(REPO_ROOT)
            except SourceUnavailable as exc:
                cached["error"] = exc
                raise
        return cached["report"]

    return loader


@pytest.fixture(scope="session")
def real_export(tmp_path_factory, calibration_loader):
    """One offline export of this repository — the default, no-credentials path."""
    out_dir = tmp_path_factory.mktemp("capitol-real")
    context = ExportContext(
        repo_root=REPO_ROOT, offline=True, calibration_loader=calibration_loader
    )
    return export_all(
        REPO_ROOT,
        out_dir,
        context=context,
        now=datetime(2026, 8, 11, 9, 0, 0, tzinfo=timezone.utc),
    )


@pytest.fixture
def empty_world(tmp_path):
    """A checkout-shaped directory with nothing in it.

    Not a mocked exporter: a real directory the real exporter is pointed at, so
    the honest-empty tests exercise the same code path the operator would.
    """
    root = tmp_path / "empty-repo"
    root.mkdir()
    return root


@pytest.fixture
def empty_export(empty_world, tmp_path):
    out_dir = tmp_path / "out"
    context = ExportContext(repo_root=empty_world, offline=True)
    return export_all(
        empty_world,
        out_dir,
        context=context,
        now=datetime(2026, 8, 11, 9, 0, 0, tzinfo=timezone.utc),
    )
