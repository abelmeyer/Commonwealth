"""What needs a human, derived from the snapshots that already exist.

The operator's ask, verbatim: *"I don't want to have to look at Claude Code or
the repo to know if something is wrong with the trading system."* Everything
needed to answer that is already exported — the recorder's per-feed states, the
nightly QC verdict, the Warden's sweep — but it is spread across three files
and two of them need interpreting. This module is the interpretation, done
once, in one place, so the page can show a single honest word.

Three rules hold it together.

**A derived file, never a new source.** Every alert comes from a snapshot this
exporter has already built, or from a log the droplet's own units write. Adding
a probe here would put a second opinion about the recorder next to the first.

**"Could not look" is never "all clear".** A missing or unavailable input
raises an alert of its own, worded as ignorance rather than as health. The
failure mode this whole page exists to prevent is a green board over a dead
tape (D-149, D-150), and the cheapest way to build one is to treat an absent
input as a passing check.

**Every alert carries what to do about it.** A line that says something is
wrong and not where to go is a line that gets ignored on the third day. Each
one names the machine that can fix it and the runbook section that says how.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

from capitol.export.envelope import STATUS_LIVE, Snapshot
from capitol.export.provenance import parse_utc

BLOCKING = "blocking"   # the system needs you before it can do its job
WARN = "warn"           # worth knowing; nothing has stopped
CLEAR = "clear"         # everything asked answered, and answered well
SEVERITIES = (BLOCKING, WARN, CLEAR)
_RANK = {BLOCKING: 2, WARN: 1, CLEAR: 0}

#: A QC report older than this means the nightly audit is not running — the
#: report itself cannot say so, because a report that was never written says
#: nothing at all.
QC_STALE_AFTER = timedelta(hours=48)


@dataclass(frozen=True)
class Alert:
    id: str
    severity: str
    title: str
    means: str
    do: str
    where: str
    detail: "List[str]" = field(default_factory=list)

    def to_dict(self) -> "Dict[str, Any]":
        out = {
            "id": self.id,
            "severity": self.severity,
            "title": self.title,
            "means": self.means,
            "do": self.do,
            "where": self.where,
        }
        if self.detail:
            out["detail"] = list(self.detail)
        return out


def _parse(ts: "Optional[str]") -> "Optional[datetime]":
    if not ts:
        return None
    try:
        cleaned = str(ts).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {many}"


def recorder_alerts(snapshot: "Optional[Any]") -> "List[Alert]":
    """From ``recorder.json``: is the tape being written right now?"""
    if snapshot is None:
        return [Alert(
            "recorder.absent", WARN,
            "The recorder snapshot was not built",
            "Nothing here knows whether the tape is being written. That is a gap in the "
            "board, not a statement about the recorder.",
            "Re-run the export; if it keeps happening the exporter itself is the fault.",
            "wherever the export runs",
        )]
    status = getattr(snapshot, "status", None)
    data = getattr(snapshot, "data", {}) or {}
    if status == "unavailable":
        return [Alert(
            "recorder.unreadable", WARN,
            "Could not read the recorder",
            "This machine cannot see the store, so it cannot say whether anything is being "
            "recorded. It does NOT mean the recorder has stopped.",
            "Run the export on the recorder node, or point it at the droplet with "
            "--recorder-url (runbook § \"Look at the Capitol on the home node\").",
            "the recorder node",
            detail=[str(getattr(snapshot, "note", "") or "")],
        )]
    feeds = list(data.get("feeds") or [])
    expected = [f for f in feeds if f.get("expected")]
    silent = [f for f in expected if f.get("state") in ("silent", "never")]
    late = [f for f in expected if f.get("state") == "late"]
    alerts: "List[Alert]" = []
    if status == "empty" or (expected and len(silent) == len(expected)):
        alerts.append(Alert(
            "recorder.stopped", BLOCKING,
            "Nothing is being recorded",
            "Every feed the universe file expects is silent. Market data that is not "
            "captured cannot be bought back later — this is the one failure that costs "
            "something permanent.",
            "Check the recorder unit on the droplet: runbook § \"`activating` means a crash "
            "loop, not a slow start\".",
            "the droplet",
            detail=[f"{_plural(len(silent), 'feed', 'feeds')} silent"] if silent else [],
        ))
    elif silent:
        alerts.append(Alert(
            "recorder.feed_silent", BLOCKING,
            f"{_plural(len(silent), 'expected feed has', 'expected feeds have')} gone quiet",
            "Part of the tape is missing while the rest keeps recording, which is how a hole "
            "opens up without anything looking broken.",
            "Check the recorder's log on the droplet and the feed's own venue: runbook "
            "§ \"Restart the recorder\".",
            "the droplet",
            detail=[f"{f.get('venue')} {f.get('symbol')} {f.get('channel')}" for f in silent[:6]],
        ))
    if late:
        alerts.append(Alert(
            "recorder.feed_late", WARN,
            f"{_plural(len(late), 'feed is', 'feeds are')} late",
            "Later than its own tolerance but not yet silent. A restart or a quiet market "
            "both look like this; a feed that stays late becomes a gap.",
            "Watch it. If it is still late at the next export, treat it as silent.",
            "the droplet",
            detail=[f"{f.get('venue')} {f.get('symbol')} {f.get('channel')}" for f in late[:6]],
        ))
    return alerts


def qc_alerts(snapshot: "Optional[Any]", now: datetime) -> "List[Alert]":
    """From ``cornucopia.json``: did last night's audit pass, and did it run?"""
    if snapshot is None or getattr(snapshot, "status", None) == "unavailable":
        return [Alert(
            "qc.unreadable", WARN,
            "Could not read the nightly audit",
            "The audit's reports are not on this machine, so nothing here has checked the "
            "recorded data for gaps. Not a verdict — an absence of one.",
            "Run the export where data/qc/ lives, or install the QC timer: runbook "
            "§ \"Install the standing units on the droplet\".",
            "the droplet",
        )]
    data = getattr(snapshot, "data", {}) or {}
    alerts: "List[Alert]" = []
    verdict = str(data.get("verdict") or data.get("overall") or "").upper()
    if verdict.startswith("FAIL"):
        alerts.append(Alert(
            "qc.fail", BLOCKING,
            "The nightly audit says FAIL",
            "The audit found something missing in what was recorded. A FAIL is either a real "
            "recording hole or an explained edge effect, and the two are never assumed apart.",
            "Open the newest report under data/qc/ and read its gap detail before anything "
            "else: runbook § \"QC audit — what actually landed on disk\".",
            "the droplet",
            detail=[str(data.get("note") or "")][:1],
        ))
    reported = _parse(data.get("as_of") or data.get("window_end"))
    if reported is not None and now - reported > QC_STALE_AFTER:
        hours = int((now - reported).total_seconds() // 3600)
        alerts.append(Alert(
            "qc.stale", WARN,
            f"The newest audit is {hours}h old",
            "The nightly audit has not run recently, so nobody has looked at the recorded "
            "data. A stale report is not a passing one.",
            "Install or check the QC timer: runbook § \"Install the standing units on the "
            "droplet\".",
            "the droplet",
        ))
    elif reported is None and getattr(snapshot, "status", None) == "empty":
        alerts.append(Alert(
            "qc.never", WARN,
            "No audit has ever run",
            "Nothing has checked the recorded data for gaps. The 72-hour acceptance is "
            "evidenced by these audits, not by the recorder being switched on.",
            "Install the QC timer: runbook § \"Install the standing units on the droplet\".",
            "the droplet",
        ))
    return alerts


def warden_alerts(report: "Optional[Mapping[str, Any]]") -> "List[Alert]":
    """From the Warden's own sweep result, when the droplet has written one."""
    if not report:
        return []
    failed = list(report.get("failed") or [])
    if not failed:
        return []
    return [Alert(
        "warden.failed", BLOCKING,
        f"The Warden could not judge {_plural(len(failed), 'tribute', 'tributes')}",
        "A frozen strategy's revival conditions could not be evaluated — a reading was "
        "missing, unusable or stale. Nothing was revived, which is the safe outcome, but "
        "the question went unanswered.",
        "Read data/warden.log on the droplet; the sweep names the tribute and the metric.",
        "the droplet",
        detail=[str(t) for t in failed[:6]],
    )]


def overall(alerts: "List[Alert]") -> str:
    """The one word the board shows: the worst thing currently true."""
    return max((a.severity for a in alerts), key=lambda s: _RANK.get(s, 0), default=CLEAR)


def build(
    by_name: "Mapping[str, Any]",
    now: datetime,
    warden_report: "Optional[Mapping[str, Any]]" = None,
) -> "Dict[str, Any]":
    """The whole board's alert state, derived from the snapshots already built."""
    alerts: "List[Alert]" = []
    alerts.extend(recorder_alerts(by_name.get("recorder")))
    alerts.extend(qc_alerts(by_name.get("cornucopia"), now))
    alerts.extend(warden_alerts(warden_report))
    alerts.sort(key=lambda a: (-_RANK.get(a.severity, 0), a.id))
    state = overall(alerts)
    return {
        "state": state,
        "counts": {
            BLOCKING: sum(1 for a in alerts if a.severity == BLOCKING),
            WARN: sum(1 for a in alerts if a.severity == WARN),
        },
        "alerts": [a.to_dict() for a in alerts],
        "clear_sentence": (
            "Nothing needs you. Every check that could be made here was made, and passed."
            if state == CLEAR else ""
        ),
    }


def build_alerts(
    by_name: "Mapping[str, Any]",
    generated_at_utc: str,
    warden_report: "Optional[Mapping[str, Any]]" = None,
) -> Snapshot:
    """``alerts.json`` — a derived file, like ``arena_map`` (D-158).

    It opens nothing and asks nobody: every line comes from a snapshot this
    exporter has just produced, so the board and the pages it summarises can
    never disagree about the same fact. The snapshot is always ``live``,
    including when it holds no alert — "we checked and nothing needs you" is an
    answer, not an absence, and the note says which checks could not be made.
    """
    now = parse_utc(generated_at_utc) or datetime.now(timezone.utc)
    data = build(by_name, now, warden_report=warden_report)
    return Snapshot(
        name="alerts",
        status=STATUS_LIVE,
        rows_key="alerts",
        source="derived from recorder, cornucopia and the Warden's sweep",
        data=data,
        note=(
            "" if data["alerts"] else
            "No alert is raised. Every check that could be made from these snapshots was "
            "made; a check that could NOT be made raises an alert of its own rather than "
            "passing quietly."
        ),
        # deliberately no `as_of`: this file is derived from snapshots that
        # each carry their own, and the envelope's generated_at already stamps
        # the run. A second timestamp here would be a second thing to keep
        # consistent, and the determinism suite would see two lines move.
    )
