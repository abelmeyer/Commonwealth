#!/usr/bin/env python3
"""Preflight: is this machine ready to register T-0002 and spend trial #1?

Registering a tribute is the one action in this project that cannot be taken
back. It increments the MLflow trial counter (RULES §2), and that counter is
the denominator every future strategy's statistical bar is divided by — there
is no decrement, no undo, no "we didn't mean that one". The same is true, in a
smaller way, of Phase 0 acceptance: the 72-hour zero-gap recording window
(SPEC §18) is either evidenced by the QC reports or it is not, and ticking it
early makes the project's own record wrong.

So this script exists to answer one question out loud, in plain English:
**is the machine actually in the state the operator believes it is in?**

It checks eleven things across six areas — the recording clock, the trial
counter, the system of record, the tribute manifest, the safety machinery, and
the cost model — and it reports each one independently. A check that cannot
run says "could not check, because X". A "could not check" is NEVER shown as a
pass and never lets the verdict read READY: conflating "fine" with "unknown"
is the exact failure this whole project is built to avoid.

STRICTLY READ-ONLY. It writes no file, registers nothing, restarts nothing,
sends no mutating request, and never opens the ArcticDB market-data store
(opening an ArcticDB URI can create directories and lock files, which would be
a write). It is safe to run at any time, including in the middle of the
recording clock. ``tests/tools/test_preflight_first_trial.py`` scans this
source and fails if a write-capable call appears in it.

Usage:
    python tools/preflight_first_trial.py
    python tools/preflight_first_trial.py --json
    python tools/preflight_first_trial.py --skip-tests     (skip the ~90s audit suite)
    python tools/preflight_first_trial.py --manifest tributes/.../T-0003-....md

Exit codes: 0 = READY, 2 = READY WITH CAVEATS, 1 = NOT READY (this includes
"could not certify" — an unknown on a load-bearing check is not readiness).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import socket
import subprocess
import sys
import traceback
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    # The one `.insert(` in this file, and the read-only guard in
    # tests/tools/test_preflight_first_trial.py exempts exactly this receiver.
    sys.path.insert(0, str(REPO_ROOT))

# --- constants ---------------------------------------------------------------

#: SPEC §18 Phase 0 acceptance: 72h of continuous L2 recording with zero
#: unexplained gaps on the primary recording node (D-053: the always-on VPS).
TARGET_HOURS = 72.0

#: The systemd unit that owns the recorder on the VPS (docs/runbook.md).
RECORDER_UNIT = "commonwealth-recorder"

#: Default tribute for the first trial (docs/turning-point.md, Lane B5).
DEFAULT_MANIFEST = "tributes/microstructure/T-0002-order-flow-imbalance.md"

#: Nightly QC reports land here as ``YYYY-MM-DD.md`` (cornucopia/qc/flows.py).
#: A ``.json`` sidecar of the same stem is preferred when present, but nothing
#: here depends on one existing.
QC_REPORT_DIR = REPO_ROOT / "data" / "qc"

#: Two consecutive nightly windows count as contiguous if the later one starts
#: no more than this long after the earlier one ended.
QC_CONTIGUITY_TOLERANCE_SECONDS = 300.0

#: A manifest must NOT carry any of these before registration: the holdout
#: dates are crystallized BY intake, AT registration (RULES §1). A pre-filled
#: snapshot means the manifest was already registered, or somebody wrote the
#: holdout boundary by hand — either way, not a first registration.
CRYSTALLIZED_FIELDS = (
    "holdout_snapshot", "holdout_dates", "holdout_start", "holdout_end",
    "registered_at", "registration_timestamp", "registered",
)

#: HTTP timeout for every network read here, seconds. Short on purpose: a
#: preflight that hangs is a preflight nobody runs.
HTTP_TIMEOUT = 6.0

#: Status vocabulary. Four values, and the fourth is the important one.
OK = "ok"            # checked, and fine
WARN = "warn"        # checked, fine, but the operator must see it
STOP = "stop"        # checked, and it blocks
UNKNOWN = "unknown"  # could NOT be checked — never a pass

_BADGE = {OK: "[ OK ]", WARN: "[WARN]", STOP: "[STOP]", UNKNOWN: "[ ?? ]"}

VERDICT_READY = "READY"
VERDICT_CAVEATS = "READY WITH CAVEATS"
VERDICT_NOT_READY = "NOT READY"
_EXIT_CODE = {VERDICT_READY: 0, VERDICT_CAVEATS: 2, VERDICT_NOT_READY: 1}


# --- the read-only subprocess gate -------------------------------------------

#: Every external command this tool may run, as an exact argv prefix. The gate
#: below refuses anything not listed. This is belt-and-braces on top of the
#: source scan in tests: the scan proves no mutating call is WRITTEN, this
#: proves none can be ASSEMBLED at runtime from a variable.
_ALLOWED_COMMANDS: Tuple[Tuple[str, ...], ...] = (
    ("git", "rev-parse", "HEAD"),
    ("git", "rev-parse", "--abbrev-ref", "HEAD"),
    ("git", "status", "--porcelain"),
    ("systemctl", "is-active", RECORDER_UNIT),
    ("systemctl", "show", RECORDER_UNIT, "-p", "ActiveEnterTimestamp", "--value"),
    ("pgrep", "-f", "run_recorder.py"),
)

#: The audit-suite invocation, whose first element is the running interpreter.
#: ``no:cacheprovider`` keeps pytest from writing ``.pytest_cache``; the repo's
#: own ``pytest.ini`` already supplies ``-q``, and passing a second ``-q`` here
#: would suppress the very summary line this tool reports.
_PYTEST_ARGV: Tuple[str, ...] = (
    "-m", "pytest", "tests/lookahead", "-p", "no:cacheprovider",
)


class NotReadOnly(RuntimeError):
    """A command was proposed that this tool is not allowed to run."""


def _assert_read_only(cmd: Sequence[str]) -> None:
    """Refuse any command outside the allowlist. Raises :class:`NotReadOnly`."""
    argv = tuple(str(part) for part in cmd)
    if argv[:1] == (sys.executable,):
        if argv[1:] == _PYTEST_ARGV:
            return
        raise NotReadOnly(f"interpreter command not allowlisted: {argv!r}")
    if argv in _ALLOWED_COMMANDS:
        return
    raise NotReadOnly(f"command not allowlisted (this tool is read-only): {argv!r}")


def _run_readonly(cmd: Sequence[str], timeout: float = 30.0) -> "Tuple[int, str, str]":
    """Run an allowlisted, read-only command. The ONLY subprocess call here."""
    _assert_read_only(cmd)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # the audit suite leaves no __pycache__
    proc = subprocess.run(  # noqa: S603 - argv is allowlisted above
        list(cmd), cwd=str(REPO_ROOT), capture_output=True, text=True,
        timeout=timeout, env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _http_get_status(url: str, headers: Optional[Dict[str, str]] = None) -> int:
    """GET a URL and return its HTTP status. The ONLY network call here.

    No body is sent, no method other than GET is used, and the response body is
    discarded — nothing this tool does can change anything on the far side.
    """
    request = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


# --- result model ------------------------------------------------------------

@dataclass
class CheckResult:
    """One independent check. ``status`` is the whole point; see the vocabulary."""

    key: str
    group: str
    title: str
    status: str
    headline: str
    means: str = ""                                   # plain English, no jargon
    detail: List[str] = field(default_factory=list)
    fix: List[str] = field(default_factory=list)      # what to do if not OK
    data: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key, "group": self.group, "title": self.title,
            "status": self.status, "headline": self.headline, "means": self.means,
            "detail": list(self.detail), "fix": list(self.fix), "data": self.data,
        }


def _unknown(key: str, group: str, title: str, because: str, *,
             means: str = "", fix: Optional[List[str]] = None) -> CheckResult:
    """The honest answer when a source is unavailable. Never a pass."""
    return CheckResult(
        key=key, group=group, title=title, status=UNKNOWN,
        headline=f"could not check, because {because}",
        means=means, fix=fix or [], data={"reason": because},
    )


# --- QC report reading (pure, so it is testable without a data directory) ----

@dataclass(frozen=True)
class QCSummary:
    """What one nightly QC report says, however it was encoded."""

    path: str
    source: str                    # "json-sidecar" or "markdown"
    ok: Optional[bool]
    window_start: Optional[dt.datetime]
    window_end: Optional[dt.datetime]
    feeds: Optional[int] = None
    missing: Optional[int] = None
    note: str = ""

    @property
    def usable(self) -> bool:
        return self.ok is not None and self.window_start is not None and self.window_end is not None


_TS_FRACTION = re.compile(r"(\.\d{1,6})\d*")


def parse_timestamp(raw: Any) -> Optional[dt.datetime]:
    """Parse a timestamp as written by pandas/ISO-8601, or return None.

    Tolerates a trailing ``Z`` and sub-microsecond precision (pandas prints
    nanoseconds; ``fromisoformat`` before 3.11 rejects them).
    """
    if isinstance(raw, dt.datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=dt.timezone.utc)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    text = _TS_FRACTION.sub(lambda m: m.group(1), text, count=1)
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


_WINDOW_RE = re.compile(r"^Window:\s*(.+?)\s*(?:→|->)\s*(.+?)\s*$", re.MULTILINE)
_RESULT_RE = re.compile(r"^Result:\s*\*{0,2}([A-Za-z]+)\*{0,2}\s*$", re.MULTILINE)


def parse_qc_markdown(text: str, path: str = "") -> QCSummary:
    """Read a nightly QC report's markdown (``QCReport.to_markdown``)."""
    window = _WINDOW_RE.search(text)
    result = _RESULT_RE.search(text)
    ok: Optional[bool] = None
    if result is not None:
        word = result.group(1).upper()
        if word in ("OK", "PASS"):
            ok = True
        elif word in ("FAIL", "FAILED"):
            ok = False
    missing = None
    if "## MISSING expected feeds" in text:
        section = text.split("## MISSING expected feeds", 1)[1].split("\n##", 1)[0]
        missing = len([ln for ln in section.splitlines() if ln.startswith("- ")])
    feeds = len([ln for ln in text.splitlines()
                 if ln.startswith("| ") and "|---" not in ln and " venue " not in ln])
    return QCSummary(
        path=path, source="markdown", ok=ok,
        window_start=parse_timestamp(window.group(1)) if window else None,
        window_end=parse_timestamp(window.group(2)) if window else None,
        feeds=feeds or None, missing=missing,
    )


