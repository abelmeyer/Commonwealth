#!/usr/bin/env python3
"""Run the self-hosted MLflow tracking server — THE trial counter (SPEC §3, §16).

Usage:
    python run_mlflow_server.py

Backend store is SQLite at data/mlflow/mlflow.db, artifacts at
data/mlflow/artifacts (both under the gitignored data/), bound to
127.0.0.1:5000. Loopback-only is deliberate: OSS MLflow ships no
authentication, so the server must never listen on a routable interface.

This process blocks; run it under a supervisor on the home node alongside the
recorder. If MLflow is down, no experiments run — fix MLflow first (CLAUDE.md);
the counter being unavailable is a stop condition, not an inconvenience.

Requires ``pip install -r requirements-services.txt``.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
MLFLOW_DIR = REPO_ROOT / "data" / "mlflow"

HOST = os.environ.get("MLFLOW_SERVER_HOST", "127.0.0.1")
PORT = os.environ.get("MLFLOW_SERVER_PORT", "5000")


def main() -> None:
    artifacts = MLFLOW_DIR / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    backend = f"sqlite:///{MLFLOW_DIR / 'mlflow.db'}"

    argv = [
        sys.executable, "-m", "mlflow", "server",
        "--backend-store-uri", backend,
        "--artifacts-destination", str(artifacts),
        "--host", HOST,
        "--port", PORT,
    ]
    print(f"starting mlflow server backend={backend} artifacts={artifacts} on {HOST}:{PORT}")
    # Replace this process so the supervisor supervises mlflow itself.
    os.execv(sys.executable, argv)


if __name__ == "__main__":
    main()
