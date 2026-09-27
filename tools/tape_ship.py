#!/usr/bin/env python3
"""Ship the droplet's closed tape days to R2, verify, then prune (D-193).

Run by .github/workflows/tape-ship.yml on a GitHub-hosted runner:

    python tools/tape_ship.py --host 64.225.31.215 --key ~/.ssh/droplet [--dry-run]

The droplet is reached only through its gate (``tape-compact``, ``tape-days``,
``tape-pull``, ``tape-prune``); R2 is reached only through ``tools/r2_budget.py``
(D-194: every call counted against the free-tier caps; it reads the four
``R2_*`` variables itself and never prints them). ``--store-dir`` swaps R2
for a local directory — a rehearsal that needs no credential.

Exit 0 iff every ready day was shipped and verified; 1 otherwise.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.tape import ship  # noqa: E402  (stdlib-only module)


class BudgetedStore:
    """``ship``'s bucket interface over the budgeted R2 door (D-194)."""

    def __init__(self, r2) -> None:
        self._r2 = r2

    def get(self, key: str):
        from tools.r2_budget import NotFound

        try:
            return self._r2.get_bytes(key)
        except NotFound:
            return None

    def put(self, key: str, data: bytes) -> None:
        self._r2.put_bytes(key, data)

    def close(self) -> None:
        self._r2.close()


def open_r2() -> BudgetedStore:
    from tools.r2_budget import BudgetedR2, R2NotConfigured

    try:
        return BudgetedStore(BudgetedR2.from_env())
    except R2NotConfigured as exc:
        raise SystemExit(f"R2 not configured: {exc}") from None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="list what would be uploaded; compact, upload and prune nothing")
    ap.add_argument("--store-dir", type=Path, default=None,
                    help="a local directory instead of R2 (rehearsal)")
    args = ap.parse_args(argv)

    store = ship.DirStore(args.store_dir) if args.store_dir else open_r2()
    try:
        report = ship.ship(ship.SshDroplet(args.host, args.key), store, dry_run=args.dry_run)
    finally:
        if not args.store_dir:
            store.close()  # writes the R2 budget ledger
    print(f"== tape-ship: {report.summary()}")
    for line in report.refused_prunes:
        print(f"  prune refused: {line}")
    for line in report.errors:
        print(f"  ERROR {line}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