def parse_qc_sidecar(payload: Any, path: str = "") -> QCSummary:
    """Read a JSON sidecar if one exists, tolerantly.

    Another session may be adding these; the shape is not settled. Anything
    recognizable is used, anything else is reported as unrecognized so the
    caller falls back to the markdown rather than inventing an answer.
    """
    if not isinstance(payload, dict):
        return QCSummary(path=path, source="json-sidecar", ok=None, window_start=None,
                         window_end=None, note="sidecar is not a JSON object")
    ok: Optional[bool] = None
    raw_ok = payload.get("ok", payload.get("result", payload.get("status")))
    if isinstance(raw_ok, bool):
        ok = raw_ok
    elif isinstance(raw_ok, str):
        word = raw_ok.strip().upper()
        if word in ("OK", "PASS", "PASSED", "TRUE"):
            ok = True
        elif word in ("FAIL", "FAILED", "FALSE"):
            ok = False
    window = payload.get("window") if isinstance(payload.get("window"), dict) else {}
    start = parse_timestamp(payload.get("window_start", window.get("start")))
    end = parse_timestamp(payload.get("window_end", window.get("end")))
    note = "" if (ok is not None and start and end) else "sidecar shape not recognized"
    return QCSummary(
        path=path, source="json-sidecar", ok=ok, window_start=start, window_end=end,
        feeds=payload.get("feeds") if isinstance(payload.get("feeds"), int) else None,
        missing=payload.get("missing") if isinstance(payload.get("missing"), int) else None,
        note=note,
    )


def read_qc_reports(report_dir: Path) -> "Tuple[List[QCSummary], List[str]]":
    """Every readable nightly report, oldest first, plus per-file problems."""
    summaries: List[QCSummary] = []
    problems: List[str] = []
    if not report_dir.is_dir():
        return summaries, problems
    for md_path in sorted(report_dir.glob("*.md")):
        summary: Optional[QCSummary] = None
        sidecar = md_path.with_suffix(".json")
        if sidecar.is_file():
            try:
                summary = parse_qc_sidecar(json.loads(sidecar.read_text(encoding="utf-8")),
                                           path=str(sidecar))
            except (OSError, ValueError) as exc:
                problems.append(f"{sidecar.name}: unreadable ({exc.__class__.__name__})")
                summary = None
            if summary is not None and not summary.usable:
                problems.append(f"{sidecar.name}: {summary.note or 'unusable'}; used the markdown instead")
                summary = None
        if summary is None:
            try:
                summary = parse_qc_markdown(md_path.read_text(encoding="utf-8"), path=str(md_path))
            except OSError as exc:
                problems.append(f"{md_path.name}: unreadable ({exc.__class__.__name__})")
                continue
        if not summary.usable:
            problems.append(f"{md_path.name}: no parseable Window/Result line")
            continue
        summaries.append(summary)
    summaries.sort(key=lambda s: s.window_end or dt.datetime.min.replace(tzinfo=dt.timezone.utc))
    return summaries, problems


@dataclass(frozen=True)
class ZeroGapEvidence:
    """How much unbroken, audited, gap-free recording the reports evidence."""

    hours: float
    start: Optional[dt.datetime]
    end: Optional[dt.datetime]
    reports_used: int
    broken_by: str = ""


def zero_gap_evidence(
    summaries: Sequence[QCSummary],
    tolerance_seconds: float = QC_CONTIGUITY_TOLERANCE_SECONDS,
) -> ZeroGapEvidence:
    """Walk backwards from the newest report while it is OK and contiguous.

    The clock is only as long as the unbroken chain of clean audits behind it:
    one FAIL, or one hole between two audit windows, and the evidence restarts
    from there. This is deliberately conservative — recorder uptime is NOT
    accepted as evidence here, because SPEC §18's acceptance reads the QC
    report (D-064), and a process can be up while its feed is silent.
    """
    usable = [s for s in summaries if s.usable]
    if not usable:
        return ZeroGapEvidence(0.0, None, None, 0, "no readable QC reports")
    newest = usable[-1]
    if not newest.ok:
        return ZeroGapEvidence(0.0, None, None, 0,
                               f"the newest report ({Path(newest.path).name}) says FAIL")
    chain = [newest]
    broken_by = ""
    for older in reversed(usable[:-1]):
        earliest = chain[0]
        if not older.ok:
            broken_by = f"{Path(older.path).name} says FAIL"
            break
        gap = (earliest.window_start - older.window_end).total_seconds()
        if gap > tolerance_seconds:
            broken_by = (f"no audit covers {older.window_end:%Y-%m-%d %H:%M} → "
                         f"{earliest.window_start:%Y-%m-%d %H:%M} UTC")
            break
        if older.window_start >= earliest.window_start:
            continue  # fully contained in what we already have
        chain = [older] + chain
    hours = (chain[-1].window_end - chain[0].window_start).total_seconds() / 3600.0
    return ZeroGapEvidence(hours, chain[0].window_start, chain[-1].window_end,
                           len(chain), broken_by)


