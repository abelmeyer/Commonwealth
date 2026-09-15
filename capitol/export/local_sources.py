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

import json
import re
from datetime import datetime, timezone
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


def _utc_z(value: "Any") -> "Optional[str]":
    """An ISO timestamp (any offset) as the snapshot's ``YYYY-MM-DDTHH:MM:SSZ``."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_qc_json(path: "Path", rel_path: str) -> "dict":
    """Parse one ``cornucopia.qc.QCReport.to_json()`` sidecar into the same
    record shape :func:`parse_qc_report` produces from the markdown twin.

    The sidecar is the machine rendering of the same facts (D-149): it carries
    what the markdown table cannot — per-feed ``expected`` and the newest
    ``last_known_ts`` — so the Capitol can say which feeds the audit required
    and when each last wrote, instead of stamping every feed with the window
    end. Never raises; an unreadable sidecar comes back ``parse_ok: false`` and
    the caller falls back to the markdown twin.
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
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        record["parse_error"] = f"unreadable sidecar ({type(exc).__name__})"
        return record
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        record["parse_error"] = "sidecar schema_version is not 1"
        return record
    verdict = payload.get("verdict")
    if verdict not in ("OK", "FAIL"):
        record["parse_error"] = "sidecar carries no OK|FAIL verdict"
        return record
    record["result"] = verdict
    record["date"] = payload.get("report_date") if isinstance(payload.get("report_date"), str) else None
    record["window_start"] = payload.get("window_start")
    record["window_end"] = payload.get("window_end")
    feeds = []
    for feed in payload.get("feeds") or ():
        if not isinstance(feed, dict):
            continue
        entry = {
            "venue": str(feed.get("venue", "")),
            "channel": str(feed.get("channel", "")),
            "symbol": str(feed.get("symbol", "")),
            "rows": int(feed.get("rows") or 0),
            "findings": len(feed.get("findings") or ()),
            "schema": "ok" if feed.get("schema_ok", True) else "BREACH",
        }
        if isinstance(feed.get("expected"), bool):
            entry["expected"] = feed["expected"]
        last = _utc_z(feed.get("last_known_ts"))
        if last:
            entry["last_known_utc"] = last
        feeds.append(entry)
    record["feeds"] = feeds
    record["missing"] = [
        f"{m.get('venue')} {m.get('channel')} {m.get('symbol')}"
        for m in payload.get("missing") or ()
        if isinstance(m, dict)
    ]
    notes = []
    for feed in payload.get("feeds") or ():
        for gap in (feed.get("edge_notes") or ()) if isinstance(feed, dict) else ():
            try:
                notes.append(
                    f"{feed['venue']} {feed['channel']} {feed['symbol']}: "
                    f"{gap['start']} → {gap['end']} ({float(gap['seconds']):.0f}s, {gap['kind']})"
                )
            except (KeyError, TypeError, ValueError):
                continue
    record["edge_notes"] = notes
    if record["date"] is None:
        record["parse_error"] = "sidecar carries no report_date"
        return record
    record["parse_ok"] = True
    return record


def read_qc_reports(repo_root: "Path", qc_dir: str = "data/qc") -> "list[dict]":
    """Every nightly QC report on this machine, oldest first.

    Each report is read from its JSON sidecar when one sits beside the
    markdown (the machine rendering of the same audit — per-feed ``expected``
    and ``last_known_ts`` live only there), falling back to the markdown twin
    when the sidecar is absent or unreadable. Raises
    :class:`SourceUnavailable` when the directory does not exist — which is
    the state on any machine that is not the recorder node, and is
    emphatically not "the feeds are clean".
    """
    root = repo_root / qc_dir
    if not root.is_dir():
        raise SourceUnavailable(
            f"no {qc_dir}/ directory on this machine — nightly QC reports are written by the "
            "recorder node (run_qc.py) and are not committed to git"
        )
    reports = []
    for path in sorted(root.glob("*.md")):
        rel = path.relative_to(repo_root).as_posix()
        twin = path.with_suffix(".json")
        record = parse_qc_json(twin, twin.relative_to(repo_root).as_posix()) if twin.is_file() else None
        if record is None or not record["parse_ok"]:
            record = parse_qc_report(path, rel)
        reports.append(record)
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


