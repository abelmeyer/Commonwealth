"""``python -m funnel.run <tribute-id-or-manifest>`` — run the gauntlet.

The entry point ``docs/first-trial-runbook.md`` step 5 promises. It resolves a
tribute to its manifest, builds the real dependencies (:mod:`funnel.assembly`),
and walks :class:`funnel.runner.TributeFunnel` through SPEC §8 on real
recorded data.

What this command will not do, in the order the refusals arrive
---------------------------------------------------------------
* **Run a manifest that fails the SPEC §7 linter.** No mechanism, no entry —
  and no tribute record either, because it never entered.
* **Run a tribute nobody bound to an implementation.** :mod:`funnel.bindings`
  names the strategy and the pre-registered parameter point; without one there
  is no honest sweep to run.
* **Read a tribute whose holdout was never crystallized.** Registration
  computes the boundary; a manifest without it is refused with the command
  that fixes it. RULES §1.
* **Run while MLflow is unreachable.** The counter is read before any data is
  loaded. CLAUDE.md: if MLflow is down, fix MLflow first.
* **Invent a model for the SPEC §8 step-1 audit.** ``llmclients.build_client``
  refuses unless the operator has turned live calls on, and this command
  passes that refusal straight through. It does not substitute a fake, does
  not skip the stage, and does not pick a default model. A gauntlet that
  silently skipped its own first gate would be worse than no gauntlet.
* **Graduate anything.** ``judged`` is the ceiling; the locked holdout is
  always on the graduation-blocker list. SPEC §8 step 8 happens once, later,
  deliberately, and not from here.

``--dry-run`` does every resolution above, reports exactly what would run and
over what window, and stops before a single trial is registered.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Sequence

from tools import lint_manifests as linter

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIBUTES_ROOT = REPO_ROOT / "tributes"

#: Exit codes. Distinct per refusal so a runbook (or a wrapper script) can tell
#: "you have not registered this tribute" from "MLflow is down" without parsing
#: prose.
EXIT_OK = 0
EXIT_INTAKE_REJECTED = 2
EXIT_NOT_READY = 3
EXIT_HOLDOUT = 4
EXIT_COUNTER = 5
EXIT_NO_BINDING = 6
EXIT_NO_DATA = 7
EXIT_MANIFEST_NOT_FOUND = 8
EXIT_FAILED = 9

GLOSSARY = """
WHAT THE GATES ASK, IN PLAIN LANGUAGE
  purged CV   does it still work on stretches of data the fitting never saw,
              with a gap around each test stretch so information cannot leak
              across the seam?
  DSR         "deflated Sharpe ratio" — after accounting for how many
              strategies we have EVER tried in this family and district, is
              this result still better than luck? The trial counter is the
              denominator, which is why every sweep cell costs something.
  PBO         "probability of backtest overfitting" — if we had picked the
              best variant on one half of history, how often would it have
              been below average on the other half?
  plateau     is the result a broad hill (robust) or one lucky spike? Real
              edges survive a parameter being 10% wrong.
  regimes     did it fail catastrophically in any single market regime?
  prosecutor  an adversarial written case that the result is an artifact,
              which the author must answer.
  holdout     the one locked test, run ONCE, at graduation only. Not here,
              not ever from this command (RULES §1).
""".strip()


# ---------------------------------------------------------------------------
# Resolving what the operator typed
# ---------------------------------------------------------------------------


def resolve_manifest(target: str, root: Optional[Path] = None) -> Path:
    """A manifest path, or the tribute id of a manifest under ``tributes/``.

    Ids are matched against the parsed frontmatter rather than the filename:
    the filename is a convenience for humans and the ``id:`` field is the
    identity everything else in the project keys on.
    """
    candidate = Path(target)
    if candidate.suffix and candidate.exists():
        return candidate

    root = Path(root) if root is not None else TRIBUTES_ROOT
    matches: List[Path] = []
    for path in sorted(root.rglob("*.md")):
        try:
            data = linter.parse_frontmatter(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a file with no frontmatter is not a manifest
            continue
        if str(data.get("id", "")) == target:
            matches.append(path)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(
            f"no manifest with id {target!r} under {root} (and it is not a path that "
            "exists). Pass the manifest path directly, or check the id."
        )
    raise FileNotFoundError(
        f"{len(matches)} manifests claim id {target!r}: {[str(m) for m in matches]}. "
        "Two tributes with one id would share a DSR scope and a system-of-record row; "
        "fix that before running anything."
    )


# ---------------------------------------------------------------------------
# Filing what the run produced
# ---------------------------------------------------------------------------


def write_artifacts(record: Any, out_dir: Path) -> List[Path]:
    """Write the record and every artifact under ``out_dir``.

    The layout mirrors ``funnel.record.Artifact.ref`` exactly
    (``artifacts/<tribute>/<key>.<ext>``), so a ``death.prosecutor_memo`` link
    on the record resolves to a real file relative to this directory.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = [out_dir / "record.json"]
    written[0].write_text(record.to_json(), encoding="utf-8")
    (out_dir / "record.txt").write_text(record.render() + "\n", encoding="utf-8")
    written.append(out_dir / "record.txt")

    for artifact in record.artifacts:
        target = out_dir / artifact.ref
        target.parent.mkdir(parents=True, exist_ok=True)
        if artifact.kind == "markdown":
            target.write_text(str(artifact.payload), encoding="utf-8")
        else:
            target.write_text(
                json.dumps(artifact.payload, indent=2, default=str), encoding="utf-8"
            )
        written.append(target)
    return written