def _hours_since(when: Optional[dt.datetime], now: dt.datetime) -> Optional[float]:
    if when is None:
        return None
    return (now - when).total_seconds() / 3600.0


# --- checks: THE CLOCK -------------------------------------------------------

CLOCK = "THE CLOCK — is the 72-hour zero-gap recording window real?"
COUNTER = "THE TRIAL COUNTER — what does 'trial #1' actually mean?"
RECORD = "THE SYSTEM OF RECORD — can the registration be written down?"
TRIBUTE = "THE TRIBUTE — is T-0002 in a registrable state?"
SAFETY = "THE SAFETY MACHINERY"
COSTS = "THE COST MODEL — which cost regime will this run use?"


def check_recorder(ctx: "Context") -> CheckResult:
    """Is the recorder process alive, and how long has it been up uninterrupted?"""
    key, title = "clock.recorder", "recorder process"
    means = ("The recorder is the program that captures the market data. If it "
             "restarted, the unbroken-recording clock restarted with it.")
    try:
        code, out, _ = _run_readonly(("systemctl", "is-active", RECORDER_UNIT), timeout=15.0)
    except (OSError, subprocess.SubprocessError):
        code, out = None, ""
    # systemd answers "unknown" for a unit this machine has never heard of;
    # that is "wrong machine", not "recorder down", so it falls through to the
    # process check rather than being reported as a stopped recorder.
    if code is not None and out.strip() and out.strip() != "unknown":
        state = out.strip()
        uptime_hours, since = None, None
        try:
            _, shown, _ = _run_readonly(
                ("systemctl", "show", RECORDER_UNIT, "-p", "ActiveEnterTimestamp", "--value"),
                timeout=15.0,
            )
            since = _parse_systemd_timestamp(shown.strip())
            uptime_hours = _hours_since(since, ctx.now)
        except (OSError, subprocess.SubprocessError):
            pass
        data = {"unit": RECORDER_UNIT, "state": state,
                "active_since": since.isoformat() if since else None,
                "uptime_hours": uptime_hours}
        if state != "active":
            return CheckResult(
                key, CLOCK, title, STOP,
                f"systemd says {RECORDER_UNIT} is {state!r} — the recorder is NOT running",
                means=means, data=data,
                detail=["if this machine simply has no such unit, systemd also answers "
                        "'inactive' — check `systemctl status` before concluding anything"],
                fix=[f"On the recording node, look at why it stopped before restarting it: "
                     f"`systemctl status {RECORDER_UNIT} --no-pager` and `journalctl -u "
                     f"{RECORDER_UNIT} --since '-2h'`. Restarting resets the 72h clock, so the "
                     f"cause matters more than the restart."],
            )
        detail = []
        if uptime_hours is not None:
            detail.append(f"running without a restart for {uptime_hours:.1f}h "
                          f"(since {since:%Y-%m-%d %H:%M} UTC)")
        else:
            detail.append("running; could not read its start time, so uptime is unknown")
        status = OK if (uptime_hours is None or uptime_hours >= TARGET_HOURS) else WARN
        headline = f"{RECORDER_UNIT} is active"
        if status == WARN:
            headline += f" but has only been up {uptime_hours:.1f}h of the {TARGET_HOURS:.0f}h needed"
        return CheckResult(key, CLOCK, title, status, headline, means=means,
                           detail=detail, data=data)

    try:
        code, out, _ = _run_readonly(("pgrep", "-f", "run_recorder.py"), timeout=15.0)
    except (OSError, subprocess.SubprocessError) as exc:
        return _unknown(key, CLOCK, title,
                        f"this machine has neither systemd nor pgrep ({exc.__class__.__name__})",
                        means=means,
                        fix=["Run this preflight on the primary recording node (the VPS, D-053) — "
                             "that is the only machine whose answer counts."])
    if code == 0 and out.strip():
        pids = out.split()
        return CheckResult(key, CLOCK, title, WARN,
                           f"a recorder process is running here (pid {pids[0]}), but there is no "
                           f"systemd unit to say how long it has been up",
                           means=means, data={"pids": pids},
                           detail=["uptime unknown, so this cannot evidence the 72h window"],
                           fix=["Run this on the VPS, where systemd records the recorder's "
                                "uninterrupted start time."])
    return CheckResult(key, CLOCK, title, STOP,
                       "no recorder process found on this machine",
                       means=means, data={"pids": []},
                       detail=["If this is not the recording node, that is expected — but then "
                               "this machine cannot certify the clock."],
                       fix=["Run this preflight on the primary recording node (the VPS, D-053)."])


