#!/usr/bin/env python3
"""CLI: print the family-wise counterfactual (D-133/C20) for one sweep.

``gamemaker.family_wise`` is not wired into the funnel's dossier/report yet
(see the PR body / ``docs/decisions-inbox/w11.md`` D-186 for why — the report
text is assembled in ``funnel/runner.py`` and ``prosecutor/dossier.py``,
neither of which this track's charter permits touching). Until that hook
lands, this is how a reader gets the report: point it at a pickled
``gamemaker.gauntlet.SweepOutput`` and it prints the same block the funnel
hook will eventually file.

There is no existing on-disk format for a bare ``SweepOutput`` elsewhere in
this repo (``funnel.sweeps`` builds one in memory from a live sweep run and
hands it straight to the gauntlet; nothing persists it standalone), so this
tool reads a pickle — the ordinary way to round-trip a plain dataclass of
numpy arrays in Python — rather than inventing a bespoke serialization format
that nothing else in the codebase would consume in return.

Usage:
    python tools/family_wise_report.py path/to/sweep_output.pkl
    python tools/family_wise_report.py path/to/sweep_output.pkl --json out.json

Exit code 0 on a printed report (including an honest "not available"), 1 if
the input cannot be read as a ``SweepOutput`` at all.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gamemaker.family_wise import family_wise_report, render  # noqa: E402
from gamemaker.gauntlet import SweepOutput  # noqa: E402


def _load_sweep(path: Path) -> SweepOutput:
    with path.open("rb") as fh:
        obj = pickle.load(fh)  # noqa: S301 - operator-supplied local file, not a network input
    if not isinstance(obj, SweepOutput):
        raise TypeError(
            f"{path} unpickled a {type(obj).__name__}, not a "
            "gamemaker.gauntlet.SweepOutput"
        )
    return obj


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweep_pickle", type=Path, help="pickled gamemaker.gauntlet.SweepOutput")
    parser.add_argument("--block-size", type=int, default=None)
    parser.add_argument("--n-bootstrap", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--json", type=Path, default=None, help="also write the result as JSON")
    args = parser.parse_args(argv)

    try:
        sweep = _load_sweep(args.sweep_pickle)
    except (OSError, pickle.PickleError, TypeError) as exc:
        print(f"could not read {args.sweep_pickle} as a SweepOutput: {exc}", file=sys.stderr)
        return 1

    result = family_wise_report(
        sweep,
        block_size=args.block_size,
        n_bootstrap=args.n_bootstrap,
        seed=args.seed,
    )
    print(render(result))

    if args.json is not None:
        args.json.write_text(json.dumps(result.__dict__, indent=2, default=str), encoding="utf-8")
        print(f"\nwrote {args.json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
