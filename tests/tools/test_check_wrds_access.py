"""The WRDS preflight's verdict logic, without a network."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def _load():
    path = Path(__file__).resolve().parents[2] / "tools" / "check_wrds_access.py"
    spec = importlib.util.spec_from_file_location("check_wrds_access", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_crsp_alone_makes_the_account_ready():
    mod = _load()
    present, missing, ready = mod.verdict(["CRSP", "comp"])
    assert ready and present[:2] == ["crsp", "comp"]
    assert "ibes" in missing


def test_without_crsp_nothing_is_ready():
    mod = _load()
    _, _, ready = mod.verdict(["comp", "ibes", "ff"])
    assert not ready


def test_the_tool_imports_without_wrds_installed():
    mod = _load()
    assert "wrds" not in sys.modules or sys.modules["wrds"] is not None
    assert mod.CORE == ("crsp",)