def _parse_systemd_timestamp(raw: str) -> Optional[dt.datetime]:
    """Parse systemd's ``ActiveEnterTimestamp`` (e.g. 'Thu 2026-08-09 04:54:42 UTC')."""
    text = raw.strip()
    if not text or text == "n/a":
        return None
    parts = text.split()
    if len(parts) >= 4 and parts[3].upper() == "UTC":
        try:
            naive = dt.datetime.strptime(f"{parts[1]} {parts[2]}", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
        return naive.replace(tzinfo=dt.timezone.utc)
    return parse_timestamp(text)


def check_zero_gap_window(ctx: "Context") -> CheckResult:
    """How many hours of unbroken, audited, gap-free recording are evidenced?"""
    key, title = "clock.window", "zero-gap window"
    means = ("Phase 0 is accepted on 72 hours of recording with no unexplained "
             "silences, evidenced by the nightly QC audits — not by the recorder "
             "merely being switched on.")
    summaries, problems = read_qc_reports(ctx.qc_dir)
    if not summaries:
        because = (f"there are no readable QC reports in {_rel(ctx.qc_dir)}"
                   if ctx.qc_dir.is_dir() else f"{_rel(ctx.qc_dir)} does not exist on this machine")
        return _unknown(key, CLOCK, title, because, means=means,
                        fix=["Run this on the node that holds data/qc/ (the VPS). The nightly "
                             "audit writes one report per day there; without them nothing can "
                             "evidence the window."])
    evidence = zero_gap_evidence(summaries)
    data = {"hours": round(evidence.hours, 2), "target_hours": TARGET_HOURS,
            "reports_used": evidence.reports_used,
            "start": evidence.start.isoformat() if evidence.start else None,
            "end": evidence.end.isoformat() if evidence.end else None,
            "broken_by": evidence.broken_by, "reports_seen": len(summaries),
            "unreadable": problems}
    detail = []
    if evidence.start and evidence.end:
        detail.append(f"contiguous clean audits cover {evidence.start:%Y-%m-%d %H:%M} → "
                      f"{evidence.end:%Y-%m-%d %H:%M} UTC ({evidence.reports_used} report(s))")
    if evidence.broken_by:
        detail.append(f"the chain stops there because {evidence.broken_by}")
    detail.append("the nightly audit runs at 03:30 UTC, so this evidence always trails "
                  "the present by up to a day")
    for problem in problems:
        detail.append(f"unreadable: {problem}")
    if evidence.hours >= TARGET_HOURS:
        return CheckResult(key, CLOCK, title, OK,
                           f"{evidence.hours:.1f}h of unbroken gap-free recording evidenced "
                           f"(need {TARGET_HOURS:.0f}h)",
                           means=means, detail=detail, data=data)
    shortfall = TARGET_HOURS - evidence.hours
    return CheckResult(key, CLOCK, title, STOP,
                       f"only {evidence.hours:.1f}h of the {TARGET_HOURS:.0f}h zero-gap window is "
                       f"evidenced — {shortfall:.1f}h short",
                       means=means, detail=detail, data=data,
                       fix=[f"Wait. Nothing can accelerate this (turning-point Lane A1). Let the "
                            f"recorder run undisturbed and re-run this preflight after the next "
                            f"nightly QC report lands; a restart or a gap starts the {TARGET_HOURS:.0f}h "
                            f"over."])


def check_qc_latest(ctx: "Context") -> CheckResult:
    """Does the newest nightly QC report say ok, and how old is it?"""
    key, title = "clock.qc_report", "latest QC report"
    means = ("The nightly QC audit is what actually looks at the recorded data "
             "and asks whether anything is missing. A stale report means nobody "
             "has looked recently.")
    summaries, problems = read_qc_reports(ctx.qc_dir)
    if not summaries:
        because = (f"there are no readable QC reports in {_rel(ctx.qc_dir)}"
                   if ctx.qc_dir.is_dir() else f"{_rel(ctx.qc_dir)} does not exist on this machine")
        return _unknown(key, CLOCK, title, because, means=means,
                        fix=["Run this on the node that holds data/qc/, or run the audit there: "
                             "`python run_qc.py --once`."])
    newest = summaries[-1]
    age = _hours_since(newest.window_end, ctx.now)
    data = {"path": newest.path, "source": newest.source, "ok": newest.ok,
            "window_end": newest.window_end.isoformat() if newest.window_end else None,
            "age_hours": None if age is None else round(age, 2),
            "feeds": newest.feeds, "missing": newest.missing, "unreadable": problems}
    detail = [f"read from the {newest.source} ({Path(newest.path).name})"]
    if newest.feeds:
        detail.append(f"{newest.feeds} feeds audited"
                      + (f", {newest.missing} missing" if newest.missing else ""))
    if not newest.ok:
        return CheckResult(key, CLOCK, title, STOP,
                           f"the newest QC report says FAIL (window ended "
                           f"{newest.window_end:%Y-%m-%d %H:%M} UTC)",
                           means=means, detail=detail, data=data,
                           fix=["Open the report and read its gap detail before doing anything "
                                f"else: {_rel(Path(newest.path))}. A FAIL is either a real "
                                "recording hole (the clock restarts) or an explained edge effect "
                                "(D-103) — never assume which."])
    if age is not None and age > 30.0:
        return CheckResult(key, CLOCK, title, WARN,
                           f"the newest QC report is OK but {age:.1f}h old",
                           means=means, detail=detail, data=data,
                           fix=["Run a fresh audit on the recording node (`python run_qc.py "
                                "--once`) so the verdict rests on today's data, not yesterday's."])
    age_text = f"{age:.1f}h old" if age is not None else "age unknown"
    return CheckResult(key, CLOCK, title, OK, f"newest QC report says OK ({age_text})",
                       means=means, detail=detail, data=data)


# --- checks: THE TRIAL COUNTER ----------------------------------------------

def count_trials_readonly(client: Any, experiment_id: str, view_all: int) -> "List[Any]":
    """Every run in the trials experiment, paginated. Reads only.

    Mirrors ``cornucopia.trials.TrialRegistry._all_runs`` (every run state
    counts, RULES §7) but deliberately does NOT go through ``TrialRegistry``:
    that class's ``_experiment_id()`` is get-or-CREATE, and creating an
    experiment is a write. A preflight must be able to say "the experiment does
    not exist yet" without bringing it into existence.
    """
    runs: List[Any] = []
    page_token = None
    while True:
        page = client.search_runs([experiment_id], run_view_type=view_all,
                                  max_results=1000, page_token=page_token)
        runs.extend(page)
        page_token = getattr(page, "token", None)
        if not page_token:
            return runs


def check_trial_counter(ctx: "Context") -> CheckResult:
    """Is MLflow reachable, and what is the current global trial count N?"""
    key, title = "trials.counter", "MLflow trial counter"
    means = ("Every experiment ever run is registered here. N is the number the "
             "statistics divide by: the more trials, the higher the bar a "
             "strategy must clear to count as a discovery (RULES §2). It can "
             "only ever go up.")
    try:
        from cornucopia.trials import _VIEW_ALL, TrialsConfig
    except Exception as exc:  # noqa: BLE001 - report, never raise
        return _unknown(key, COUNTER, title,
                        f"cornucopia.trials will not import ({exc.__class__.__name__}: {exc})",
                        means=means)
    config = TrialsConfig()
    uri = config.tracking_uri.rstrip("/")
    try:
        status = _http_get_status(f"{uri}/health")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return _unknown(key, COUNTER, title, f"MLflow at {uri} is unreachable ({exc})",
                        means=means,
                        fix=[f"Start it on the node that owns the counter: `python "
                             f"run_mlflow_server.py`, then re-run this. Registering a tribute "
                             f"without MLflow is forbidden — the counter is the whole discipline."])
    if not 200 <= status < 300:
        return _unknown(key, COUNTER, title, f"MLflow at {uri} answered HTTP {status} on /health",
                        means=means,
                        fix=["Fix MLflow before running any experiment (CLAUDE.md invariant)."])
    try:
        from mlflow.tracking import MlflowClient

        client = MlflowClient(tracking_uri=uri)
        experiment = client.get_experiment_by_name(config.experiment_name)
        if experiment is None:
            runs: List[Any] = []
            experiment_exists = False
        else:
            runs = count_trials_readonly(client, experiment.experiment_id, _VIEW_ALL)
            experiment_exists = True
    except Exception as exc:  # noqa: BLE001 - report, never raise
        return _unknown(key, COUNTER, title,
                        f"MLflow answered /health but the counter would not read "
                        f"({exc.__class__.__name__}: {exc})",
                        means=means,
                        fix=["Check the tracking server's backing store; a healthy server with an "
                             "unreadable experiment is the worst of both worlds."])
    n_global = len(runs)
    n_scope = len([r for r in runs
                   if getattr(getattr(r, "data", None), "tags", {}).get("family") == "microstructure"
                   and getattr(getattr(r, "data", None), "tags", {}).get("district") == "D1"])
    data = {"tracking_uri": uri, "global_n": n_global, "microstructure_d1_n": n_scope,
            "experiment": config.experiment_name, "experiment_exists": experiment_exists}
    if n_global == 0:
        detail = [f"scope microstructure×D1 (the one T-0002 pools into): {n_scope}"]
        if not experiment_exists:
            detail.append(f"the {config.experiment_name!r} experiment does not exist yet — "
                          f"nothing has ever been registered. Intake creates it; this preflight "
                          f"deliberately does not.")
        return CheckResult(key, COUNTER, title, OK,
                           "counter is at 0 — registering this tribute really is trial #1",
                           means=means, data=data, detail=detail)
    return CheckResult(
        key, COUNTER, title, WARN,
        f"THE COUNTER IS NOT ZERO: global N = {n_global}. This run would be trial #{n_global + 1}, "
        f"not trial #1",
        means=means, data=data,
        detail=[f"scope microstructure×D1 (the one that sets T-0002's statistical bar): {n_scope}",
                "N never decreases, so this is not an error to fix — it is a fact to understand "
                "before the manifest's trials_at_entry snapshot is taken."],
        fix=[f"Before registering, establish what those {n_global} trials were and whether they "
             f"were meant to count. Then decide knowingly: the manifest will snapshot "
             f"trials_at_entry = {n_global}, and every DSR bar for this family will be computed "
             f"against it."],
    )


# --- checks: THE SYSTEM OF RECORD -------------------------------------------

_TABLE_RE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?([a-z_]+)",
                       re.IGNORECASE)


