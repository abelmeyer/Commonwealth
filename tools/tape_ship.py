#!/usr/bin/env python3
"""Ship the droplet's closed tape days to R2, verify, then prune (D-193).

Run by .github/workflows/tape-ship.yml on a GitHub-hosted runner:

    python tools/tape_ship.py --host 64.225.31.215 --key ~/.ssh/droplet [--dry-run]

The droplet is reached only through its gate (``tape-compact``, ``tape-days``,
``tape-pull``, ``tape-prune``); R2 is reached with the four ``R2_*`` variables
from the environment, which this program never prints. ``--store-dir`` swaps R2
for a local directory — a rehearsal that needs no credential.

Exit 0 iff every ready day was shipped and verified; 1 otherwise.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.tape import ship  # noqa: E402  (stdlib-only module)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="list what would be uploaded; compact, upload and prune nothing")
    ap.add_argument("--store-dir", type=Path, default=None,
                    help="a local directory instead of R2 (rehearsal)")
    args = ap.parse_args(argv)

    store = ship.DirStore(args.store_dir) if args.store_dir else ship.R2Store()
    report = ship.ship(ship.SshDroplet(args.host, args.key), store, dry_run=args.dry_run)
    print(f"== tape-ship: {report.summary()}")
    for line in report.refused_prunes:
        print(f"  prune refused: {line}")
    for line in report.errors:
        print(f"  ERROR {line}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