# --------------------------------------------------------------------------
# The rulebook (RULES.md) — the pre-registered slate, amendments, holdout
# --------------------------------------------------------------------------

_SLATE_HEADER = re.compile(r"^##\s+4\.\s+Pre-registered hypothesis slate", re.MULTILINE)
_HOLDOUT_HEADER = re.compile(r"^##\s+1\.\s+Locked final holdout", re.MULTILINE)
#: Two spellings exist in RULES.md: the first two amendments are bold
#: paragraphs (``**Amendment 1 · 2026-07-26 · title**``), the later ones are
#: headings (``## Amendment 3 — 2026-08-05 — title``). Both are amendments.
_AMENDMENT_HEADER = re.compile(
    r"^(?:##\s+|\*\*)Amendment\s+(\d+)\s+[—·]\s+(\d{4}-\d{2}-\d{2})\s+[—·]\s+(.+?)\s*$",
    re.MULTILINE,
)
_HYPOTHESIS_ID = re.compile(r"^H\d+$")


def read_rules_registry(repo_root: "Path", filename: str = "RULES.md") -> "dict":
    """The pre-registration document, as data: slate, amendments, holdout table.

    Read, never interpreted. Every hypothesis row is carried with its text
    verbatim (mechanism sketch and predicted sign are the pre-registered
    claims — summarising them would be a second registration). Hypotheses
    added under an ``## Amendment N`` heading are attributed to that
    amendment; the original slate's rows to "original slate".
    """
    path = repo_root / filename
    if not path.is_file():
        raise SourceUnavailable(f"no {filename} in this checkout")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SourceUnavailable(f"{filename} could not be read ({type(exc).__name__})")

    amendments = []
    for match in _AMENDMENT_HEADER.finditer(text):
        number = int(match.group(1))
        title = match.group(3).strip()
        heading = match.group(0).startswith("##")
        if heading:
            body = _section_body(text, match.group(0)[3:].strip())
        else:
            # a bold paragraph: the title runs to the closing ** (possibly on
            # the next line); the summary is the paragraph that follows it
            rest = text[match.end():]
            close = rest.find("**")
            if not title.endswith("**") and close != -1:
                title = (title + " " + " ".join(rest[:close].split())).strip()
            title = title.rstrip("*").strip()
            after = rest[close + 2:] if close != -1 else rest
            paragraphs = [b.strip() for b in after.split("\n\n") if b.strip()]
            body = " ".join(paragraphs[0].split()) if paragraphs else ""
            if body.startswith(("|", "#")):
                body = ""
        amendments.append(
            {
                "number": number,
                "date": match.group(2),
                "title": title,
                "summary": body or "",
                "_start": match.start(),
            }
        )

    hypotheses = []
    for table_start, rows in _hypothesis_tables(text):
        header = [cell.lower() for cell in rows[0]]
        try:
            id_col = next(i for i, h in enumerate(header) if h in ("#", "id"))
            title_col = next(i for i, h in enumerate(header) if h.startswith("hypothesis"))
            district_col = next(i for i, h in enumerate(header) if h.startswith("district"))
            mech_col = next(i for i, h in enumerate(header) if h.startswith("mechanism"))
            sign_col = next(i for i, h in enumerate(header) if h.startswith("predicted"))
        except StopIteration:
            continue
        owner = "original slate"
        registered = ""
        for amendment in amendments:
            if amendment["_start"] < table_start:
                owner = f"Amendment {amendment['number']}"
                registered = amendment["date"]
        for cells in rows[1:]:
            if len(cells) <= max(id_col, title_col, district_col, mech_col, sign_col):
                continue
            hid = cells[id_col].strip("* ")
            if not _HYPOTHESIS_ID.match(hid):
                continue
            hypotheses.append(
                {
                    "id": hid,
                    "title": cells[title_col],
                    "district": cells[district_col],
                    "mechanism": cells[mech_col],
                    "predicted_sign": cells[sign_col],
                    "added_by": owner,
                    "registered": registered,
                }
            )

    holdout = []
    hmatch = _HOLDOUT_HEADER.search(text)
    if hmatch is not None:
        section = text[hmatch.end():]
        nxt = re.search(r"^##\s", section, re.MULTILINE)
        block = section[: nxt.start()] if nxt else section
        rows = _markdown_rows(block)
        for cells in rows[1:]:
            if len(cells) < 2 or set(cells[0]) <= {"-", ":"}:
                continue
            holdout.append({"district": cells[0], "period": cells[1]})

    for amendment in amendments:
        amendment.pop("_start", None)

    registered_at = _registered_at(text)
    out = {"hypotheses": hypotheses, "amendments": amendments, "holdout": holdout}
    if registered_at:
        out["registered_at"] = registered_at
    return out


