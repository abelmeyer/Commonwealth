"""D-201: the MLflow launchd LaunchAgent stays loopback-only, restart-on-exit,
logs under data/, and points at the entry point the repo actually ships.
"""
from __future__ import annotations

import pathlib
import plistlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PLIST_PATH = REPO_ROOT / "ops" / "launchd" / "com.commonwealth.mlflow.plist"


def _load() -> dict:
    with open(PLIST_PATH, "rb") as f:
        return plistlib.load(f)


def test_plist_exists_and_parses():
    assert PLIST_PATH.is_file(), f"missing {PLIST_PATH}"
    plist = _load()
    assert isinstance(plist, dict)


def test_label():
    assert _load()["Label"] == "com.commonwealth.mlflow"


def test_run_at_load_and_keep_alive():
    plist = _load()
    assert plist["RunAtLoad"] is True
    # KeepAlive must be truthy so a dead MLflow process is relaunched — this
    # is the whole point of using launchd instead of a job-scoped nohup.
    keep_alive = plist["KeepAlive"]
    assert keep_alive is True or keep_alive == {} or (
        isinstance(keep_alive, dict) and keep_alive
    )


def test_binds_loopback_only():
    plist = _load()
    env = plist.get("EnvironmentVariables", {})
    assert env.get("MLFLOW_SERVER_HOST") == "127.0.0.1"
    # never a routable interface anywhere in the file
    flat = repr(plist)
    assert "0.0.0.0" not in flat


def test_logs_under_data_dir():
    plist = _load()
    for key in ("StandardOutPath", "StandardErrorPath"):
        path = plist[key]
        assert "__HOME__/Commonwealth/data/" in path
        assert path.endswith(".log")


def test_placeholder_present_never_a_real_home():
    plist = _load()
    flat = repr(plist)
    assert "__HOME__" in flat
    # A plist cannot expand `~`; guard against someone hardcoding a real
    # operator home directory (e.g. /Users/<name>) into the checked-in file.
    assert "/Users/" not in flat


def test_program_references_existing_entry_point():
    plist = _load()
    args = plist["ProgramArguments"]
    assert len(args) >= 2
    assert args[0].endswith("/.venv/bin/python")
    entry_point = args[1]
    assert entry_point == "__HOME__/Commonwealth/run_mlflow_server.py"
    # The referenced entry point must actually exist in this repo — the
    # LaunchAgent is only correct if run_mlflow_server.py keeps this name.
    resolved = REPO_ROOT / entry_point.split("Commonwealth/", 1)[1]
    assert resolved.is_file(), f"entry point missing: {resolved}"


def test_working_directory_is_the_checkout():
    plist = _load()
    assert plist["WorkingDirectory"] == "__HOME__/Commonwealth"
