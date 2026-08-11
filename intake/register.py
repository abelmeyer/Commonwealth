"""``python -m intake.register <manifest>`` — the registration ceremony.

The one command that turns a written manifest into a registered tribute. It
exists as its own entry point, rather than as a line in a runbook, because of
what it does: registration **crystallizes the tribute's holdout dates at that
instant** (RULES §1, D-120) and is the act that makes a trial spendable. Both
are irreversible, so the moment deserves a command that says what it is about
to do, does exactly that, and reports precisely what changed.

Deliberately NOT included: any flag that would let a caller choose the
registration timestamp. The boundary is a function of when the tribute
actually entered, and a `--registered-at` flag would be a knob for choosing
one's own holdout — the exact move RULES §1 forbids. (Tests pin an injected
instant through the library API, which is a different thing from a CLI flag an
operator could reach for at 5am.)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

from holdout import MANIFEST_KEY, HoldoutBoundary
from intake.config import CredentialsNotConfigured
from intake.errors import IntakeRejected
from intake.manifest import load_and_validate
from intake.registrar import build_client, register_manifest


def _describe_boundary(snapshot: "dict[str, Any]") -> str:
    boundary = HoldoutBoundary.from_snapshot(snapshot)
    lines = [
        f"  district          : {boundary.district}",
        f"  registered at     : {boundary.registered_at}",
    ]
    if boundary.forward_boundary is not None:
        lines.append(
            f"  forward holdout   : everything recorded after {boundary.forward_boundary}"
        )
    for start, end in boundary.locked_intervals:
        lines.append(f"  locked window     : {start} .. {end}")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m intake.register",
        description=(
            "Register a tribute manifest to the system of record and crystallize "
            "its locked-holdout dates (RULES §1). Irreversible."
        ),
    )
    parser.add_argument("manifest", type=Path, help="path to the SPEC §7 manifest")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "validate the manifest and show what registration WOULD crystallize, "
            "without writing anything anywhere"
        ),
    )
    args = parser.parse_args(argv)

    try:
        validated = load_and_validate(args.manifest)
    except IntakeRejected as exc:
        print(f"REJECTED at intake — nothing was registered.\n{exc}", file=sys.stderr)
        return 2

    already = validated.frontmatter.get(MANIFEST_KEY)
    print(f"tribute      : {validated.tribute_id}")
    print(f"manifest     : {validated.manifest_path}")
    print(f"district     : {validated.frontmatter.get('district')}")
    print(f"status       : {validated.frontmatter.get('status')}")
    if already:
        # Not an error: re-registration is idempotent on id and deliberately
        # recomputes the boundary. But the operator should see that a previous
        # boundary exists and is about to be REPLACED, because if this tribute
        # was already registered and judged, moving its boundary is a
        # methodological event, not a routine re-run.
        print("\n⚠️  this manifest already carries a crystallized holdout snapshot:")
        print(_describe_boundary(already))
        print("   registering again REPLACES it with a boundary at the new instant.")

    if args.dry_run:
        print("\nDRY RUN — nothing written. Registration would:")
        print("  * write the tribute row to the system of record (upsert on id)")
        print("  * crystallize the holdout boundary at the moment of the real run")
        print("  * write that snapshot back into the manifest file")
        return 0

    try:
        client = build_client()
    except CredentialsNotConfigured as exc:
        print(
            f"NOT REGISTERED — {exc}\n"
            "Nothing was written. Set the credentials in .env (never committed) and re-run.",
            file=sys.stderr,
        )
        return 3

    row = register_manifest(args.manifest, client)
    snapshot = (row.get("frontmatter") or {}).get(MANIFEST_KEY)

    print("\nREGISTERED.")
    if snapshot:
        print("Holdout crystallized (RULES §1) — this is now permanent for this tribute:")
        print(_describe_boundary(snapshot))
        print(
            "\nThe manifest file gained a holdout_snapshot block. COMMIT IT: the "
            "git-tracked manifest carrying its own holdout dates is what makes the "
            "pre-registration checkable by an outside reader."
        )
    else:  # pragma: no cover - only reachable if the registrar contract changed
        print(
            "WARNING: no holdout snapshot came back on the row. That should be "
            "impossible; do not run the gauntlet until it is understood.",
            file=sys.stderr,
        )
        return 4
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