def _hypothesis_tables(text: str) -> "list[tuple[int, list[list[str]]]]":
    """Every markdown table whose header names a hypothesis column, with its offset."""
    tables = []
    for match in re.finditer(r"(?:^\|.*\n)+", text, re.MULTILINE):
        rows = _markdown_rows(match.group(0))
        if not rows:
            continue
        header = " ".join(rows[0]).lower()
        if "hypothesis" in header and ("mechanism" in header or "predicted" in header):
            rows = [cells for cells in rows if not all(set(c) <= {"-", ":"} for c in cells)]
            tables.append((match.start(), rows))
    return tables


def _registered_at(text: str) -> "Optional[str]":
    """The date RULES.md says it was committed, if it says one near the top."""
    head = text[:1200]
    match = re.search(r"(\d{4}-\d{2}-\d{2})", head)
    return match.group(1) if match else None


# --------------------------------------------------------------------------
# Ledger extras — the standing subscriptions table and the raw line items
# --------------------------------------------------------------------------

_SUBSCRIPTIONS_HEADER = re.compile(r"^##\s+Standing subscriptions", re.MULTILINE)
_MONEY = re.compile(r"\$\s*(\d+(?:\.\d+)?)")


def read_ledger_extras(repo_root: "Path", ledger_dir: str = "ledger") -> "dict":
    """Two things bursar's summary does not carry: the subscriptions table in
    ``ledger/README.md`` and the individual rows, newest first.

    Rows come from ``bursar.parser`` (one parser, one set of rules) so a row
    the summary counts is exactly a row shown here. A subscription's monthly
    amount is the first ``$n`` in its plan cell; a plan with no dollar figure
    (``free``, ``existing subscription``) carries no amount rather than a zero.
    """
    root = repo_root / ledger_dir
    if not root.is_dir():
        raise SourceUnavailable(f"no {ledger_dir}/ directory in this checkout")
    from bursar.parser import parse_ledger_dir  # lazy: see module docstring

    try:
        rows, _errors = parse_ledger_dir(root)
    except Exception as exc:
        raise SourceUnavailable(f"the Ledger rows could not be parsed ({type(exc).__name__})")
    lines = [
        {
            "date": row.date,
            "category": row.category,
            "amount_usd": float(row.amount_usd),
            "estimate": bool(row.is_estimate),
            "note": row.notes,
            "file": f"{ledger_dir}/{Path(row.source_file).name}",
        }
        for row in sorted(rows, key=lambda r: (r.date, r.source_file, r.line_no), reverse=True)
    ]

    subscriptions = []
    readme = root / "README.md"
    if readme.is_file():
        text = readme.read_text(encoding="utf-8")
        match = _SUBSCRIPTIONS_HEADER.search(text)
        if match is not None:
            section = text[match.end():]
            nxt = re.search(r"^##\s", section, re.MULTILINE)
            block = section[: nxt.start()] if nxt else section
            table = _markdown_rows(block)
            for cells in table[1:]:
                if len(cells) < 4 or all(set(c) <= {"-", ":"} for c in cells):
                    continue
                status_word = re.match(r"\**\s*([A-Za-z]+)", cells[2])
                entry = {
                    "name": cells[0].replace("`", ""),
                    "plan": cells[1],
                    "status": status_word.group(1).upper() if status_word else cells[2],
                    "note": cells[3],
                }
                money = _MONEY.search(cells[1])
                if money:
                    entry["amount_usd"] = float(money.group(1))
                since = re.search(r"(\d{4}-\d{2}-\d{2})", cells[2])
                if since:
                    entry["since"] = since.group(1)
                subscriptions.append(entry)
    return {"subscriptions": subscriptions, "lines": lines}


