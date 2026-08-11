"""Read-only adapters onto the sources that keep no Supabase table.

Copied and extended from ``mission_control/local_sources.py`` (that package is
deleted the moment this track merges, D-119, so ``capitol`` imports nothing
from it). Everything here reads a committed file, a gitignored report
directory, or a pure producing function; nothing writes, and every heavy or
optional dependency is imported lazily inside the function that needs it so
this module — and the exporter that imports it — keeps loading on a machine
with only ``requirements-core`` installed.

Two conventions carried over from the original, both load-bearing:

* **A missing file is a *state*, not a crash.** Each reader raises
  :class:`SourceUnavailable` with a sentence a non-expert can act on; the
  caller turns that into ``status: "unavailable"`` plus that sentence as the
  ``note``. It never turns into an empty list.
* **Nothing is dropped for being malformed.** An unparseable QC report is its
  own alarm state, and a manifest that fails the linter is exported *with its
  lint errors*, because a dashboard that silently omits the broken record is
  how a broken record stays broken.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional


class SourceUnavailable(Exception):
    """A source could not be read at all — distinct from "read, and empty"."""


# --------------------------------------------------------------------------
# Markdown frontmatter (shared by the fill-sim and red-team reports)
# --------------------------------------------------------------------------


def parse_frontmatter(text: str) -> "dict[str, Any]":
    """Parse a leading ``---`` YAML block, or return ``{}`` if there is none.

    Deliberately more forgiving than ``tools.lint_manifests.parse_frontmatter``
    (which this module uses unchanged for tribute manifests, so intake and the
    Capitol can never disagree about what a manifest says). These two docs are
    prose reports, not machine contracts: their frontmatter is a convenience,
    and a missing block must not blank a whole evidence view.
    """
    import yaml  # lazy: pyyaml is core, but keep the import local like the rest

    stripped = text.lstrip("﻿")
    if not stripped.startswith("---"):
        return {}
    rest = stripped[3:]
    end = rest.find("\n---")
    if end == -1:
        return {}
    try:
        data = yaml.safe_load(rest[:end])
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_text(path: "Path", what: str) -> str:
    if not path.is_file():
        raise SourceUnavailable(f"{what} not found at {path.name}")
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:  # unreadable file, wrong permissions, truncated mount
        raise SourceUnavailable(f"{what} at {path.name} could not be read ({type(exc).__name__})")


# --------------------------------------------------------------------------
# Tribute manifests (committed markdown — live today)
# --------------------------------------------------------------------------

#: Manifests are named ``T-0001-*.md``; ``__init__.py`` and family README-style
#: notes share the directory, so the id prefix is the discriminator rather than
#: "every .md under tributes/".
_MANIFEST_NAME = re.compile(r"^T-\d+.*\.md$")


def read_tribute_manifests(repo_root: "Path") -> "list[dict]":
    """Every committed tribute manifest, parsed and linted, sorted by id.

    Returns one dict per manifest with ``frontmatter`` (verbatim, including the
    mechanism paragraph the Tribute Cards must reproduce word for word) and
    ``lint_errors``. A manifest that fails ``tools.lint_manifests`` is still
    returned — with its errors — because the Capitol's job is to show the state
    of the repo, not a flattering subset of it.

    Raises :class:`SourceUnavailable` when ``tributes/`` does not exist at all:
    "there is no tribute directory" and "the tribute directory is empty" are
    different facts and only the second one is a season that has not started.
    """
    from tools import lint_manifests as linter  # lazy: pulls pyyaml

    root = repo_root / "tributes"
    if not root.is_dir():
        raise SourceUnavailable("no tributes/ directory in this checkout")

    records: "list[dict]" = []
    for path in sorted(root.rglob("*.md")):
        if not _MANIFEST_NAME.match(path.name):
            continue
        rel = path.relative_to(repo_root).as_posix()
        text = path.read_text(encoding="utf-8")
        try:
            frontmatter = linter.parse_frontmatter(text)
        except linter.ManifestError as exc:
            records.append(
                {"manifest_path": rel, "frontmatter": {}, "lint_errors": list(exc.errors)}
            )
            continue
        records.append(
            {
                "manifest_path": rel,
                "frontmatter": frontmatter,
                "lint_errors": list(linter.validate_manifest(frontmatter)),
            }
        )
    return sorted(records, key=lambda r: (str(r["frontmatter"].get("id") or ""), r["manifest_path"]))


# --------------------------------------------------------------------------
# Nightly QC reports (gitignored data/qc/*.md — the Cornucopia's pulse)
# --------------------------------------------------------------------------

_QC_DATE_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_QC_RESULT = re.compile(r"^Result:\s*\*\*(\w+)\*\*", re.MULTILINE)
_QC_WINDOW = re.compile(r"^Window:\s*(.+?)\s*(?:→|->)\s*(.+?)\s*$", re.MULTILINE)
_QC_FEED_ROW = re.compile(
    r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*$",
    re.MULTILINE,
)
_QC_MISSING_BLOCK = re.compile(r"^## MISSING expected feeds.*?$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
_QC_EDGE_BLOCK = re.compile(r"^## Edge notes.*?$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


def parse_qc_report(path: "Path", rel_path: str) -> "dict":
    """Parse one ``cornucopia.qc.QCReport.to_markdown()`` file, defensively.

    Never raises. A report this parser cannot understand comes back with
    ``parse_ok: false`` and the reason — per the Track CA charter, "an
    unparseable report is its own alarm state, never silence". A dashboard that
    renders nothing for a corrupt QC report is indistinguishable from one
    rendering a healthy machine, which is the failure mode that matters.
    """
    record: "dict" = {
        "path": rel_path,
        "date": None,
        "parse_ok": False,
        "parse_error": None,
        "result": None,
        "window_start": None,
        "window_end": None,
        "feeds": [],
        "missing": [],
        "edge_notes": [],
    }
    name_match = _QC_DATE_FILE.match(path.name)
    if name_match:
        record["date"] = name_match.group(1)

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        record["parse_error"] = f"unreadable ({type(exc).__name__})"
        return record

    heading = re.search(r"^#\s*QC report\s*(?:—|--|-)\s*(\d{4}-\d{2}-\d{2})", text, re.MULTILINE)
    if heading and not record["date"]:
        record["date"] = heading.group(1)

    result = _QC_RESULT.search(text)
    if result is None:
        record["parse_error"] = "no 'Result: **OK|FAIL**' line — not a QC report, or truncated"
        return record
    record["result"] = result.group(1).upper()

    window = _QC_WINDOW.search(text)
    if window is not None:
        record["window_start"] = window.group(1)
        record["window_end"] = window.group(2)

    feeds = []
    for venue, channel, symbol, rows, gaps, schema in _QC_FEED_ROW.findall(text):
        if venue.strip("- ") == "" or venue.strip() == "venue":
            continue
        feeds.append(
            {
                "venue": venue,
                "channel": channel,
                "symbol": symbol,
                "rows": int(rows),
                "findings": int(gaps),
                "schema": schema,
            }
        )
    record["feeds"] = feeds

    record["missing"] = _bullets(_QC_MISSING_BLOCK, text)
    # D-103: edge gaps the audit itself classified as informational. Carried
    # separately from findings so the site can show them without inflating the
    # gap count — and shown at all, because "we saw this and decided it was
    # fine" is a different claim from "we saw nothing".
    record["edge_notes"] = _bullets(_QC_EDGE_BLOCK, text)

    if record["date"] is None:
        record["parse_error"] = "no report date in the filename or the heading"
        return record

    record["parse_ok"] = True
    return record


def read_qc_reports(repo_root: "Path", qc_dir: str = "data/qc") -> "list[dict]":
    """Every nightly QC report on this machine, oldest first.

    Raises :class:`SourceUnavailable` when the directory does not exist —
    which is the state on any machine that is not the recorder node, and is
    emphatically not "the feeds are clean".
    """
    root = repo_root / qc_dir
    if not root.is_dir():
        raise SourceUnavailable(
            f"no {qc_dir}/ directory on this machine — nightly QC reports are written by the "
            "recorder node (run_qc.py) and are not committed to git"
        )
    reports = [
        parse_qc_report(path, path.relative_to(repo_root).as_posix())
        for path in sorted(root.glob("*.md"))
    ]
    return sorted(reports, key=lambda r: (r["date"] or "", r["path"]))


# --------------------------------------------------------------------------
# The fill-sim honesty study (committed report — live today)
# --------------------------------------------------------------------------

FILLSIM_REPORT_PATH = "tests/fillsim_validation/REPORT.md"


_FILLSIM_RESULTS = re.compile(r"^## Results\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)

#: CONTRACT's ``fillsim.json`` field names mapped to the report's own column
#: headers. Matched by header TEXT, not by position: the study's table has
#: twelve columns and a reordering would otherwise silently swap "mean" for
#: "% optimistic" while every test still passed.
_FILLSIM_COLUMNS = {
    "verdict": "verdict",
    "sweeps": "sweeps",
    "clean": "clean",
    "clean_pct": "clean %",
    "median_optimism_bps": "as-shipped median optimism (bps)",
    "mean_optimism_bps": "mean",
    "pct_optimistic": "% optimistic",
}


def read_fillsim_report(repo_root: "Path") -> "dict":
    """The Track AY study, parsed from its committed report (never re-run).

    The report is the record: its verdicts (``NOT VALIDATABLE`` / ``VALIDATED``)
    and its measured optimism are what the repo settled, and re-running the
    harness here would create a second source of truth for a claim already
    made — and would need ``pyarrow`` besides.

    Numbers come out of the report's own Results table. A cell this cannot
    parse is omitted, never defaulted: a missing ``median_optimism_bps`` renders
    as an em dash, whereas ``0.0`` would read as "the simulator is unbiased",
    which is the opposite of the study's finding.
    """
    path = repo_root / FILLSIM_REPORT_PATH
    text = _read_text(path, "the fill-sim validation report")
    frontmatter = parse_frontmatter(text)

    symbols: "list[dict]" = []
    results = _FILLSIM_RESULTS.search(text)
    if results is not None:
        rows = _markdown_rows(results.group(1))
        header = [cell.strip("* ").lower() for cell in rows[0]] if rows else []
        for row in rows[1:]:
            if len(row) != len(header) or set(row[0]) <= set("-: "):
                continue
            record = {"symbol": _clean_cell(row[0])}
            for field, column in _FILLSIM_COLUMNS.items():
                if column not in header:
                    continue
                cell = row[header.index(column)]
                value = _clean_cell(cell) if field == "verdict" else _number(cell)
                if value is not None and value != "":
                    record[field] = value
            symbols.append(record)

    return {
        "symbols": symbols,
        "root_cause": _section_body(text, "Root cause"),
        "headline": plain_value(frontmatter.get("headline")),
        "finding": _section_body(text, "The finding, first"),
        "report_path": FILLSIM_REPORT_PATH,
    }


def _clean_cell(cell: str) -> str:
    return cell.replace("**", "").strip()


def _number(cell: str) -> Any:
    """A markdown cell as a number, or ``None`` when it is not one.

    Strips the report's emphasis, percent signs and explicit ``+`` so
    ``**+4.708**`` and ``11.8%`` both read; anything left that is not a number
    yields ``None`` and the caller omits the key. Whole numbers come back as
    ``int`` because CONTRACT types ``sweeps`` and ``clean`` as counts, and
    ``677.0`` orders would read as a measurement with a spurious precision.
    """
    text = _clean_cell(cell).replace("%", "").replace("+", "").replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None
    return int(value) if "." not in text and "e" not in text.lower() else value


# --------------------------------------------------------------------------
# The red-team findings register (committed report — live today)
# --------------------------------------------------------------------------

REDTEAM_REPORT_PATH = "docs/redteam-report.md"

_FINDINGS_TABLE = re.compile(
    r"^## Findings to act on.*?$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL
)


def read_redteam_report(repo_root: "Path") -> "dict":
    """The red-team findings register, parsed from its priority table.

    ``state`` is derived only from the report's own severity cell saying
    "closed" — the exporter never decides that a finding is closed, it reports
    that the register says so. H2 stays open until the register itself changes,
    which is the only thing that can flip its row green on the safeguard board.
    """
    path = repo_root / REDTEAM_REPORT_PATH
    text = _read_text(path, "the red-team audit report")
    frontmatter = parse_frontmatter(text)

    findings: "list[dict]" = []
    table = _FINDINGS_TABLE.search(text)
    if table is not None:
        for row in _markdown_rows(table.group(1)):
            if len(row) < 4:
                continue
            ident, description, severity, fix = row[0], row[1], row[2], row[3]
            if ident.lower() == "#" or set(ident) <= set("-: "):
                continue
            findings.append(
                {
                    "id": None if ident in ("—", "-", "") else ident,
                    "finding": description,
                    "severity": severity,
                    "fix": fix,
                    "state": "closed" if "closed" in severity.lower() else "open",
                }
            )
    return {
        "report_path": REDTEAM_REPORT_PATH,
        "frontmatter": {k: plain_value(v) for k, v in frontmatter.items()},
        "findings": findings,
        "sections": _section_titles(text),
    }


def read_lookahead_suite(repo_root: "Path") -> "list[str]":
    """The lookahead audit suite's test files, repo-relative and sorted.

    The exporter counts files; it does NOT claim they pass. Whether the suite
    is green is CI's answer, not a snapshot's, and a JSON file asserting
    "lookahead: PASS" would be a stale green — the exact failure
    ``docs/visual-layer.md`` calls worse than no green at all.
    """
    root = repo_root / "tests" / "lookahead"
    if not root.is_dir():
        raise SourceUnavailable("no tests/lookahead/ directory in this checkout")
    return sorted(
        p.relative_to(repo_root).as_posix() for p in root.glob("test_*.py")
    )


# --------------------------------------------------------------------------
# Spend (bursar over ledger/*.md — live today)
# --------------------------------------------------------------------------


def read_spend_summary(repo_root: "Path", ledger_dir: str = "ledger") -> "dict":
    """The D-012 Ledger summary (``bursar.report.mission_control_summary``).

    Adds no fields of its own — it supplies the path and passes the shape
    through, exactly as the deleted Mission Control adapter did, so the gate
    arithmetic has one implementation.
    """
    root = repo_root / ledger_dir
    if not root.is_dir():
        raise SourceUnavailable(f"no {ledger_dir}/ directory in this checkout")
    from bursar.report import mission_control_summary  # lazy: see module docstring

    try:
        return mission_control_summary(root)
    except Exception as exc:  # a malformed ledger must not take the whole export down
        raise SourceUnavailable(f"the Ledger could not be summarised ({type(exc).__name__})")


# --------------------------------------------------------------------------
# Cost calibration (costs.calibration_report — live where pyarrow is present)
# --------------------------------------------------------------------------


def read_calibration_report(repo_root: "Path") -> "dict":
    """``costs.calibration_report.build_calibration_report()``, measured live.

    Needs ``pyarrow`` (the fixtures are parquet) and the committed
    ``fixtures/real/`` frames. CI installs neither parquet reader nor the
    optional stack, so this legitimately comes back unavailable there — which
    is why the caller must render it as unavailable rather than as an empty
    calibration trail. The measurement takes ~20 s; it runs once per export.
    """
    if not (repo_root / "fixtures" / "real").is_dir():
        raise SourceUnavailable("no fixtures/real/ frames in this checkout to calibrate against")
    try:
        from costs.calibration_report import build_calibration_report
    except ImportError as exc:
        raise SourceUnavailable(f"costs.calibration_report is not importable here ({exc})")
    try:
        return build_calibration_report()
    except ImportError:
        raise SourceUnavailable(
            "reading the committed parquet fixtures needs pyarrow, which is not installed "
            "here (it is not in requirements-core; see docs/runbook.md)"
        )
    except Exception as exc:
        raise SourceUnavailable(f"the calibration measurement failed ({type(exc).__name__})")


# --------------------------------------------------------------------------
# Small shared helpers
# --------------------------------------------------------------------------


def plain_value(value: Any) -> Any:
    """Coerce a YAML/dataclass scalar to something JSON-serializable without inventing.

    ``None`` stays ``None`` — never the string "None", never ``0``.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [plain_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): plain_value(v) for k, v in value.items()}
    return str(value)


