"""``python -m capitol.export`` — write the snapshot directory, then say so.

Exit code is 0 whenever the export completed, INCLUDING when sources came back
unavailable. That is deliberate: "no credentials on this machine" is the normal
state today, and a non-zero exit would train the operator to ignore the one
that actually matters. A non-zero exit here means the exporter itself broke.

The console summary prints one line per file with its status, and repeats every
``note`` — so the operator reads the reason on the terminal, not only inside a
JSON file they would have to go open.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from capitol.export.runner import DEFAULT_OUT_DIR, EXPORTER_VERSION, export_all
from capitol.export.snapshots import ExportContext

#: The exporter lives at capitol/export/__main__.py, so the repo root is two
#: directories up. Resolved from the module rather than from the working
#: directory so ``python -m capitol.export`` behaves the same wherever it is
#: invoked from.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m capitol.export",
        description=(
            "Export the Capitol's JSON snapshots. Runs to completion with no credentials and "
            "no network; sources that cannot be read are written as status 'unavailable' with "
            "an explanation, never as an empty or zeroed result."
        ),
    )
    parser.add_argument(
        "--out",
        default=None,
        help=f"output directory (default: <repo>/{DEFAULT_OUT_DIR}, which is gitignored)",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="repository to read (default: the checkout this module lives in)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help=(
            "never contact Supabase even if credentials are configured; the database-fed "
            "snapshots are written as unavailable"
        ),
    )
    parser.add_argument(
        "--recorder-url",
        default=None,
        metavar="URL",
        help=(
            "base URL of the recorder node's own snapshot directory (its Capitol's /data/, "
            "over the tailnet). recorder.json and cornucopia.json are fetched from there and "
            "adopted in place of this machine's view; on any failure the local files stand "
            "and say so. Off by default: without it the exporter contacts no network."
        ),
    )
    return parser


def main(argv: "Optional[Sequence[str]]" = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root = Path(args.repo_root).resolve() if args.repo_root else _REPO_ROOT
    out_dir = Path(args.out).resolve() if args.out else repo_root / DEFAULT_OUT_DIR

    context = ExportContext(repo_root=repo_root, offline=bool(args.offline))
    result = export_all(repo_root, out_dir, context=context, recorder_url=args.recorder_url)

    print(f"capitol export {EXPORTER_VERSION} → {out_dir}")
    print(f"generated_at_utc {result.generated_at_utc}")
    if result.remote_note:
        print(f"  {result.remote_note}")
    for snapshot in result.snapshots:
        print(f"  {snapshot.status:<12} {snapshot.filename}")
        if snapshot.note:
            print(f"               ↳ {snapshot.note}")
    counts = result.status_counts()
    print(
        "  ".join(
            f"{status}={counts.get(status, 0)}" for status in ("live", "empty", "unavailable")
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