# --------------------------------------------------------------------------
# WRDS / CRSP — the research datasets (D-142, D-154)
# --------------------------------------------------------------------------
#
# These are the datasets District 2 holds an academic licence to QUERY. They
# are not recorded and there is no feed: a study opens a WRDS session, reads
# what it needs, and the rows stay in memory or under the gitignored ``data/``
# tree. **No CRSP row may ever enter this repository or a published snapshot**
# (D-142), which is why everything below yields library names, table names,
# counts and date spans — and nothing else. There is deliberately no code path
# here that can return a ticker, a permno or a price.
#
# ``docs/wrds.md`` is the record of what Duke actually licenses: its library
# table says what each one is and which pre-registered hypotheses need it, and
# the prose line under step 1 records the preflight's Present/Absent verdict.
# Parsing that file rather than restating it keeps one copy of the inventory in
# the repo — a library this exporter has never heard of cannot be invented, and
# a library the operator loses access to disappears from the page when the doc
# is updated.

WRDS_DOC_PATH = "docs/wrds.md"
D2_UNIVERSE_PATH = "data/d2/universe.csv.gz"

_WRDS_TABLE_HEADER = re.compile(r"^\|\s*library\s*\|", re.MULTILINE | re.IGNORECASE)
_WRDS_PRESENT = re.compile(r"Present:\s*([^.]+)\.", re.IGNORECASE)
_WRDS_ABSENT = re.compile(r"Absent:\s*([^.]+)\.", re.IGNORECASE)
_WRDS_BOLD = re.compile(r"\*\*([A-Za-z][A-Za-z0-9_]*)\*\*")
_WRDS_TICKED = re.compile(r"`([A-Za-z][A-Za-z0-9_]*)`")
_WRDS_HYPOTHESIS = re.compile(r"\bH(\d+)\b")


def _wrds_names(cell: str) -> "list[str]":
    """The library name(s) a table cell declares.

    Bold is the doc's convention for a library it describes in its own right
    (``**crsp**``, ``**tfn** / **wrdssec**``). The catch-all row names its
    libraries in plain text (``trace, audit, boardex, …``); those are still
    real libraries and the Present/Absent line still rules on them, so they are
    read too rather than dropped for being un-bolded.
    """
    bold = _WRDS_BOLD.findall(cell)
    if bold:
        return bold
    plain = []
    for token in re.split(r"[,/]", cell):
        name = token.strip().strip("*` ")
        if re.fullmatch(r"[a-z][a-z0-9_]*", name):
            plain.append(name)
    return plain