def expected_tables(migrations_dir: Path) -> List[str]:
    """Table names the versioned migrations create (never a hardcoded list)."""
    names: List[str] = []
    if not migrations_dir.is_dir():
        return names
    for sql_path in sorted(migrations_dir.glob("*.sql")):
        try:
            text = sql_path.read_text(encoding="utf-8")
        except OSError:
            continue
        for name in _TABLE_RE.findall(text):
            lowered = name.lower()
            if lowered.endswith("_new") or lowered.endswith("_old"):
                continue  # migration scratch tables, not part of the schema
            if lowered not in names:
                names.append(lowered)
    return names


def check_supabase(ctx: "Context") -> CheckResult:
    """Are the Supabase credentials configured, and do the expected tables exist?"""
    key, title = "sor.supabase", "Supabase system of record"
    means = ("Supabase is where the registration is permanently written down — "
             "the tribute row, the verdict, the audit trail. 'No credentials "
             "here' and 'the database is broken' are different problems.")
    try:
        from intake.config import IntakeConfig
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, RECORD, title,
                        f"intake.config will not import ({exc.__class__.__name__}: {exc})",
                        means=means)
    config = IntakeConfig()
    url = (config.supabase_url or "").rstrip("/")
    secret = config.supabase_service_key or ""
    if not url or not secret:
        missing = [name for name, value in
                   (("SUPABASE_URL", url), ("SUPABASE_SERVICE_KEY", secret)) if not value]
        return CheckResult(
            key, RECORD, title, UNKNOWN,
            f"could not check, because the credentials are not configured on this machine "
            f"({', '.join(missing)} unset)",
            means=means, data={"configured": False, "missing_env": missing},
            detail=["This is NOT the same as 'the database is broken' — nothing was contacted.",
                    "Credentials live in .env only, never committed."],
            fix=["If this is the machine that will register T-0002, put SUPABASE_URL and "
                 "SUPABASE_SERVICE_KEY in .env (see docs/runbook.md) and re-run. If registration "
                 "happens elsewhere, run this preflight there instead."],
        )
    tables = expected_tables(ctx.repo_root / "supabase" / "migrations")
    if not tables:
        return _unknown(key, RECORD, title,
                        "no CREATE TABLE statements were found under supabase/migrations, so the "
                        "expected schema is unknown", means=means,
                        data={"configured": True, "host": _host_of(url)})
    headers = {"apikey": secret, "Authorization": f"Bearer {secret}",
               "Accept": "application/json", "Range": "0-0"}
    present, absent, unclear = [], [], []
    for table in tables:
        try:
            status = _http_get_status(f"{url}/rest/v1/{table}?select=*&limit=1", headers)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            return _unknown(key, RECORD, title,
                            f"the Supabase project at {_host_of(url)} is unreachable ({exc})",
                            means=means, data={"configured": True, "host": _host_of(url)},
                            fix=["Check the project is not paused and this machine has network "
                                 "access to it, then re-run."])
        if status in (200, 206):
            present.append(table)
        elif status in (404, 406):
            absent.append(table)
        elif status in (401, 403):
            return CheckResult(key, RECORD, title, STOP,
                               f"Supabase rejected the configured key (HTTP {status})",
                               means=means, data={"configured": True, "host": _host_of(url),
                                                  "http_status": status},
                               fix=["The key in .env is wrong, expired, or for another project. "
                                    "Replace it (service key, never printed anywhere) and re-run."])
        else:
            unclear.append(f"{table} (HTTP {status})")
    data = {"configured": True, "host": _host_of(url), "expected": tables,
            "present": present, "absent": absent, "unclear": unclear}
    if absent:
        return CheckResult(key, RECORD, title, STOP,
                           f"{len(absent)} of {len(tables)} expected tables are missing: "
                           f"{', '.join(absent)}",
                           means=means, data=data,
                           detail=[f"present: {', '.join(present) or 'none'}"],
                           fix=["Apply the versioned migrations (turning-point Lane B1, runbook "
                                "§migrations). Never create these by hand — the migration files "
                                "are the schema of record."])
    if unclear:
        return _unknown(key, RECORD, title,
                        f"some tables answered unexpectedly: {', '.join(unclear)}",
                        means=means, data=data)
    return CheckResult(key, RECORD, title, OK,
                       f"credentials configured and all {len(tables)} expected tables exist",
                       means=means, data=data,
                       detail=[f"host {_host_of(url)}; tables: {', '.join(present)}"])


def _host_of(url: str) -> str:
    match = re.match(r"https?://([^/]+)", url)
    return match.group(1) if match else "(unparseable URL)"


# --- checks: THE TRIBUTE -----------------------------------------------------

def check_manifest_lint(ctx: "Context") -> CheckResult:
    """Does the manifest still pass the intake linter?"""
    key, title = "tribute.lint", "manifest linter"
    means = ("The linter is the intake gate: required fields, valid enums, and "
             "the 'no mechanism, no entry' floor. Intake refuses anything it "
             "rejects.")
    path = ctx.manifest_path
    if not path.is_file():
        return _unknown(key, TRIBUTE, title, f"{_rel(path)} does not exist", means=means,
                        fix=["Point --manifest at the tribute you intend to register."])
    try:
        from tools import lint_manifests
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, TRIBUTE, title,
                        f"tools.lint_manifests will not import ({exc.__class__.__name__}: {exc})",
                        means=means)
    try:
        errors = lint_manifests.lint_file(path)
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, TRIBUTE, title,
                        f"the linter raised on this file ({exc.__class__.__name__}: {exc})",
                        means=means)
    data = {"manifest": _rel(path), "errors": errors}
    if errors:
        return CheckResult(key, TRIBUTE, title, STOP,
                           f"{_rel(path)} fails the linter with {len(errors)} issue(s)",
                           means=means, detail=[f"- {e}" for e in errors], data=data,
                           fix=[f"Fix the manifest and re-run `python tools/lint_manifests.py "
                                f"{_rel(path)}` until it is clean. Intake will reject it "
                                f"otherwise, and a rejected intake still costs nothing — an "
                                f"accepted bad one costs a trial."])
    return CheckResult(key, TRIBUTE, title, OK, f"{_rel(path)} passes the linter",
                       means=means, data=data)