def summarize(record: Any) -> str:
    """The operator's read of a finished run, with the terms glossed."""
    lines = [record.render(), ""]
    disposition = record.disposition
    if disposition.destination.value == "graveyard":
        lines.append(
            "PLAIN LANGUAGE: this tribute is DEAD. A death is a result — RULES §7 "
            "commits us to publishing the kill list, and a documented cause is a "
            "genuine finding, not a wasted run."
        )
    elif disposition.destination.value == "cryo":
        lines.append(
            "PLAIN LANGUAGE: this tribute is FROZEN, not buried — it failed a "
            "condition that could change (more data, a different regime). The "
            "revival predicates on the record are what would thaw it."
        )
    elif disposition.destination.value == "judged":
        lines.append(
            "PLAIN LANGUAGE: this tribute survived every gate this run can apply. "
            "That is NOT a graduation: SPEC §8 stops at step 7, and the locked "
            "holdout — the one test that has never been run — is still on the "
            "blocker list above. Graduation is a separate, later, deliberate act."
        )
    else:
        lines.append(
            "PLAIN LANGUAGE: this tribute is BLOCKED — it is neither dead nor judged. "
            "Something fixable stands in the way and its status is unchanged."
        )
    lines.append("")
    lines.append(
        f"The trial counter moved {record.trial_count_before} -> "
        f"{record.trial_count_after}. That is permanent."
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m funnel.run",
        description=(
            "Run one registered tribute through the SPEC §8 gauntlet on recorded "
            "data. Every sweep cell spends a trial, permanently (RULES §2)."
        ),
    )
    parser.add_argument("tribute", help="tribute id (e.g. T-0002) or a manifest path")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "resolve everything, report exactly what would run and over what data "
            "window, and stop before any trial is registered"
        ),
    )
    parser.add_argument(
        "--arctic-uri",
        default=None,
        help="recorded-data store URI (default: the recorder's configured store)",
    )
    parser.add_argument(
        "--data-start",
        default=None,
        help="UTC start of the read window (default: the beginning of the tape)",
    )
    parser.add_argument(
        "--data-end",
        default=None,
        help=(
            "UTC end of the read window (default: the tribute's holdout boundary — "
            "an explicit value past it is REFUSED, never clamped)"
        ),
    )
    parser.add_argument("--venue", default=None, help="restrict to one venue")
    parser.add_argument(
        "--with-book",
        action="store_true",
        help=(
            "also replay the L2 book, so positions mark at a mid instead of the last "
            "trade. Off by default: full-depth book rows outnumber trade prints by "
            "~100x, which changes what a per-period return means"
        ),
    )
    parser.add_argument(
        "--out",
        default=None,
        help=(
            "directory for the record and artifacts "
            "(default: data/funnel/<id>/<utc-timestamp>/ — one per run, so a second "
            "run never overwrites the first one's record)"
        ),
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="skip the interactive confirmation before spending trials",
    )
    return parser


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    store: Any = None,
    registry: Any = None,
) -> int:
    """``store`` and ``registry`` are injectable so tests never need a real
    ArcticDB or a live MLflow server. Production passes neither and gets the
    configured ones."""
    args = build_parser().parse_args(argv)

    # Imported here, not at module import, so ``--help`` works on a machine
    # with none of the heavy dependencies installed.
    from holdout import HoldoutReachError
    from llmclients.errors import LlmClientError

    from funnel.assembly import build_audit_client, plan
    from funnel.bindings import NoBindingError
    from funnel.data import DataUnavailable
    from funnel.errors import TrialCounterUnavailable, UncountedTrialsError
    from intake.errors import IntakeRejected

    try:
        manifest_path = resolve_manifest(args.tribute)
    except FileNotFoundError as exc:
        print(f"NOT FOUND — {exc}", file=sys.stderr)
        return EXIT_MANIFEST_NOT_FOUND

    print("=" * 72)
    print("THE GAUNTLET — SPEC §8, steps 1 through 7, on recorded data")
    print("=" * 72)

    try:
        # The store is chosen inside plan(), after the binding is resolved: a
        # District 2 tribute reads a file-backed panel its binding names, not
        # the recorder's ArcticDB store, and only the binding knows which.
        run_plan = plan(
            manifest_path,
            store=store,
            arctic_uri=args.arctic_uri,
            registry=registry,
            data_start=args.data_start,
            data_end=args.data_end,
            venue=args.venue,
            with_book=args.with_book,
        )
    except IntakeRejected as exc:
        print(
            f"REJECTED AT INTAKE — nothing ran, no trial spent.\n{exc}", file=sys.stderr
        )
        return EXIT_INTAKE_REJECTED
    except NoBindingError as exc:
        print(f"NO BINDING — nothing ran, no trial spent.\n{exc}", file=sys.stderr)
        return EXIT_NO_BINDING
    except HoldoutReachError as exc:
        print(
            "REFUSED AT THE HOLDOUT BOUNDARY — nothing ran, no trial spent.\n"
            f"{exc}\n\n"
            "If this tribute has never been registered, that is the fix, and it is a "
            "deliberate act:\n"
            f"    python -m intake.register {manifest_path} --dry-run\n"
            f"    python -m intake.register {manifest_path}\n"
            "Registration crystallizes the holdout dates at that instant (RULES §1); "
            "no reader can enforce a boundary that was never computed.",
            file=sys.stderr,
        )
        return EXIT_HOLDOUT
    except TrialCounterUnavailable as exc:
        print(f"MLFLOW UNREACHABLE — nothing ran, no trial spent.\n{exc}", file=sys.stderr)
        return EXIT_COUNTER
    except DataUnavailable as exc:
        print(f"NO DATA — nothing ran, no trial spent.\n{exc}", file=sys.stderr)
        return EXIT_NO_DATA

    print(run_plan.describe())
    print()

    if args.dry_run:
        print("-" * 72)
        print("DRY RUN — nothing was registered, no trial was spent, nothing written.")
        blockers = run_plan.blockers()
        if blockers:
            print("\nNOT READY. Before the real run:")
            for item in blockers:
                print(f"  * {item}")
        else:
            print(
                "\nREADY. The real run would register "
                f"{run_plan.planned_cells} trial(s) and then execute them."
            )
        print()
        print(GLOSSARY)
        return EXIT_OK if not blockers else EXIT_NOT_READY

    # ---- from here on, the run is irreversible ---------------------------
    try:
        audit_client = build_audit_client()
    except LlmClientError as exc:
        # Narrow on purpose: this handler is for "you have not configured a
        # model" (the flag is off, the key is missing), which is a decision for
        # the operator. Anything else that goes wrong building a client is a
        # bug and should surface as a traceback, not as friendly advice.
        print(
            "REFUSED — the SPEC §8 step-1 audit has no model, and this command will "
            "not run a gauntlet without its first gate.\n"
            f"  {type(exc).__name__}: {exc}\n\n"
            "This is a decision for you, not for the code: which model audits a "
            "tribute, and on whose credentials, is not something a program should "
            "choose. Set both in .env (never committed) and re-run:\n"
            "    ANTHROPIC_API_KEY=...\n"
            "    LLMCLIENTS_LIVE_ENABLED=true\n"
            f"The audit is one completion on the {run_plan.audit.tier} tier "
            f"({run_plan.audit.model}); the spend lands in ledger/.\n"
            "NO TRIAL WAS SPENT.",
            file=sys.stderr,
        )
        return EXIT_NOT_READY

    if not args.yes and sys.stdin.isatty():
        print(
            f"About to spend {run_plan.planned_cells} trial(s) on "
            f"{run_plan.family}/{run_plan.district}. This cannot be undone."
        )
        if input("Type the tribute id to continue: ").strip() != run_plan.tribute_id:
            print("Aborted. No trial was spent.")
            return EXIT_NOT_READY

    # One directory per run, never one per tribute: RULES §7 forbids deleting
    # or quietly replacing a result, and a fixed path would let the second run
    # of a tribute overwrite the first one's record.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = (
        Path(args.out)
        if args.out
        else REPO_ROOT / "data" / "funnel" / run_plan.tribute_id / stamp
    )

    print("-" * 72)
    print(f"RUNNING. {run_plan.planned_cells} cell(s); every one is registered as a")
    print("trial BEFORE the first one executes (sweep.SweepHarness), so an")
    print("interrupted run leaves its trials counted rather than its results uncounted.")
    print()

    try:
        record = run_plan.build_funnel(audit_client).run()
    except IntakeRejected as exc:  # pragma: no cover - plan() already validated
        print(f"REJECTED AT INTAKE — {exc}", file=sys.stderr)
        return EXIT_INTAKE_REJECTED
    except (TrialCounterUnavailable, UncountedTrialsError) as exc:
        print(
            "THE TRIAL COUNTER DOES NOT ADD UP — the run stopped rather than report a "
            f"result N did not see.\n{exc}",
            file=sys.stderr,
        )
        return EXIT_COUNTER
    except HoldoutReachError as exc:  # pragma: no cover - the loader refuses earlier
        print(f"REFUSED AT THE HOLDOUT BOUNDARY — {exc}", file=sys.stderr)
        return EXIT_HOLDOUT

    written = write_artifacts(record, out_dir)
    print(summarize(record))
    print()
    print(f"Filed {len(written)} file(s) under {out_dir}")
    print(f"  record        : {out_dir / 'record.json'}")
    memo = record.artifact_ref("prosecution.memo") or record.artifact_ref("kill.memo")
    if memo:
        print(f"  memo          : {out_dir / memo}")
    print()
    print(GLOSSARY)
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