def read_wrds_inventory(repo_root: "Path", filename: str = WRDS_DOC_PATH) -> "dict":
    """What ``docs/wrds.md`` records as licensed, and what each library is for.

    Returns the doc's library table joined to its Present/Absent verdict.
    Nothing is inferred: a library the doc does not mention is not in the
    result, and ``present`` is empty until the preflight has actually run and
    its verdict has been written down.
    """
    path = repo_root / filename
    text = _read_text(path, "the WRDS dataset inventory")

    present: "list[str]" = []
    absent: "list[str]" = []
    match = _WRDS_PRESENT.search(text)
    if match is not None:
        present = _WRDS_TICKED.findall(match.group(1))
    match = _WRDS_ABSENT.search(text)
    if match is not None:
        absent = _WRDS_TICKED.findall(match.group(1))

    libraries: "list[dict]" = []
    header = _WRDS_TABLE_HEADER.search(text)
    if header is not None:
        block = text[header.start():]
        nxt = re.search(r"^(?:##\s|\n\n(?!\|))", block[1:], re.MULTILINE)
        if nxt is not None:
            block = block[: nxt.start() + 1]
        rows = _markdown_rows(block)
        for cells in rows[1:]:
            if len(cells) < 3 or all(set(c) <= {"-", ":"} for c in cells):
                continue
            names = _wrds_names(cells[0])
            if not names:
                continue
            tables = [t for t in _WRDS_TICKED.findall(cells[0])]
            what = _clean_cell(cells[1])
            who = _clean_cell(cells[2])
            hypotheses = sorted({"H" + n for n in _WRDS_HYPOTHESIS.findall(who)},
                                key=lambda h: int(h[1:]))
            for name in names:
                libraries.append({
                    "library": name,
                    # a library sharing a row with another ("tfn / wrdssec")
                    # shares its description; the doc draws no finer line and
                    # neither does this
                    "tables": list(tables),
                    "what": what,
                    "who": who,
                    "hypotheses": hypotheses,
                })

    frontmatter = parse_frontmatter(text)
    recorded = frontmatter.get("date")
    return {
        "libraries": libraries,
        "present": present,
        "absent": absent,
        "recorded_date": str(recorded) if recorded else None,
    }


def read_d2_universe_summary(
    repo_root: "Path", table_path: str = D2_UNIVERSE_PATH
) -> "dict":
    """Counts and date spans over District 2's local membership table — never a row.

    This is the one place in the exporter that touches CRSP-derived data, and
    it is written so that nothing row-shaped can escape it: it returns a dict
    of five numbers and two dates, built from aggregates, and it never returns,
    logs or stores the frame. ``districts.d2.universe_loader.summarize`` states
    the same rule for the CLI (D-142, D-152); this is its structured twin.

    The table itself is machine-local and gitignored — the loader refuses to
    write it anywhere committable — so on CI, on the droplet, and on any
    machine where the loader has not been run this raises
    :class:`SourceUnavailable` and the dataset reads "we could not look",
    never "no listings".
    """
    path = repo_root / table_path
    if not path.is_file():
        raise SourceUnavailable(
            f"no District 2 membership table at {table_path} on this machine — it is written "
            "by `python -m districts.d2.universe_loader` where WRDS credentials exist, and it "
            "is never committed (academic licence, D-142)"
        )
    try:
        from districts.d2.universe_loader import read_table
    except Exception as exc:  # noqa: BLE001 - pandas or the district may be absent
        raise SourceUnavailable(
            f"the District 2 universe loader is not importable here ({type(exc).__name__})"
        )
    try:
        frame = read_table(path)
    except Exception as exc:  # noqa: BLE001
        raise SourceUnavailable(
            f"the District 2 membership table could not be read ({type(exc).__name__})"
        )
    if frame.empty:
        return {"listing_intervals": 0}
    summary = {
        "listing_intervals": int(len(frame)),
        "distinct_tickers": int(frame["symbol"].nunique()),
        "with_delisting_date": int(frame["delisted_ts"].notna().sum()),
    }
    first = frame["listed_ts"].min()
    last = frame["listed_ts"].max()
    # dates, never timestamps with a machine's clock on them
    if first is not None and first == first:  # NaT-safe
        summary["first_listed"] = f"{first:%Y-%m-%d}"
    if last is not None and last == last:
        summary["last_listed"] = f"{last:%Y-%m-%d}"
    return summary