def check_manifest_preregistration(ctx: "Context") -> CheckResult:
    """Kill criteria pre-committed, holdout LOCKED, holdout NOT yet crystallized."""
    key, title = "tribute.prereg", "pre-registration state"
    means = ("Before registration a manifest must already say how it can fail "
             "(kill criteria), must declare its final test data untouched "
             "(holdout LOCKED), and must NOT yet carry holdout dates — those are "
             "stamped by intake at the moment of registration, so a pre-filled "
             "one means this was already registered or hand-edited.")
    path = ctx.manifest_path
    if not path.is_file():
        return _unknown(key, TRIBUTE, title, f"{_rel(path)} does not exist", means=means)
    try:
        from tools import lint_manifests
        frontmatter = lint_manifests.parse_frontmatter(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, TRIBUTE, title,
                        f"the frontmatter could not be parsed ({exc.__class__.__name__}: {exc})",
                        means=means)

    problems: List[str] = []
    detail: List[str] = []

    kill_criteria = frontmatter.get("kill_criteria")
    if not isinstance(kill_criteria, list) or not kill_criteria:
        problems.append("kill_criteria is missing or empty — the tribute has no pre-committed "
                        "way to fail")
    else:
        detail.append(f"kill criteria pre-committed ({len(kill_criteria)}): "
                      + "; ".join(_describe_kill_criterion(c) for c in kill_criteria))

    holdout = frontmatter.get("holdout_period")
    if holdout != "LOCKED":
        problems.append(f"holdout_period is {holdout!r}, not 'LOCKED'")
    else:
        detail.append("holdout_period: LOCKED — the final test data has not been looked at")

    crystallized = [name for name in CRYSTALLIZED_FIELDS if name in frontmatter]
    if crystallized:
        problems.append(f"already carries {', '.join(crystallized)} — the holdout snapshot is "
                        f"written BY intake AT registration, never before it")

    status_value = frontmatter.get("status")
    if status_value != "draft":
        problems.append(f"status is {status_value!r}, not 'draft' — this manifest does not look "
                        f"like an unregistered tribute")
    else:
        detail.append("status: draft — not yet registered")

    trials_at_entry = frontmatter.get("trials_at_entry")
    detail.append(f"trials_at_entry placeholder: {trials_at_entry!r} (intake overwrites this with "
                  f"the live counter)")

    data = {"manifest": _rel(path), "kill_criteria": kill_criteria,
            "holdout_period": holdout, "crystallized_fields": crystallized,
            "status": status_value, "trials_at_entry": trials_at_entry,
            "problems": problems}
    if problems:
        return CheckResult(key, TRIBUTE, title, STOP,
                           f"{len(problems)} pre-registration problem(s) in {_rel(path)}",
                           means=means, detail=[f"- {p}" for p in problems] + detail, data=data,
                           fix=["Do not register until each of these is resolved. A crystallized "
                                "holdout field in particular means STOP and find out who wrote "
                                "it — registration is supposed to be the thing that creates it."])
    return CheckResult(key, TRIBUTE, title, OK,
                       "kill criteria pre-committed, holdout LOCKED, holdout not yet crystallized",
                       means=means, detail=detail, data=data)


_KILL_GLOSS = {
    "dsr_below": "abandon if the multiple-testing-adjusted Sharpe (DSR) falls below",
    "pbo_above": "abandon if the probability the backtest was overfit (PBO) exceeds",
    "live_dd_pct": "abandon on a live drawdown, in percent, of",
}


def _describe_kill_criterion(criterion: Any) -> str:
    """One kill criterion in words a non-quant can read."""
    if isinstance(criterion, dict) and len(criterion) == 1:
        name, value = next(iter(criterion.items()))
        gloss = _KILL_GLOSS.get(str(name))
        if gloss:
            return f"{gloss} {value}"
        return f"{name} = {value}"
    return str(criterion)


# --- checks: THE SAFETY MACHINERY -------------------------------------------

def check_kill_switch(ctx: "Context") -> CheckResult:
    """Is the filesystem kill switch clear or engaged?"""
    key, title = "safety.killswitch", "kill switch"
    means = ("A single file whose presence halts all trading. It is checked "
             "before every order, and only a human removing the file clears it.")
    try:
        from village.killswitch import DEFAULT_KILL_SWITCH_PATH, KillSwitch
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, SAFETY, title,
                        f"village.killswitch will not import ({exc.__class__.__name__}: {exc})",
                        means=means)
    path = ctx.repo_root / DEFAULT_KILL_SWITCH_PATH
    state = KillSwitch(path).state()
    data = {"path": str(path), "engaged": state.engaged, "reason": state.reason}
    if not state.engaged:
        return CheckResult(key, SAFETY, title, OK, f"clear (no {DEFAULT_KILL_SWITCH_PATH} file)",
                           means=means, data=data)
    detail = [state.reason or "engaged"]
    if state.note:
        detail.append(f"note left in the file: {state.note.splitlines()[0][:200]}")
    return CheckResult(
        key, SAFETY, title, WARN, f"ENGAGED at {path}", means=means, detail=detail, data=data,
        fix=["Registration and the gauntlet place no orders, so this does not by itself block "
             "trial #1 — but somebody or something halted trading. Find out why before "
             "proceeding, and do not clear it to make this line green."],
    )


_PYTEST_SUMMARY_RE = re.compile(r"\d+\s+(passed|failed|error|skipped|deselected)")