def _section_titles(text: str) -> "list[str]":
    return [m.group(1).strip() for m in re.finditer(r"^##\s+(.+?)\s*$", text, re.MULTILINE)]


def _section_body(text: str, title: str) -> "Optional[str]":
    """The first prose paragraph under ``## <title>``, verbatim, or ``None``."""
    pattern = re.compile(
        r"^##\s+" + re.escape(title) + r"\s*$(.*?)(?=^##\s|\Z)", re.MULTILINE | re.DOTALL
    )
    match = pattern.search(text)
    if match is None:
        return None
    for block in match.group(1).strip().split("\n\n"):
        block = block.strip()
        if block and not block.startswith(("|", "-", "#")):
            return " ".join(block.split())
    return None


def _bullets(pattern: "re.Pattern", text: str) -> "list[str]":
    """Every ``- `` bullet in the first block ``pattern`` matches."""
    match = pattern.search(text)
    if match is None:
        return []
    return [
        line[2:].strip()
        for line in match.group(1).splitlines()
        if line.startswith("- ") and line[2:].strip()
    ]


def _markdown_rows(block: str) -> "list[list[str]]":
    """Split a markdown table body into stripped cell lists (header included)."""
    rows: "list[list[str]]" = []
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        rows.append(cells)
    return rows
