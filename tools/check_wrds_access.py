#!/usr/bin/env python3
"""Preflight for WRDS: can this machine log in, and which libraries does the
account actually see? (D-142)

Run once after Duke approves the account. It connects with WRDS_USERNAME from
.env (or --user), lists the libraries the subscription grants, checks the ones
the pre-registered hypotheses need, runs ONE tiny read on a pre-holdout date
to prove queries work, and writes the full inventory to data/wrds/ (gitignored).
It never prints the password, never reads a holdout date, never writes a CRSP
row anywhere inside the repository.

Usage:
    python tools/check_wrds_access.py            # uses WRDS_USERNAME from .env
    python tools/check_wrds_access.py --user me  # explicit username

Exit 0 if CRSP is reachable, 1 otherwise, 2 if the login itself failed.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: library -> (why we want it, which hypotheses / tracks)
WANTED = {
    "crsp": ("daily prices, delisting returns — the survivorship-free core", "H5 H6 H7 H9, every D2 backtest"),
    "comp": ("Compustat fundamentals (funda/fundq) with report dates", "H6 PEAD; cross-check of our EDGAR PIT loader"),
    "ibes": ("analyst estimates and actuals with announcement dates", "H6 PEAD (earnings surprise)"),
    "ff": ("Fama–French factor returns", "H5 residual momentum (factor neutralisation)"),
    "tfn": ("Thomson/Refinitiv 13F holdings (s34)", "H9 13F cloning event study"),
    "wrdssec": ("WRDS SEC filings index / 13F", "H9 (filing dates)"),
    "taqmsec": ("TAQ millisecond trades & quotes", "microstructure research only (no D2 live)"),
    "optionm": ("OptionMetrics IvyDB", "Options Lab (SPEC §14) research surface"),
    "trace": ("TRACE corporate bond prints", "reference only"),
    "audit": ("Audit Analytics", "reference only"),
}
CORE = ("crsp",)


def load_dotenv_username() -> str | None:
    env = REPO / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("WRDS_USERNAME="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return os.environ.get("WRDS_USERNAME")


def verdict(libraries: "list[str]") -> "tuple[list[str], list[str], bool]":
    """Pure: (present, missing, ready) over a library list — unit-testable."""
    have = {lib.lower() for lib in libraries}
    present = [lib for lib in WANTED if lib in have]
    missing = [lib for lib in WANTED if lib not in have]
    return present, missing, all(lib in have for lib in CORE)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--user", help="WRDS username (default: WRDS_USERNAME from .env)")
    args = parser.parse_args()
    user = args.user or load_dotenv_username()
    if not user:
        print("WRDS: no username — add WRDS_USERNAME=<your username> to .env (not the password)")
        return 2
    try:
        import wrds
    except ImportError:
        print("WRDS: the `wrds` package is not installed — pip install -r requirements-wrds.txt")
        return 2

    print(f"WRDS: connecting as {user} (a Duo push may appear on your phone)…")
    try:
        db = wrds.Connection(wrds_username=user)
    except Exception as exc:  # noqa: BLE001 — the whole point is to report it
        print(f"WRDS: LOGIN FAILED ({type(exc).__name__}: {exc})")
        return 2
    print("WRDS: connected")

    libraries = sorted(db.list_libraries())
    present, missing, ready = verdict(libraries)
    print(f"libraries visible: {len(libraries)}")
    for lib in present:
        why, hyps = WANTED[lib]
        print(f"  {lib:9s} PRESENT  — {why} · {hyps}")
    for lib in missing:
        why, hyps = WANTED[lib]
        print(f"  {lib:9s} absent   — {why} · {hyps}")

    probe = "not run"
    if ready:
        try:
            # one row, one pre-holdout day (RULES §1: D2 holdout starts 2024-07-01)
            frame = db.raw_sql(
                "select count(*) as n from crsp.dsf where date = '2023-01-03'"
            )
            probe = f"crsp.dsf rows on 2023-01-03 = {int(frame['n'].iloc[0])}"
        except Exception as exc:  # noqa: BLE001
            probe = f"FAILED ({type(exc).__name__})"
    print(f"read probe: {probe}")

    out_dir = REPO / "data" / "wrds"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    inventory = out_dir / "inventory.txt"
    lines = [f"# WRDS library inventory · {user} · {stamp}", ""]
    for lib in libraries:
        try:
            tables = db.list_tables(library=lib)
            lines.append(f"{lib}: {len(tables)} tables")
        except Exception:  # noqa: BLE001
            lines.append(f"{lib}: (tables not listable)")
    inventory.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"inventory written: {inventory.relative_to(REPO)} (gitignored)")
    print("verdict: READY FOR D2 RESEARCH" if ready else "verdict: CRSP NOT VISIBLE — D2 research is blocked on the subscription")
    db.close()
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