def _pytest_summary_line(output: Optional[str]) -> str:
    """pytest's own counts line ('41 passed in 95.71s'), not its progress dots."""
    lines = [line.strip() for line in (output or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if _PYTEST_SUMMARY_RE.search(line):
            return line.strip("= ")
    return lines[-1] if lines else ""


def check_lookahead_suite(ctx: "Context") -> CheckResult:
    """Does the lookahead audit suite pass on this working tree?"""
    key, title = "safety.lookahead", "lookahead audit suite"
    means = ("These tests try to catch the backtest using information it could "
             "not have had at the time — the single most common way a strategy "
             "looks profitable and is not.")
    if ctx.skip_tests:
        return _unknown(key, SAFETY, title, "it was skipped with --skip-tests", means=means,
                        fix=["Re-run without --skip-tests before registering. This suite is the "
                             "one that must never be assumed."])
    if not (ctx.repo_root / "tests" / "lookahead").is_dir():
        return _unknown(key, SAFETY, title, "tests/lookahead does not exist in this tree",
                        means=means)
    try:
        code, out, err = _run_readonly((sys.executable,) + _PYTEST_ARGV, timeout=1800.0)
    except subprocess.TimeoutExpired:
        return _unknown(key, SAFETY, title, "the suite did not finish within 30 minutes",
                        means=means,
                        fix=["Run `python -m pytest tests/lookahead -q` by hand and watch where "
                             "it stalls."])
    except (OSError, subprocess.SubprocessError, NotReadOnly) as exc:
        return _unknown(key, SAFETY, title,
                        f"pytest could not be started ({exc.__class__.__name__}: {exc})",
                        means=means)
    summary = _pytest_summary_line(out) or _pytest_summary_line(err) or "(no output)"
    data = {"exit_code": code, "summary": summary}
    if code == 0:
        return CheckResult(key, SAFETY, title, OK, f"passes ({summary})", means=means, data=data)
    return CheckResult(key, SAFETY, title, STOP, f"FAILS ({summary})", means=means, data=data,
                       fix=["Do not register. Run `python -m pytest tests/lookahead -q` and fix "
                            "the code — never weaken a failing lookahead test to make it pass "
                            "(CLAUDE.md invariant)."])


def check_repo_state(ctx: "Context") -> CheckResult:
    """Which commit is this, and is the working tree clean?"""
    key, title = "safety.repo", "repository state"
    means = ("Every trial records the commit it ran from. If the working tree "
             "has uncommitted edits, that recorded commit does not describe "
             "what actually ran, and the run is not reproducible.")
    try:
        _, head, _ = _run_readonly(("git", "rev-parse", "HEAD"), timeout=15.0)
        _, branch, _ = _run_readonly(("git", "rev-parse", "--abbrev-ref", "HEAD"), timeout=15.0)
        _, dirty, _ = _run_readonly(("git", "status", "--porcelain"), timeout=30.0)
    except (OSError, subprocess.SubprocessError) as exc:
        return _unknown(key, SAFETY, title, f"git would not run here ({exc.__class__.__name__})",
                        means=means)
    changed = [line for line in dirty.splitlines() if line.strip()]
    data = {"head": head.strip(), "branch": branch.strip(), "dirty_files": len(changed)}
    label = f"{head.strip()[:12]} on {branch.strip()}"
    if not changed:
        return CheckResult(key, SAFETY, title, OK, f"clean tree at {label}", means=means, data=data)
    return CheckResult(key, SAFETY, title, WARN,
                       f"{len(changed)} uncommitted change(s) at {label}",
                       means=means, data=data,
                       detail=[f"  {line}" for line in changed[:10]]
                       + (["  ..."] if len(changed) > 10 else []),
                       fix=["Commit or stash before registering, so the commit recorded against "
                            "trial #1 is the code that actually ran."])


# --- checks: THE COST MODEL --------------------------------------------------

_FRONTMATTER_VERDICT_RE = re.compile(r"^verdict_([a-z]+):\s*(.+?)\s*$", re.MULTILINE)


def read_fillsim_verdicts(report_path: Path) -> Dict[str, str]:
    """Per-symbol fill-simulation verdicts from the Track AY report frontmatter."""
    if not report_path.is_file():
        return {}
    try:
        text = report_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    head = text.split("\n---", 1)[0] if text.startswith("---") else text[:2000]
    verdicts = {}
    for symbol, verdict in _FRONTMATTER_VERDICT_RE.findall(head):
        verdicts[f"{symbol.upper()}-USD"] = verdict.strip().strip('"').upper()
    return verdicts


def classify_spreads(
    shipping: Dict[str, Any],
    guesses: Dict[str, Dict[str, float]],
    verdicts: Dict[str, str],
) -> "List[Dict[str, Any]]":
    """Per symbol: is the shipping spread a guess or a measurement, and is that
    measurement backed by a VALIDATED fill simulation (RULES Amendment 5)?"""
    rows: List[Dict[str, Any]] = []
    for symbol in sorted(shipping):
        params = shipping[symbol]
        median = float(getattr(params, "spread_bps_median"))
        std = float(getattr(params, "spread_bps_std"))
        guess = guesses.get(symbol)
        if guess is None:
            origin = "unknown"
        elif (median == float(guess["spread_bps_median"])
              and std == float(guess["spread_bps_std"])):
            origin = "guess"
        else:
            origin = "measured"
        verdict = verdicts.get(symbol, "")
        rows.append({
            "symbol": symbol, "spread_bps_median": median, "spread_bps_std": std,
            "origin": origin, "fillsim_verdict": verdict or "unknown",
            "unvalidated_measurement": bool(origin == "measured" and verdict != "VALIDATED"),
        })
    return rows


def check_cost_model(ctx: "Context") -> CheckResult:
    """Which spread parameters ship, and is any of them an unvalidated measurement?"""
    key, title = "costs.spreads", "shipping spread parameters"
    means = ("The spread is what it costs to trade — the gap between buying and "
             "selling price. Too small a number makes every backtest look "
             "better than reality. RULES Amendment 5 says a MEASURED spread may "
             "only ship for a symbol whose fill simulation has been VALIDATED "
             "against real trades.")
    try:
        from costs.aggregate import DEFAULT_ASSET_PARAMS
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, COSTS, title,
                        f"costs.aggregate will not import ({exc.__class__.__name__}: {exc})",
                        means=means)
    try:
        from costs.calibration_report import _ORIGINAL_GUESS as GUESSES
    except Exception as exc:  # noqa: BLE001
        return _unknown(key, COSTS, title,
                        f"the pre-registered guess table could not be read, so a shipping value "
                        f"cannot be classified as guess vs measurement "
                        f"({exc.__class__.__name__}: {exc})", means=means)
    report_path = ctx.repo_root / "tests" / "fillsim_validation" / "REPORT.md"
    verdicts = read_fillsim_verdicts(report_path)
    rows = classify_spreads(dict(DEFAULT_ASSET_PARAMS), dict(GUESSES), verdicts)
    detail = []
    for row in rows:
        origin = {"guess": "pre-registered GUESS", "measured": "MEASURED",
                  "unknown": "origin UNKNOWN"}[row["origin"]]
        detail.append(f"  {row['symbol']:<9} spread {row['spread_bps_median']:.4f} / "
                      f"{row['spread_bps_std']:.4f} bps   {origin:<20} "
                      f"fill-sim: {row['fillsim_verdict']}")
    data = {"symbols": rows, "verdict_source": _rel(report_path) if verdicts else None}
    if not verdicts:
        unknown = _unknown(key, COSTS, title,
                           f"the fill-simulation verdicts could not be read from "
                           f"{_rel(report_path)}, so no shipping measurement can be confirmed "
                           f"validated", means=means)
        unknown.detail = detail
        unknown.data = data
        return unknown
    offenders = [row for row in rows if row["unvalidated_measurement"]]
    if offenders:
        names = ", ".join(row["symbol"] for row in offenders)
        return CheckResult(key, COSTS, title, STOP,
                           f"{names} ship a MEASURED spread the fill simulation has not "
                           f"validated — RULES Amendment 5 forbids this",
                           means=means, detail=detail, data=data,
                           fix=["Revert those symbols to their pre-registered guesses, or do not "
                                "run until the fill-sim harness scores them VALIDATED. A "
                                "too-cheap spread flatters the result, which is the direction "
                                "the RULES exist to block."])
    guessed = [row["symbol"] for row in rows if row["origin"] == "guess"]
    unvalidated = [row["symbol"] for row in rows if row["fillsim_verdict"] != "VALIDATED"]
    extra = []
    if guessed:
        extra.append(f"{', '.join(guessed)} ship conservative pre-registered guesses (Amendment 5 "
                     f"reverted the contested measurements, D-117) — costs there are deliberately "
                     f"pessimistic, not measured")
    if unvalidated:
        extra.append(f"the fill simulator is NOT validated on {', '.join(unvalidated)}: on the "
                     f"as-shipped book it fills better than reality (+4.7 bps BTC-USD, +4.4 bps "
                     f"ETH-USD, D-114), so results on those symbols read optimistic")
    return CheckResult(key, COSTS, title, OK if not unvalidated else WARN,
                       "the shipping cost regime is Amendment-5 compliant"
                       + (f", but {len(unvalidated)} symbol(s) rest on an unvalidated fill "
                          f"simulation" if unvalidated else ""),
                       means=means, detail=detail + extra, data=data,
                       fix=["Nothing blocking. Know which regime the run used before reading its "
                            "numbers."] if unvalidated else [])


# --- the runner --------------------------------------------------------------

@dataclass
class Context:
    repo_root: Path
    now: dt.datetime
    manifest_path: Path
    qc_dir: Path
    skip_tests: bool = False


#: (function, required). ``required`` means: if this cannot be checked, the
#: machine cannot be certified ready — an unknown here forces NOT READY.
CHECKS: "Tuple[Tuple[Callable[[Context], CheckResult], bool], ...]" = (
    (check_recorder, True),
    (check_zero_gap_window, True),
    (check_qc_latest, True),
    (check_trial_counter, True),
    (check_supabase, True),
    (check_manifest_lint, True),
    (check_manifest_preregistration, True),
    (check_kill_switch, False),
    (check_lookahead_suite, True),
    (check_repo_state, False),
    (check_cost_model, True),
)


def run_checks(ctx: Context, checks=CHECKS) -> "List[Tuple[CheckResult, bool]]":
    """Run every check, independently. A crashing check becomes an unknown.

    No check can blank another: one unreachable service must never hide nine
    passing checks, and a bug in one of these functions must not take the whole
    preflight down.
    """
    results: List[Tuple[CheckResult, bool]] = []
    for fn, required in checks:
        try:
            results.append((fn(ctx), required))
        except Exception as exc:  # noqa: BLE001 - a check that dies is an unknown, not a pass
            results.append((
                _unknown(getattr(fn, "__name__", "check"), "UNGROUPED",
                         getattr(fn, "__name__", "check"),
                         f"the check itself raised {exc.__class__.__name__}: {exc}",
                         means="This is a bug in the preflight, not necessarily a problem with "
                               "the machine — but it means this question is unanswered.",
                         fix=[f"Report the traceback: {traceback.format_exc().splitlines()[-1]}"]),
                required,
            ))
    return results


def verdict_for(results: "Sequence[Tuple[CheckResult, bool]]") -> "Tuple[str, List[str]]":
    """The one-line verdict, plus the reasons behind it.

    Rules, in order: any blocker → NOT READY. Any load-bearing question that
    could not be answered → NOT READY (it cannot be certified; that is not the
    same as failure, and the reason line says so). Otherwise caveats, or READY.
    """
    reasons: List[str] = []
    blocked = [r for r, _ in results if r.status == STOP]
    unknown_required = [r for r, required in results if r.status == UNKNOWN and required]
    unknown_optional = [r for r, required in results if r.status == UNKNOWN and not required]
    warned = [r for r, _ in results if r.status == WARN]
    if blocked:
        reasons.append(f"{len(blocked)} check(s) block: " + ", ".join(r.title for r in blocked))
    if unknown_required:
        reasons.append(f"{len(unknown_required)} load-bearing check(s) could not run: "
                       + ", ".join(r.title for r in unknown_required))
    if unknown_optional:
        reasons.append(f"{len(unknown_optional)} other check(s) could not run: "
                       + ", ".join(r.title for r in unknown_optional))
    if warned:
        reasons.append(f"{len(warned)} caveat(s): " + ", ".join(r.title for r in warned))
    if blocked or unknown_required:
        return VERDICT_NOT_READY, reasons
    if warned or unknown_optional:
        return VERDICT_CAVEATS, reasons
    return VERDICT_READY, reasons


# --- rendering ---------------------------------------------------------------

def _rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT))
    except (ValueError, OSError):
        return str(path)