# --------------------------------------------------------------------------
# RULES §5 — the regime tilt table (allocator hysteresis, Observatory page)
# --------------------------------------------------------------------------

_REGIME_TABLE_HEADER = re.compile(r"^##\s+5\.\s+Regime tilt table[^\n]*\n", re.MULTILINE)
#: RULES.md's own prose states the persistence and rotation-cap numbers in
#: words, not just in ``allocator.regime``'s defaults — this reads THAT text
#: rather than importing the allocator's constants, so a RULES amendment that
#: changes either number is picked up without anyone touching this file, and
#: so the page can never show a number the pre-registration document itself
#: does not say (CONTRACT: "quoted from RULES.md's own text ... do not retype
#: numbers").
_PERSISTENCE_DAYS = re.compile(r"persist\s*≥\s*(\d+)\s*trading days")
_ROTATION_CAP = re.compile(r"structural\s+rotations?\s*≤\s*(\d+)\s*(?:/|per)\s*(\d+)\s*weeks?")
#: The bracketed aside RULES §5 uses to mark its own numbers provisional.
_PLACEHOLDER_MARK = re.compile(r"⟦([^⟧]*)⟧")


def read_regime_tilt_table(repo_root: "Path", filename: str = "RULES.md") -> "dict":
    """RULES §5, as data: the tilt table rows, verbatim, plus the hysteresis text.

    Every cell is carried exactly as written — a retyped "100%" that drifts
    from a later amendment would be a second, silently divergent copy of a
    pre-registered number. ``is_placeholder`` and ``placeholder_note`` come
    from RULES §5's own bracketed aside (``⟦Numbers finalized at Phase 7
    start via amendment; placeholders:⟧``) rather than from a guess made here,
    so the day that amendment lands and the bracket is removed, this reader
    stops calling the table a placeholder without anyone touching this code.
    """
    path = repo_root / filename
    if not path.is_file():
        raise SourceUnavailable(f"no {filename} in this checkout")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SourceUnavailable(f"{filename} could not be read ({type(exc).__name__})")

    match = _REGIME_TABLE_HEADER.search(text)
    if match is None:
        raise SourceUnavailable(f"{filename} has no '## 5. Regime tilt table' section")
    section = text[match.end():]
    nxt = re.search(r"^##\s", section, re.MULTILINE)
    body = section[: nxt.start()] if nxt else section

    persistence = _PERSISTENCE_DAYS.search(body)
    rotation = _ROTATION_CAP.search(body)
    if persistence is None or rotation is None:
        raise SourceUnavailable(
            f"{filename} §5 does not state its persistence/rotation-cap numbers in the "
            "expected words ('persist ≥ N trading days', '≤ N structural rotation(s) per N "
            "weeks') — refusing to guess at a hysteresis policy this reader cannot quote"
        )

    placeholder = _PLACEHOLDER_MARK.search(body)
    hysteresis_text = ""
    for paragraph in body.strip().split("\n\n"):
        paragraph = paragraph.strip()
        if paragraph and not paragraph.startswith(("|", "-", "#")):
            hysteresis_text = " ".join(paragraph.split())
            break

    rows = []
    for cells in _markdown_rows(body):
        if len(cells) < 3 or set(cells[0]) <= {"-", ":"}:
            continue
        if cells[0].strip().lower() == "regime":
            continue
        rows.append({"regime": cells[0], "gross": cells[1], "family_tilts": cells[2]})

    return {
        "rows": rows,
        "hysteresis_text": hysteresis_text,
        "persistence_days_required": int(persistence.group(1)),
        "min_days_between_rotations": int(rotation.group(2)) * 7,
        "max_rotations_per_window": int(rotation.group(1)),
        "is_placeholder": placeholder is not None,
        "placeholder_note": placeholder.group(1).strip() if placeholder else "",
    }
