"""Assemble the final paper from static sections + Chronicle output.

The paper has two kinds of content, and this module keeps them structurally
separate:

* **Static methodology sections** (``paper/sections/*.md``) — written from the
  binding documents (RULES.md, SPEC.md, DECISIONS.md) and final at skeleton
  time. They may cite platform measurements (a detection floor, a calibration
  artifact) but never a tribute's performance.
* **Generated results content** — produced at build time by
  :func:`chronicle.generator.generate` from the system of record and spliced
  into the sections at ``<!-- chronicle:<page> -->`` markers. The Chronicle's
  own honesty property (``chronicle/__init__.py``,
  ``tests/chronicle/test_honesty.py``) guarantees no judged tribute can be
  silently dropped; this module adds the paper-level half of the guarantee:

  1. every required Chronicle page must be spliced exactly once — a section
     edit that deletes the kill-list marker fails the build rather than
     shipping a paper with no kill list (RULES §7);
  2. a results-designated section whose *static* source carries a Markdown
     table fails the build — the only tables those sections may contain are
     the generated ones, so a performance number cannot be hand-written into
     them;
  3. an unknown or duplicated marker fails the build. Nothing is skipped
     silently.

The build is pure and deterministic: the same records and trial count produce
byte-identical output. ``n_trials_global`` is always caller-supplied, mirroring
``chronicle.render.render_trial_counter`` — the count belongs to MLflow
(D-039) and this module never computes or guesses it.

The zero-tribute build is a first-class product, not an error state: RULES §7
makes the "everything died" edition a legitimate final paper, and
``tests/paper/test_build.py`` renders it on every run.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from chronicle.frontmatter import build_frontmatter
from chronicle.generator import generate as chronicle_generate
from chronicle.records import ChronicleEntry, build_entries

SECTIONS_DIR = Path(__file__).resolve().parent / "sections"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "rendered"

MARKER_RE = re.compile(r"<!--\s*chronicle:([a-z_]+)\s*-->")

#: Every Chronicle page the paper must contain, each exactly once.
REQUIRED_MARKERS = ("index", "sharpe_comparison", "kill_list", "tribute_pages")

#: Sections whose static source may not contain a Markdown table — their only
#: tables are generated (invariant 2 in the module docstring).
GENERATED_SECTIONS = ("06_kill_list.md", "07_results.md", "10_appendix_tributes.md")

EMPTY_APPENDIX_TEXT = (
    "_No tribute records on the appendix yet — no tribute has been registered "
    "or judged. This absence is generated, not asserted: the appendix is built "
    "from the same records as the kill list, and fills as they do._\n"
)


class BuildError(RuntimeError):
    """A structural violation of the paper's honesty invariants. Fail closed."""


def _strip_frontmatter(text: str) -> str:
    """Remove a leading ``---`` YAML block, if present.

    Section files carry their own Dataview-valid frontmatter for standalone
    reading (CLAUDE.md item on Dataview-valid frontmatter); the assembled
    paper gets exactly one generated block at the top instead.
    """
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", len("---\n") - 1)
    if end == -1:
        return text
    return text[end + len("\n---\n"):].lstrip("\n")


