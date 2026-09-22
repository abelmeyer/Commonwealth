"""Run every builder, derive the map and the index, write ``data/capitol/``.

The order is fixed and meaningful: the source-fed snapshots first, then
``arena_map`` (derived from them), then ``meta`` (the index over all of them,
including itself). Nothing is written until every snapshot has been built, so a
builder that raises leaves the previous export intact rather than a half-written
directory the site would happily render as the truth.

One export = one ``generated_at_utc``, stamped identically into every file. The
site can therefore compare a file's stamp against ``meta.json``'s and detect a
partially-updated directory, which is otherwise invisible.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from capitol.export.arena_map import build_arena_map
from capitol.export import remote
from capitol.export.envelope import STATUS_LIVE, Snapshot, write_snapshot
from capitol.export.provenance import build_provenance, parse_utc, utc_now_iso
from capitol.export.alerts import build_alerts
from capitol.export.snapshots import BUILDERS, ExportContext

#: Bumped when the envelope or the file set changes shape. The site pins this;
#: a mismatch is a loud banner, never a silent mis-render.
EXPORTER_VERSION = "1.0.0"

#: Every file this exporter writes (CONTRACT §"The files"), CLI report order.
SNAPSHOT_NAMES: "Tuple[str, ...]" = (
    "cornucopia",
    "recorder",
    "tributes",
    "verdicts",
    "factors",
    "dsr",
    "trials",
    "calibration",
    "fillsim",
    "safeguards",
    "spend",
    "registry",
    "datasets",
    "observatory",
    "arena_map",
    "alerts",
    "meta",
)

DEFAULT_OUT_DIR = "data/capitol"

#: SPEC §18 Phase 0 acceptance: 72h of continuous clean recording on the
#: primary node (v1.5 amendment, D-053).
CONTINUITY_HOURS = 72


@dataclass(frozen=True)
class ExportResult:
    """What one export produced — the CLI's and the tests' shared return value."""

    out_dir: "Path"
    snapshots: "Tuple[Snapshot, ...]"
    paths: "Tuple[Path, ...]"
    generated_at_utc: str
    #: What happened with ``--recorder-url``: ``None`` when it was not given,
    #: else one human line (adopted, or why the local view stands).
    remote_note: "Optional[str]" = None

    def by_name(self) -> "dict":
        return {snapshot.name: snapshot for snapshot in self.snapshots}

    def status_counts(self) -> "dict":
        counts: "dict" = {}
        for snapshot in self.snapshots:
            counts[snapshot.status] = counts.get(snapshot.status, 0) + 1
        return counts


def continuity_clock(cornucopia: "Optional[Snapshot]") -> "dict":
    """The 72h continuity clock, derived from the nightly QC record.

    Counts the run of consecutive clean reports ending at the most recent one —
    the same thing SPEC §18's acceptance criterion counts, read off the audit
    that produced it rather than asserted by hand.

    Returns ``{}`` when the QC record cannot be read. Emphatically NOT
    ``{"accepted": false}``: "we cannot see the recorder" and "the recorder has
    not managed 72 clean hours" are different facts, and the second one is a
    finding while the first is a missing input. CONTRACT rule 5 — omit the key,
    let the site render an em dash.
    """
    if cornucopia is None or cornucopia.status != STATUS_LIVE:
        return {}
    reports = list((cornucopia.data or {}).get("recent_reports") or [])
    if not reports:
        return {}
    streak: "list" = []
    for report in reversed(reports):
        if not report.get("ok"):
            break
        streak.append(report)
    if not streak:
        return {"accepted": False, "elapsed_hours": 0}
    started = parse_utc(streak[-1].get("date"))
    latest = parse_utc(streak[0].get("date"))
    if started is None or latest is None:
        return {}
    elapsed = int((latest - started).total_seconds() // 3600) + 24
    clock = {
        "started_utc": utc_now_iso(started),
        "completes_utc": utc_now_iso(started + timedelta(hours=CONTINUITY_HOURS)),
        "elapsed_hours": elapsed,
        "accepted": elapsed >= CONTINUITY_HOURS,
    }
    return clock


def build_meta(snapshots: "Tuple[Snapshot, ...]", clock: "Mapping[str, Any]") -> Snapshot:
    """``meta.json`` — the index, and the only file that describes the export itself.

    Always ``live``: it states facts about this run, never about a source that
    might be unreachable. Its ``files`` list is how the site knows which
    snapshots exist and, critically, which came back unavailable — so a page can
    say "the Gauntlet cannot be read right now" instead of rendering an empty
    stage and letting the reader infer that nothing happened.
    """
    entries = []
    for snapshot in snapshots:
        entry: "dict" = {"name": snapshot.name, "status": snapshot.status}
        rows = snapshot.row_count
        # CONTRACT rule 5: omit rather than write 0. An unreadable file has no
        # row count, and 0 would be indistinguishable from a source read and
        # found genuinely empty.
        if rows is not None:
            entry["rows"] = rows
        if snapshot.note:
            entry["note"] = snapshot.note
        entries.append(entry)
    # The index lists itself: without this row a site enumerating ``files``
    # finds nine of the ten files on disk and cannot tell a snapshot that is
    # missing from one the index simply never mentions.
    entries.append({"name": "meta", "status": STATUS_LIVE, "rows": len(snapshots) + 1})

    data = {"files": sorted(entries, key=lambda e: e["name"]), "clock": dict(clock)}
    return Snapshot(
        name="meta",
        status=STATUS_LIVE,
        source=f"this export (capitol.export {EXPORTER_VERSION})",
        data=data,
    )


def export_all(
    repo_root: "Path",
    out_dir: "Path",
    *,
    offline: bool = False,
    now: "Optional[datetime]" = None,
    context: "Optional[ExportContext]" = None,
    recorder_url: "Optional[str]" = None,
    fetcher: "Optional[remote.Fetcher]" = None,
) -> ExportResult:
    """Build and write every snapshot. Never raises on an unreadable source.

    A source that cannot be read becomes ``status: "unavailable"`` inside a file
    that is still written (CONTRACT rule 4) — the honest-empty rule is a promise
    about the *directory*, not just about individual files, so a view whose data
    is missing finds a file explaining itself rather than a 404 it has to guess
    about.

    With ``recorder_url`` the recorder node's own ``recorder.json`` and
    ``cornucopia.json`` are fetched and adopted in place of this machine's
    view (D-149); if that fails, the local snapshots stand and say so.
    """
    ctx = context or ExportContext(repo_root=repo_root, offline=offline)
    provenance = build_provenance(ctx.repo_root, now=now).to_object()
    generated_at_utc = str(provenance["generated_at_utc"])

    built = [builder(ctx) for builder in BUILDERS]
    remote_note = None
    if recorder_url:
        built, remote_note = _adopt_remote(built, recorder_url, fetcher)
    by_name = {snapshot.name: snapshot for snapshot in built}
    built.append(build_arena_map(by_name, generated_at_utc))
    built.append(build_alerts(by_name, generated_at_utc))
    built.append(build_meta(tuple(built), continuity_clock(by_name.get("cornucopia"))))
    snapshots = tuple(built)

    paths = tuple(write_snapshot(out_dir, snapshot, provenance) for snapshot in snapshots)
    return ExportResult(
        out_dir=out_dir,
        snapshots=snapshots,
        paths=paths,
        generated_at_utc=generated_at_utc,
        remote_note=remote_note,
    )


def _adopt_remote(
    built: "list", recorder_url: str, fetcher: "Optional[remote.Fetcher]"
) -> "Tuple[list, str]":
    """Replace the recorder-node files with the droplet's own, or annotate the local ones."""
    try:
        documents = remote.fetch_snapshots(recorder_url, fetcher=fetcher)
    except remote.RemoteUnavailable as exc:
        reason = str(exc)
        swapped = [
            remote.fall_back(snapshot, reason) if snapshot.name in remote.REMOTE_NAMES else snapshot
            for snapshot in built
        ]
        return swapped, f"recorder node not adopted — {reason}"
    swapped = [
        remote.adopt(snapshot, documents[snapshot.name]) if snapshot.name in documents else snapshot
        for snapshot in built
    ]
    return swapped, "recorder node adopted: " + ", ".join(f"{n}.json" for n in remote.REMOTE_NAMES)
