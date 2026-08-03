#!/usr/bin/env python3
"""Preflight: is the MLflow trial counter up and queryable from this machine?

Run this before any session that registers trials (every Arena run, sweep cell,
revival, mentor submission — SPEC §3 hard rule 2). If it fails, do not run
experiments; fix MLflow first (CLAUDE.md invariant). Start the server with
``python run_mlflow_server.py``.

Checks, in order: (1) the server answers its /health endpoint, (2) the
``tribute-trials`` experiment exists (created here if absent — idempotent
setup, not a trial), (3) the counter is queryable, and prints the current
global N. Reading the counter NEVER increments it — a preflight must not
raise everyone's DSR bar.

Usage:
    python tools/check_mlflow.py

Exit code 0 if all checks pass, 1 otherwise.
"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.trials import TrialRegistry, TrialsConfig  # noqa: E402


def main() -> int:
    config = TrialsConfig()
    uri = config.tracking_uri.rstrip("/")
    print(f"Checking MLflow trial counter at {uri}\n")

    try:
        with urllib.request.urlopen(f"{uri}/health", timeout=5) as resp:
            ok = 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"  XX server     {uri} unreachable: {exc}")
        print("\nStart it on this node with: python run_mlflow_server.py")
        return 1
    if not ok:
        print(f"  XX server     /health answered non-2xx")
        return 1
    print(f"  OK server     {uri} healthy")

    try:
        registry = TrialRegistry(config)
    except ImportError:
        print("  XX client     mlflow not installed — pip install -r requirements-services.txt")
        return 1

    try:
        registry._experiment_id()
        print(f"  OK experiment {config.experiment_name!r} present")
        n = registry.trial_count()
        print(f"  OK counter    queryable — global N = {n}")
    except Exception as exc:  # noqa: BLE001 - report, never raise
        print(f"  XX counter    {exc}")
        return 1

    print("\nTrial counter live. Every backtest, sweep cell and revival logs here or does not run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