def _demote_headings(text: str, levels: int = 1) -> str:
    """Push every Markdown heading down ``levels`` levels.

    Chronicle pages are standalone documents with their own ``#`` titles;
    embedded under a paper section they become subsections. Fenced code
    blocks are left untouched (Chronicle emits none today; this is a guard,
    not a feature).
    """
    out: List[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("#"):
            line = "#" * levels + line
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def _embed(page_text: str) -> str:
    """Prepare a Chronicle page for splicing: strip frontmatter, demote headings."""
    return _demote_headings(_strip_frontmatter(page_text)).strip("\n") + "\n"


def _tribute_appendix(pages: Dict[str, str]) -> str:
    """Concatenate every per-tribute page, sorted by path (tribute id order).

    Every page ``chronicle.generator.generate`` produced is included — this
    function has no filter, matching the Chronicle's own no-silent-drop rule.
    """
    tribute_paths = sorted(p for p in pages if p.startswith("tributes/"))
    if not tribute_paths:
        return EMPTY_APPENDIX_TEXT
    return "\n\n".join(_embed(pages[p]) for p in tribute_paths)


def load_sections(sections_dir: Path = SECTIONS_DIR) -> "List[Tuple[str, str]]":
    """Read every section file, sorted by filename (the numeric prefix is the order)."""
    files = sorted(sections_dir.glob("*.md"))
    if not files:
        raise BuildError(f"no section files found in {sections_dir}")
    return [(f.name, f.read_text(encoding="utf-8")) for f in files]


def render_paper(
    entries: Sequence[ChronicleEntry],
    n_trials_global: int,
    sections: "Optional[Sequence[Tuple[str, str]]]" = None,
) -> str:
    """Render the complete paper as one Markdown string. Pure; no I/O unless
    ``sections`` is omitted (then they are read from :data:`SECTIONS_DIR`)."""
    if sections is None:
        sections = load_sections()

    pages = chronicle_generate(entries, n_trials_global)
    substitutions: Dict[str, str] = {
        "index": _embed(pages["index.md"]),
        "kill_list": _embed(pages["kill_list.md"]),
        "sharpe_comparison": _embed(pages["sharpe_comparison.md"]),
        "tribute_pages": _tribute_appendix(pages),
    }

    marker_uses: Dict[str, int] = {name: 0 for name in substitutions}
    rendered_sections: List[str] = []
    for name, text in sections:
        if name in GENERATED_SECTIONS:
            for line_no, line in enumerate(text.splitlines(), start=1):
                if line.lstrip().startswith("|"):
                    raise BuildError(
                        f"{name}:{line_no}: hand-written table row in a "
                        "results-designated section — result tables may only "
                        "arrive via Chronicle markers (RULES §7; see paper/build.py)"
                    )

        def _substitute(match: "re.Match[str]") -> str:
            marker = match.group(1)
            if marker not in substitutions:
                raise BuildError(
                    f"{name}: unknown Chronicle marker '{marker}' "
                    f"(valid: {', '.join(sorted(substitutions))})"
                )
            marker_uses[marker] += 1
            return substitutions[marker]

        rendered_sections.append(MARKER_RE.sub(_substitute, _strip_frontmatter(text)).strip("\n"))

    for marker in REQUIRED_MARKERS:
        if marker_uses[marker] != 1:
            raise BuildError(
                f"Chronicle marker '{marker}' used {marker_uses[marker]} times; "
                "the paper must splice it exactly once — a missing marker is a "
                "silently dropped results page, a duplicate is a double-report"
            )

    statuses = [e.tribute.status for e in entries]
    frontmatter = build_frontmatter({
        "type": "trading-games-paper",
        "edition": "zero-tribute skeleton" if not entries else "with-records",
        "n_tributes": len(entries),
        "n_victor": statuses.count("victor"),
        "n_cryo": statuses.count("cryo"),
        "n_graveyard": statuses.count("graveyard"),
        "n_trials_global": n_trials_global,
    })
    return frontmatter + "\n" + "\n\n".join(rendered_sections) + "\n"


def write_paper(
    output_dir: "str | Path",
    entries: Sequence[ChronicleEntry],
    n_trials_global: int,
) -> Path:
    """Render and write ``paper.md`` under ``output_dir``. Returns the path."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "paper.md"
    target.write_text(render_paper(entries, n_trials_global), encoding="utf-8")
    return target


def _cli(argv: "Optional[Sequence[str]]" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m paper.build",
        description="Assemble the final paper (static sections + Chronicle output).",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--empty",
        action="store_true",
        help="render the zero-tribute edition (no database read; the skeleton itself)",
    )
    source.add_argument(
        "--from-supabase",
        action="store_true",
        help="read tributes/verdicts via chronicle.reader (SUPABASE_URL / "
        "SUPABASE_SERVICE_KEY in .env; read-only by construction)",
    )
    parser.add_argument(
        "--n-trials",
        type=int,
        default=None,
        help="the global MLflow trial count (read it with tools/check_mlflow.py or "
        "cornucopia.trials; D-039). Required with --from-supabase — this tool "
        "never guesses N. Defaults to 0 with --empty.",
    )
    parser.add_argument(
        "-o", "--output", default=str(DEFAULT_OUTPUT_DIR),
        help=f"output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    args = parser.parse_args(argv)

    if args.empty:
        entries: Tuple[ChronicleEntry, ...] = ()
        n_trials = args.n_trials if args.n_trials is not None else 0
    else:
        if args.n_trials is None:
            parser.error(
                "--n-trials is required with --from-supabase: the trial counter "
                "belongs to MLflow (D-039) and the paper must quote it, not guess it."
            )
        from chronicle.reader import ChronicleReader, build_client  # lazy heavy dep

        reader = ChronicleReader(build_client())
        entries = build_entries(reader.tributes(), reader.verdicts())
        n_trials = args.n_trials

    target = write_paper(args.output, entries, n_trials)
    print(f"wrote {target} — {len(entries)} tribute(s), N={n_trials}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