def _wrap(text: str, width: int = 88, indent: str = "        ") -> List[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) + len(indent) > width and current:
            lines.append(indent + current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(indent + current)
    return lines


def render_text(ctx: Context, results: "Sequence[Tuple[CheckResult, bool]]",
                verdict: str, reasons: Sequence[str]) -> str:
    counts = {status: len([r for r, _ in results if r.status == status])
              for status in (OK, WARN, STOP, UNKNOWN)}
    out: List[str] = []
    out.append("=" * 88)
    out.append("PREFLIGHT — registering a tribute and spending trial #1")
    out.append("Read-only: this reads, and does nothing else. It registers nothing, writes")
    out.append("nothing, restarts nothing. Safe to run mid-clock.")
    out.append("=" * 88)
    out.append(f"host {socket.gethostname()}   repo {ctx.repo_root}")
    out.append(f"utc  {ctx.now:%Y-%m-%d %H:%M:%S}   tribute {_rel(ctx.manifest_path)}")
    out.append("")
    out.append(f"VERDICT: {verdict}")
    out.append(f"  {counts[OK]} passed · {counts[WARN]} caveat(s) · {counts[STOP]} blocking · "
               f"{counts[UNKNOWN]} could not be checked")
    for reason in reasons:
        out.extend(_wrap(reason, indent="  "))
    if counts[UNKNOWN]:
        out.append("  A 'could not check' is NOT a pass. Where you see [ ?? ], nothing was")
        out.append("  verified — the question is simply unanswered on this machine.")
    out.append("")

    last_group = None
    for result, _ in results:
        if result.group != last_group:
            if last_group is not None:
                out.append("")
            out.append(result.group)
            last_group = result.group
        prefix = f"  {_BADGE[result.status]} {result.title:<26} "
        headline = _wrap(result.headline, indent=" " * len(prefix))
        out.append(prefix + headline[0].strip())
        out.extend(headline[1:])
        for line in result.detail:
            if line.startswith("  "):        # pre-aligned table row: leave it alone
                out.append(f"      {line}")
            else:
                out.extend(_wrap(line))
        if result.status != OK and result.means:
            out.extend(_wrap(f"what this is: {result.means}"))
    out.append("")

    actionable = [r for r, _ in results if r.status != OK and r.fix]
    if actionable:
        out.append("-" * 88)
        out.append("WHAT TO DO ABOUT IT")
        out.append("-" * 88)
        for i, result in enumerate(actionable, start=1):
            numbered = _wrap(f"{result.title} — {result.headline}", indent="   ")
            out.append(f"{i}. " + numbered[0].strip())
            out.extend(numbered[1:])
            for line in result.fix:
                out.extend(_wrap(line, indent="   "))
            out.append("")
    if verdict == VERDICT_READY:
        out.append("Everything checkable checks out. Registering spends trial #1 and cannot be")
        out.append("undone; the counter never goes back down.")
    return "\n".join(out)


def render_json(ctx: Context, results: "Sequence[Tuple[CheckResult, bool]]",
                verdict: str, reasons: Sequence[str]) -> str:
    payload = {
        "tool": "preflight_first_trial",
        "schema_version": 1,
        "generated_at": ctx.now.isoformat(),
        "host": socket.gethostname(),
        "repo_root": str(ctx.repo_root),
        "manifest": _rel(ctx.manifest_path),
        "verdict": verdict,
        "reasons": list(reasons),
        "counts": {status: len([r for r, _ in results if r.status == status])
                   for status in (OK, WARN, STOP, UNKNOWN)},
        "checks": [dict(r.as_dict(), required=required) for r, required in results],
    }
    return json.dumps(payload, indent=2, sort_keys=False, default=str)


# --- entry point -------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only preflight before registering a tribute and spending trial #1.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="machine-readable output instead of human text")
    parser.add_argument("--skip-tests", action="store_true",
                        help="skip the lookahead audit suite (~90s); it then reports as "
                             "'could not check', never as a pass")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST,
                        help=f"tribute manifest to inspect (default: {DEFAULT_MANIFEST})")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    manifest = Path(args.manifest)
    if not manifest.is_absolute():
        manifest = REPO_ROOT / manifest
    ctx = Context(
        repo_root=REPO_ROOT,
        now=dt.datetime.now(tz=dt.timezone.utc),
        manifest_path=manifest,
        qc_dir=QC_REPORT_DIR,
        skip_tests=args.skip_tests,
    )
    results = run_checks(ctx)
    verdict, reasons = verdict_for(results)
    render = render_json if args.as_json else render_text
    print(render(ctx, results, verdict, reasons))
    return _EXIT_CODE[verdict]


if __name__ == "__main__":
    raise SystemExit(main())
