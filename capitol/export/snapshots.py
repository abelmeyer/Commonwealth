"""The snapshot builders — one per file in ``capitol/CONTRACT.md`` §"The files".

Each builder answers one question ("what do the committed manifests say?",
"what does the Ledger cost?") and returns a
:class:`~capitol.export.envelope.Snapshot` whose ``status`` answers a prior
question: *could we look at all?*

Two families of source, and the difference is the whole design:

* **File- and git-fed** — tributes, calibration, fill-sim, safeguards, spend,
  cornucopia. Committed artifacts or local report directories. Most are alive
  today with real content and no credentials, which is why the Capitol has
  something to show before the first verdict exists.
* **Supabase-fed** — verdicts, trials. These need credentials no machine has
  today. They export ``unavailable`` with a note naming what would make them
  live, and — enforced by the envelope — carrying no measurement at all. The
  trial counter is the case that matters: SPEC §3 makes it sacred, every
  deflated statistic is deflated by it, and "we could not read the mirror"
  rendered as ``global_n: 0`` would understate the multiple-testing burden of
  the entire tournament.

Nothing here computes an age or a "days since". Snapshots carry timestamps; the
site does that arithmetic at render time (see ``provenance.py``).
"""
from __future__ import annotations

import collections.abc
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from capitol.export import local_sources, recorder_source
from capitol.export.config import CapitolConfig
from capitol.export.envelope import (
    STATUS_EMPTY,
    STATUS_LIVE,
    STATUS_UNAVAILABLE,
    Snapshot,
)
from capitol.export.local_sources import SourceUnavailable
from capitol.export.readers import CapitolReader, build_client

#: CONTRACT §verdicts.json. The Gauntlet Walk lights these in order, so the
#: exporter emits them in order and stamps each with its SPEC §8 step, rather
#: than leaving the site to hard-code a sequence the pipeline could change.
GATE_ORDER = (
    "llm_audit",
    "purged_cv",
    "dsr",
    "pbo",
    "regime_splits",
    "sensitivity",
    "prosecutor",
    "holdout",
)
#: ``gamemaker.gauntlet`` names two of these differently; the snapshot uses
#: CONTRACT's canonical names so the site has one vocabulary.
_GATE_ALIASES = {"regimes": "regime_splits", "plateau": "sensitivity"}

_NO_CREDENTIALS_NOTE = (
    "no Supabase credentials are configured on this machine, so this source could not be "
    "read. This is the expected state today — nothing is registered in the database yet. Set "
    "SUPABASE_URL and SUPABASE_SERVICE_KEY (in .env, never committed) to fill it in. Absence "
    "here means 'not looked at', NOT 'zero records'."
)

_OFFLINE_NOTE = (
    "the export ran with --offline, so no database was contacted. Absence here means 'not "
    "looked at', NOT 'zero records'."
)


@dataclass(frozen=True)
class ExportContext:
    """Everything a builder may depend on, injected rather than discovered.

    Injected so the honest-empty suite can point the real exporter at a bare
    temporary directory and watch every snapshot degrade correctly. A test that
    cannot construct an empty world cannot prove the empty world renders.
    """

    repo_root: "Path"
    offline: bool = False
    config: "CapitolConfig" = field(default_factory=CapitolConfig)
    client_factory: "Optional[Callable[[CapitolConfig], Any]]" = None
    calibration_loader: "Optional[Callable[[Path], Mapping[str, Any]]]" = None
    #: The recorder's store, injectable so the tests can drive ``build_recorder``
    #: with a fake reader; the default opens this machine's ArcticDB (or raises
    #: ``SourceUnavailable`` where there is none — the home node, CI).
    recorder_reader_factory: "Optional[Callable[[Path], Any]]" = None
    #: "Now" for the recorder snapshot's ages; ``None`` means the wall clock.
    now: "Optional[datetime]" = None

    def open_reader(self) -> CapitolReader:
        """A read-only Supabase reader, or raise if we must not / cannot open one."""
        if self.offline:
            raise SourceUnavailable(_OFFLINE_NOTE)
        if not self.config.credentials_present():
            raise SourceUnavailable(_NO_CREDENTIALS_NOTE)
        factory = self.client_factory or (lambda cfg: build_client(cfg))
        try:
            return CapitolReader(factory(self.config))
        except Exception as exc:
            # The exception text is deliberately NOT propagated: a client
            # construction error can echo the project URL back, and CONTRACT
            # rule 6 forbids a hostname in any snapshot. The type name is
            # enough to debug from, and the console shows the rest.
            raise SourceUnavailable(
                f"the Supabase client could not be opened ({type(exc).__name__}); the detail "
                "is on the console of the machine that ran the export and is deliberately not "
                "copied into this file, which is a published artifact."
            )

    def load_calibration(self) -> "Mapping[str, Any]":
        loader = self.calibration_loader or local_sources.read_calibration_report
        return loader(self.repo_root)


def _unavailable(name: str, source: str, note: str, data: "Mapping[str, Any]") -> Snapshot:
    """CONTRACT rules 4+5: still a file, still a data block, no measurements.

    ``data`` here holds only empty collections and constants — the envelope
    rejects the snapshot outright if a number slips in.
    """
    return Snapshot(name=name, status=STATUS_UNAVAILABLE, source=source, note=note, data=data)


# --------------------------------------------------------------------------
# Tributes — committed manifests, live today
# --------------------------------------------------------------------------

_MANIFEST_FIELDS = (
    "id",
    "name",
    "status",
    "family",
    "district",
    "mechanism",
    "predicted_sign",
    "horizon",
    "holdout_period",
    "trials_at_entry",
)


def build_tributes(ctx: ExportContext) -> Snapshot:
    """Every committed tribute manifest, mechanism paragraph VERBATIM.

    CONTRACT is explicit that the mechanism is never truncated in the snapshot,
    and SPEC §7 explains why: the mechanism is the entry condition ("no
    mechanism, no entry"), and the Tribute Card is where a reader checks the
    condition was actually met. A summary would make that check impossible.
    """
    source = "git manifests: tributes/**/T-*.md"
    try:
        records = local_sources.read_tribute_manifests(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable("tributes", source, str(exc), {"tributes": []})

    tributes = [_tribute_card(record) for record in records]
    created = sorted(str(card["created"]) for card in tributes if card.get("created"))
    data = {"tributes": tributes}
    if not tributes:
        return Snapshot(
            name="tributes",
            status=STATUS_EMPTY,
            rows_key="tributes",
            source=source,
            data=data,
            note=(
                "tributes/ exists and holds no manifests yet. Fills when the first strategy is "
                "written up against the SPEC §7 template."
            ),
        )
    return Snapshot(
        name="tributes",
        status=STATUS_LIVE,
        rows_key="tributes",
        source=source,
        data=data,
        as_of=created[-1] if created else None,
    )


def _tribute_card(record: "Mapping[str, Any]") -> "dict":
    frontmatter = record.get("frontmatter") or {}
    card: "dict" = {
        key: local_sources.plain_value(frontmatter.get(key)) for key in _MANIFEST_FIELDS
    }
    card["created"] = local_sources.plain_value(frontmatter.get("created"))
    card["kill_criteria"] = _kill_criteria(frontmatter.get("kill_criteria"))
    card["manifest_path"] = record.get("manifest_path")
    # Not in CONTRACT's field list, and kept anyway: a manifest that fails the
    # linter is exported WITH its errors rather than dropped, because a
    # dashboard that silently omits the broken record is how a broken record
    # stays broken. The site may ignore the key; it cannot be misled by it.
    card["lint_errors"] = list(record.get("lint_errors") or [])
    return card


def _kill_criteria(raw: Any) -> "dict":
    """SPEC §7 kill criteria — a YAML list of one-key mappings, as one object.

    A shape this does not recognise is preserved under its own text rather than
    dropped: a pre-committed kill criterion is the promise the Prosecutor is
    later held to, and silently losing one would be worse than showing it ugly.
    """
    criteria: "dict" = {}
    for item in raw or ():
        if isinstance(item, collections.abc.Mapping):
            for name, value in item.items():
                criteria[str(name)] = local_sources.plain_value(value)
        else:
            criteria[str(item)] = None
    return criteria


# --------------------------------------------------------------------------
# Cornucopia — nightly QC reports, the recorded tape's pulse
# --------------------------------------------------------------------------


def build_cornucopia(ctx: ExportContext) -> Snapshot:
    """Nightly QC verdicts as data (SPEC §5), parsed defensively.

    CONTRACT: "an unparseable report is its own alarm state, never silence".
    Applied at the point that decides the headline — if the LATEST report
    cannot be parsed, the whole snapshot is ``unavailable`` and the note names
    the file, because a dashboard cannot state today's QC verdict from a report
    it could not read. Older unreadable reports leave the snapshot live and are
    named in the note instead, so they are visible without blanking the view.
    """
    source = "nightly QC reports: data/qc/*.md"
    empty_data = {"latest_report": {}, "recent_reports": [], "feeds": []}
    try:
        reports = local_sources.read_qc_reports(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable(
            "cornucopia",
            source,
            f"{exc}. Absence here means 'no reports on this machine', NOT 'the feeds are clean'.",
            empty_data,
        )

    if not reports:
        return Snapshot(
            name="cornucopia",
            status=STATUS_EMPTY,
            rows_key="recent_reports",
            source=source,
            data=empty_data,
            note=(
                "data/qc/ exists and holds no reports yet. Fills on the first nightly QC pass "
                "(run_qc.py) on the recording node."
            ),
        )

    latest = reports[-1]
    if not latest["parse_ok"]:
        return _unavailable(
            "cornucopia",
            source,
            (
                f"the most recent QC report ({latest['path']}) could not be parsed: "
                f"{latest['parse_error']}. That is an alarm, not an absence — the nightly audit "
                "either did not finish writing or is not the report this parser knows."
            ),
            empty_data,
        )

    parsed = [r for r in reports if r["parse_ok"]]
    unreadable = [r["path"] for r in reports if not r["parse_ok"]]
    data = {
        "latest_report": {
            "date": latest["date"],
            "ok": latest["result"] == "OK",
            "gap_count": sum(feed["findings"] for feed in latest["feeds"]),
            "missing_feeds": list(latest["missing"]),
            "edge_notes": list(latest["edge_notes"]),
        },
        "recent_reports": [
            {
                "date": report["date"],
                "ok": report["result"] == "OK",
                "gap_count": sum(feed["findings"] for feed in report["feeds"]),
                # Extension beyond CONTRACT's three keys: the Arena Map's
                # centre burst is "one mote per feed/day of clean data"
                # (docs/visual-layer.md), and without a per-report feed count
                # that number could only be estimated. A real count beats an
                # estimate; the site may ignore the key.
                "feed_count": len(report["feeds"]),
            }
            for report in parsed
        ],
        "feeds": [_feed(feed, latest) for feed in latest["feeds"]],
    }
    note = None
    if unreadable:
        note = (
            f"{len(unreadable)} earlier QC report(s) could not be parsed and are excluded from "
            f"the history: {', '.join(unreadable)}"
        )
    return Snapshot(
        name="cornucopia",
        status=STATUS_LIVE,
        rows_key="recent_reports",
        source=source,
        data=data,
        note=note,
        as_of=latest["window_end"] or latest["date"],
    )


def _feed(feed: "Mapping[str, Any]", report: "Mapping[str, Any]") -> "dict":
    """One row of the latest report's feed table.

    From the JSON sidecar (D-149) a feed carries the audit's own
    ``expected`` flag and its newest ``last_known_ts``. From the markdown twin
    alone, ``expected`` is emitted only for feeds the report itself listed
    under "MISSING expected feeds" — the table does not record which audited
    feeds were expected (D1 universe) versus merely observed (D3 contracts),
    and guessing ``true`` would turn an observed-only feed's legitimate end
    into a false alarm — and ``last_seen_utc`` is the window end.
    """
    entry: "dict" = {
        "venue": feed["venue"],
        "symbol": feed["symbol"],
        "channel": feed["channel"],
        "rows": feed["rows"],
        "gap_count": feed["findings"],
        "schema": feed["schema"],
    }
    label = f"{feed['venue']} {feed['channel']} {feed['symbol']}"
    if isinstance(feed.get("expected"), bool):
        # the JSON sidecar records the audit's own expected/observed split
        entry["expected"] = feed["expected"]
    elif label in (report.get("missing") or ()):
        entry["expected"] = True
    if feed.get("last_known_utc"):
        entry["last_seen_utc"] = feed["last_known_utc"]
    elif report.get("window_end"):
        entry["last_seen_utc"] = report["window_end"]
    return entry


# --------------------------------------------------------------------------
# Recorder — the store itself, live on the recorder node only (D-149)
# --------------------------------------------------------------------------


def build_recorder(ctx: ExportContext) -> Snapshot:
    """What the recorder is writing right now, per feed, from the store.

    The nightly ``cornucopia`` snapshot judges yesterday; this one reads the
    newest row per feed and ages it against the QC audit's own tolerances, so
    the Capitol can say "recording" / "late" / "silent" this minute. On a
    machine without the store it is ``unavailable`` with a note that says so —
    the home node is not the recorder node, and its Capitol must not pretend
    to know (CONTRACT rule 5). A channel paused in the universe file reads
    ``off``: a decision, never an outage (C25, D-144).
    """
    source = f"recorded store: {recorder_source.store_dir()}, newest row per feed (D-193)"
    empty_data = {"feeds": []}
    try:
        universe = recorder_source.load_universe(ctx.repo_root)
        factory = ctx.recorder_reader_factory or recorder_source.open_reader
        reader = factory(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable(
            "recorder",
            source,
            f"{exc}. Absence here means 'could not look at the store', NOT 'nothing is recording'.",
            empty_data,
        )
    now = ctx.now or recorder_source.utc_now()
    try:
        feeds = recorder_source.read_recorder_state(
            reader, universe, recorder_source.tolerances(), now
        )
    except Exception as exc:  # noqa: BLE001 - a native store failure is "could not look"
        return _unavailable(
            "recorder",
            source,
            f"the store could not be read ({type(exc).__name__}). Absence here means 'could "
            "not look', NOT 'nothing is recording'.",
            empty_data,
        )
    as_of = recorder_source._iso(now)
    if not feeds:
        return Snapshot(
            name="recorder",
            status=STATUS_EMPTY,
            rows_key="feeds",
            source=source,
            data=empty_data,
            note=(
                "the store opened and holds no feed at all — the recorder has never written "
                "here. Fills at the recorder's first row."
            ),
            as_of=as_of,
        )
    return Snapshot(
        name="recorder",
        status=STATUS_LIVE,
        rows_key="feeds",
        source=source,
        data={"as_of": as_of, "feeds": feeds},
        as_of=as_of,
    )


# --------------------------------------------------------------------------
# Verdicts and trials — Supabase-fed, unavailable today
# --------------------------------------------------------------------------


def build_verdicts(ctx: ExportContext) -> Snapshot:
    """Gamemaker judgments and their gate detail (SPEC §8 steps 2–6).

    Columns are projected explicitly rather than passed through. A snapshot is
    a published artifact, and a blanket copy of every database column is how a
    column added later — an operator note, an internal link — lands on a public
    page nobody re-reviewed.
    """
    source = "supabase (read-only): public.verdicts"
    empty_data = {"verdicts": []}
    try:
        rows = ctx.open_reader().verdicts()
    except SourceUnavailable as exc:
        return _unavailable("verdicts", source, str(exc), empty_data)
    except Exception as exc:
        return _unavailable(
            "verdicts", source, f"the verdicts query failed ({type(exc).__name__}).", empty_data
        )

    verdicts = [_verdict(row) for row in rows]
    judged = sorted(str(row.get("judged_at")) for row in rows if row.get("judged_at"))
    if not verdicts:
        return Snapshot(
            name="verdicts",
            status=STATUS_EMPTY,
            rows_key="verdicts",
            source=source,
            data={"verdicts": []},
            note=(
                "the verdicts table was read and holds no rows — no tribute has been judged "
                "yet. Fills at the first gauntlet run."
            ),
        )
    return Snapshot(
        name="verdicts",
        status=STATUS_LIVE,
        rows_key="verdicts",
        source=source,
        data={"verdicts": verdicts},
        as_of=judged[-1] if judged else None,
    )


def _verdict(row: "Mapping[str, Any]") -> "dict":
    entry: "dict" = {
        "tribute_id": local_sources.plain_value(row.get("tribute_id")),
        "outcome": local_sources.plain_value(row.get("outcome") or row.get("verdict")),
        "holdout_status": local_sources.plain_value(row.get("holdout_status")),
        "graduation_blockers": [
            str(blocker)
            for blocker in (row.get("graduation_blockers") or row.get("graduation_blocked_by") or ())
        ],
        "gates": _gates(row.get("gates")),
    }
    for key in ("dsr", "pbo", "raw_sharpe", "n_trials"):
        value = row.get(key)
        # CONTRACT marks these optional: omit rather than write null/0. A DSR
        # of 0.0 and "the gate did not run" must never look the same.
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            entry[key] = value
    return entry


def _gates(raw: Any) -> "list[dict]":
    """Gate results in CONTRACT's canonical SPEC §8 order.

    Gates the pipeline emitted under a different name are renamed once, here,
    so the site has one vocabulary. A gate name neither this map nor the
    canonical order knows is appended rather than dropped — an unrecognised
    gate is a change the reviewer must see, not one the dashboard should hide.
    """
    parsed: "list[dict]" = []
    for item in raw or ():
        if not isinstance(item, collections.abc.Mapping):
            continue
        name = _GATE_ALIASES.get(str(item.get("gate")), str(item.get("gate")))
        entry: "dict" = {"gate": name, "status": local_sources.plain_value(item.get("status"))}
        if name in GATE_ORDER:
            entry["spec_step"] = GATE_ORDER.index(name) + 1
        for key in ("threshold", "comparison"):
            if item.get(key) is not None:
                entry[key] = local_sources.plain_value(item.get(key))
        parsed.append(entry)
    return sorted(
        parsed,
        key=lambda gate: (
            GATE_ORDER.index(gate["gate"]) if gate["gate"] in GATE_ORDER else len(GATE_ORDER),
            gate["gate"],
        ),
    )


# --------------------------------------------------------------------------
# Factors — SPEC §11 attribution, filed alongside the verdict it never changes
# --------------------------------------------------------------------------


def _attribution(row: "Mapping[str, Any]") -> "Optional[Mapping[str, Any]]":
    """The ``attribution`` object a verdict row's ``stats`` JSON carries, if any.

    ``funnel.attribution.run_after_verdict`` never raises, so every clean
    funnel run files one (``ran: true`` or an honest ``ran: false`` with a
    reason) — but a verdict row filed before this track existed, or one whose
    funnel halted before the sweep, carries none at all. That row is simply
    absent from ``factors.json`` rather than backfilled with a value the
    funnel never computed (CONTRACT rule 5).
    """
    stats = row.get("stats")
    if not isinstance(stats, collections.abc.Mapping):
        return None
    attribution = stats.get("attribution")
    return attribution if isinstance(attribution, collections.abc.Mapping) else None


def _numeric_fields(source: "Mapping[str, Any]", keys: "Sequence[str]") -> "dict":
    """The subset of ``keys`` on ``source`` that are real numbers, never bools."""
    return {
        key: source[key]
        for key in keys
        if isinstance(source.get(key), (int, float)) and not isinstance(source.get(key), bool)
    }


def _factor_card(row: "Mapping[str, Any]", attribution: "Mapping[str, Any]") -> "dict":
    card: "dict" = {
        "tribute_id": local_sources.plain_value(row.get("tribute_id")),
        "ran": bool(attribution.get("ran")),
    }
    if not attribution.get("ran"):
        error = attribution.get("error")
        if error:
            card["error"] = str(error)
        return card

    for key, value in _numeric_fields(
        attribution, ("alpha", "r_squared", "residual_contribution", "total_return", "n_periods")
    ).items():
        card[key] = value
    loadings = attribution.get("loadings")
    if isinstance(loadings, collections.abc.Mapping):
        card["loadings"] = _numeric_fields(loadings, list(loadings))
    contribution = attribution.get("factor_contribution")
    if isinstance(contribution, collections.abc.Mapping):
        card["factor_contribution"] = _numeric_fields(contribution, list(contribution))
    if isinstance(attribution.get("is_repackaged_beta"), bool):
        card["is_repackaged_beta"] = attribution["is_repackaged_beta"]
    return card


def build_factors(ctx: ExportContext) -> Snapshot:
    """SPEC §11 factor attribution per judged tribute (D-010).

    D-010 is absolute: attribution is a REPORT, never a verdict input. This
    snapshot reads the same ``public.verdicts`` rows ``build_verdicts`` does
    (an independent read, matching every other builder in this module — none
    of them share a fetch) and projects the ``stats.attribution`` object
    ``funnel.attribution`` files there, if the funnel filed one at all.

    Honest-empty today (2026-09-15): no tribute has ever been judged, so this
    reads ``empty`` with a note distinct from "no Supabase credentials" —
    "the table was read and holds no attribution yet" is a different fact
    from "we could not read the table", and CONTRACT rule 3 keeps them apart.
    """
    source = "supabase (read-only): public.verdicts.stats.attribution"
    empty_data = {"factors": []}
    try:
        rows = ctx.open_reader().verdicts()
    except SourceUnavailable as exc:
        return _unavailable("factors", source, str(exc), empty_data)
    except Exception as exc:
        return _unavailable(
            "factors", source, f"the verdicts query failed ({type(exc).__name__}).", empty_data
        )

    cards = []
    judged_ats = []
    for row in rows:
        attribution = _attribution(row)
        if attribution is None:
            continue
        cards.append(_factor_card(row, attribution))
        if row.get("judged_at"):
            judged_ats.append(str(row["judged_at"]))

    if not cards:
        return Snapshot(
            name="factors",
            status=STATUS_EMPTY,
            rows_key="factors",
            source=source,
            data=empty_data,
            note=(
                "the verdicts table was read and holds no attribution report yet — no "
                "tribute has been judged. Fills at the first gauntlet run (SPEC §11)."
            ),
        )
    return Snapshot(
        name="factors",
        status=STATUS_LIVE,
        rows_key="factors",
        source=source,
        data={"factors": cards},
        as_of=sorted(judged_ats)[-1] if judged_ats else None,
    )


def _dsr_row(row: "Mapping[str, Any]") -> "dict":
    """One re-check row, columns projected explicitly (same discipline as
    ``_verdict``/``_factor_card`` above)."""
    entry: "dict" = {
        "tribute_id": local_sources.plain_value(row.get("tribute_id")),
        "status": local_sources.plain_value(row.get("status")),
    }
    for key in ("family", "district", "detail"):
        value = row.get(key)
        if value is not None:
            entry[key] = local_sources.plain_value(value)
    for key in ("n_at_judgment", "dsr_at_judgment", "n_today", "dsr_today"):
        value = row.get(key)
        # CONTRACT rule 5: omit rather than write null — "not recomputed" and
        # "recomputed to zero" are different facts about a tribute's bar.
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            entry[key] = value
    for key in ("still_clears", "frozen"):
        if isinstance(row.get(key), bool):
            entry[key] = row[key]
    return entry


def build_dsr(ctx: ExportContext) -> Snapshot:
    """The RULES §2 standing DSR re-check (D-137's work item C22).

    RULES §2 makes "DSR >= 0.80 with N = full MLflow trial count" a STANDING
    condition, not a one-time check at judgment — every later trial anyone
    spends in the same family+district scope raises N and can push an
    already-judged tribute below the bar with no new evidence about it.
    ``flows.dsr_recheck_flow`` is the nightly sweep that re-reads each judged
    tribute's stored verdict, re-reads today's N, and recomputes DSR where a
    tribute's per-period returns are available.

    Source: the latest ``flows.dsr_recheck_flow`` artifact under
    ``data/flows/dsr_recheck/`` — the same directory bench/reconcile persist
    theirs in (``flows/artifacts.py``) — read through
    ``flows.artifacts.ArtifactStore`` rather than a second JSON reader, so
    there is exactly one way this file's shape can drift from what the flow
    actually wrote.
    """
    source = "flows.dsr_recheck_flow (data/flows/dsr_recheck/) — the nightly RULES §2 re-check"
    empty_data = {"rows": []}
    flows_root = ctx.repo_root / "data" / "flows"
    # A missing data/flows/ tree means this machine has never run ANY standing
    # loop — "we could not look", the same distinction build_tributes draws
    # for a missing tributes/ directory — never "read and legitimately
    # empty", which is reserved for a flows/ tree that exists but has not
    # written a dsr_recheck artifact yet.
    if not flows_root.is_dir():
        return _unavailable(
            "dsr",
            source,
            "no data/flows/ directory on this machine — the standing loops have never run "
            "here, so this is 'not looked at', not 'nothing to report'.",
            empty_data,
        )
    try:
        from flows.artifacts import ArtifactStore

        record = ArtifactStore(root=flows_root).latest("dsr_recheck")
    except Exception as exc:
        return _unavailable(
            "dsr",
            source,
            f"the dsr_recheck artifact could not be read ({type(exc).__name__}).",
            empty_data,
        )

    if record is None:
        return Snapshot(
            name="dsr",
            status=STATUS_EMPTY,
            rows_key="rows",
            source=source,
            data=empty_data,
            note="no DSR standing re-check has ever run — fills after the first nightly pass",
        )

    envelope = record.envelope
    provenance = envelope.get("provenance") or {}
    run_status = provenance.get("status")
    body = envelope.get("data") or {}
    rows = [_dsr_row(r) for r in (body.get("rows") or ())]

    if run_status == STATUS_UNAVAILABLE:
        return _unavailable(
            "dsr",
            source,
            str(provenance.get("note") or "the last re-check could not read a source"),
            empty_data,
        )
    if not rows:
        return Snapshot(
            name="dsr",
            status=STATUS_EMPTY,
            rows_key="rows",
            source=source,
            data=empty_data,
            note=str(
                provenance.get("note")
                or "the last re-check ran and found no tribute currently judged/ALIVE"
            ),
        )
    return Snapshot(
        name="dsr",
        status=STATUS_LIVE,
        rows_key="rows",
        source=source,
        data={"rows": rows},
        as_of=provenance.get("generated_at_utc"),
    )


def build_trials(ctx: ExportContext) -> Snapshot:
    """The MLflow trial-counter mirror (SPEC §3).

    MLflow is the counter of record; this table is the queryable mirror. When
    the mirror cannot be read, ``global_n`` is OMITTED — CONTRACT is explicit
    that writing ``global_n: 0`` there would render "we could not look" as "no
    experiments have run". ``counter_of_record`` still ships, because naming
    where the truth lives is honest even when we cannot reach it.
    """
    source = "supabase (read-only): public.trials (mirror of the MLflow counter)"
    empty_data = {"by_scope": [], "counter_of_record": "MLflow"}
    try:
        rows = ctx.open_reader().trials()
    except SourceUnavailable as exc:
        return _unavailable("trials", source, str(exc), empty_data)
    except Exception as exc:
        return _unavailable(
            "trials", source, f"the trials query failed ({type(exc).__name__}).", empty_data
        )

    scopes: "dict" = {}
    for row in rows:
        key = (str(row.get("family") or "unspecified"), str(row.get("district") or "unspecified"))
        scopes[key] = scopes.get(key, 0) + 1
    by_scope = [
        {"family": family, "district": district, "n": n}
        for (family, district), n in sorted(scopes.items())
    ]
    created = sorted(str(row.get("created_at")) for row in rows if row.get("created_at"))
    data = {"global_n": len(rows), "by_scope": by_scope, "counter_of_record": "MLflow"}
    if not rows:
        return Snapshot(
            name="trials",
            status=STATUS_EMPTY,
            rows_key="by_scope",
            source=source,
            data=data,
            note=(
                "the trials mirror was read and holds no rows — no trial has been registered "
                "yet. Fills when the first tribute passes intake."
            ),
        )
    return Snapshot(
        name="trials",
        status=STATUS_LIVE,
        rows_key="by_scope",
        source=source,
        data=data,
        as_of=created[-1] if created else None,
    )


# --------------------------------------------------------------------------
# Calibration — the evidence wing's decision trail
# --------------------------------------------------------------------------


def build_calibration(ctx: ExportContext) -> Snapshot:
    """The guess → measured → applied / withheld / rescinded trail (RULES §3).

    Each field carries the report's own ``status`` and its full ``reason``
    verbatim, including the Amendment 4 → 5 history. The reasons ARE the
    exhibit: a chip reading "rescinded" with no sentence behind it asks the
    reader to trust the dashboard, which is the opposite of the point.
    """
    source = "costs.calibration_report.build_calibration_report() over fixtures/real/"
    try:
        report = ctx.load_calibration()
    except SourceUnavailable as exc:
        return _unavailable("calibration", source, str(exc), {"symbols": []})
    except Exception as exc:
        return _unavailable(
            "calibration",
            source,
            f"the calibration measurement failed ({type(exc).__name__}).",
            {"symbols": []},
        )

    symbols = []
    for symbol in sorted(report):
        symbol_report = report[symbol]
        fields = []
        for decision in getattr(symbol_report, "decisions", ()):
            entry: "dict" = {
                "field": str(getattr(decision, "field", "")),
                "status": str(getattr(decision, "status", "")),
                "reason": str(getattr(decision, "reason", "")),
            }
            for key in ("guess", "measured", "applied"):
                value = getattr(decision, key, None)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    entry[key] = value
            fields.append(entry)
        symbols.append(
            {
                "symbol": str(symbol),
                "book_span": _span(getattr(symbol_report, "book_span", None)),
                "fields": fields,
            }
        )

    if not symbols:
        return Snapshot(
            name="calibration",
            status=STATUS_EMPTY,
            rows_key="symbols",
            source=source,
            data={"symbols": []},
            note="the calibration report ran and produced no symbols.",
        )
    return Snapshot(
        name="calibration",
        status=STATUS_LIVE,
        source=source,
        data={"symbols": symbols},
        rows_key="symbols",
    )


def _span(value: Any) -> "Optional[str]":
    """Stringify a ``(start, end)`` pandas span without importing pandas here."""
    if value is None:
        return None
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return f"{value[0]} → {value[1]}"
    return str(value)


# --------------------------------------------------------------------------
# Fill-sim honesty study — committed report, live today
# --------------------------------------------------------------------------


def build_fillsim(ctx: ExportContext) -> Snapshot:
    """The Track AY fill-simulator validation, from the committed report."""
    source = f"committed report: {local_sources.FILLSIM_REPORT_PATH}"
    try:
        report = local_sources.read_fillsim_report(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable(
            "fillsim", source, str(exc), {"symbols": [], "report_path": local_sources.FILLSIM_REPORT_PATH}
        )

    data = {
        "symbols": report["symbols"],
        "root_cause": report["root_cause"],
        "report_path": report["report_path"],
        "headline": report["headline"],
        "finding": report["finding"],
    }
    if not report["symbols"]:
        return Snapshot(
            name="fillsim",
            status=STATUS_EMPTY,
            rows_key="symbols",
            source=source,
            data=data,
            note=(
                "the fill-sim report is present but its Results table could not be read; the "
                "prose findings are carried, the per-symbol numbers are not."
            ),
        )
    return Snapshot(
        name="fillsim", status=STATUS_LIVE, source=source, data=data, rows_key="symbols"
    )


# --------------------------------------------------------------------------
# Safeguards — suites and the red-team findings register
# --------------------------------------------------------------------------

_LOOKAHEAD_UNKNOWN = (
    "CI (GitHub Actions) runs tests/lookahead as a blocking gate. The exporter never runs it "
    "and never claims it passed: a green baked into a snapshot goes stale the moment someone "
    "breaks the suite, and a stale green is worse than no green."
)


def build_safeguards(ctx: ExportContext) -> Snapshot:
    """The safeguard status board: suite inventory + the findings register.

    Every suite's status is ``unknown``, on purpose and permanently as long as
    the exporter has no network (CONTRACT: "Do NOT call the GitHub API"). The
    board's honest claim is "here is the suite, here is who runs it" — not
    "here is a colour".
    """
    source = f"committed register: {local_sources.REDTEAM_REPORT_PATH}; repo test inventory"
    suites: "list[dict]" = []
    try:
        files = local_sources.read_lookahead_suite(ctx.repo_root)
        suites.append(
            {
                "name": f"lookahead audit suite ({len(files)} files)",
                "status": "unknown",
                "source": _LOOKAHEAD_UNKNOWN,
            }
        )
    except SourceUnavailable:
        pass

    try:
        register = local_sources.read_redteam_report(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable(
            "safeguards",
            source,
            f"{exc} — the findings register IS this snapshot, so its absence blanks the board; "
            "the suite inventory is dropped with it rather than shipped inside an "
            "'unavailable' file, where a count would be a measurement we are not entitled to.",
            {"suites": [], "findings": []},
        )

    findings = [
        {
            "id": row["id"] or "—",
            "title": row["finding"],
            "severity": row["severity"],
            "status": row["state"],
            "where": row["fix"],
        }
        for row in register["findings"]
    ]
    for finding, row in zip(findings, register["findings"]):
        closed_by = _closed_by(row)
        if closed_by:
            finding["closed_by"] = closed_by

    data = {"suites": suites, "findings": findings}
    if not findings:
        return Snapshot(
            name="safeguards",
            status=STATUS_EMPTY,
            rows_key="findings",
            source=source,
            data=data,
            note="the red-team register is present and lists no findings.",
        )
    return Snapshot(
        name="safeguards",
        status=STATUS_LIVE,
        rows_key="findings",
        source=source,
        data=data,
        as_of=str(register["frontmatter"].get("date") or "") or None,
    )


def _closed_by(row: "Mapping[str, Any]") -> "Optional[str]":
    """The decision that closed a finding, quoted from the register itself.

    Derived only from the register's own text. The exporter never decides that
    a finding is closed — it reports that the register says so, which is the
    only thing that can flip a row green on the board.
    """
    match = re.search(r"CLOSED by (D-\d+[^:*]*)", str(row.get("finding") or ""))
    return match.group(1).strip() if match else None


# --------------------------------------------------------------------------
# Spend — the Ledger and the D-012 hardware gate
# --------------------------------------------------------------------------


def build_spend(ctx: ExportContext) -> Snapshot:
    """Category/month totals plus the D-012 gate, from ``bursar`` over ``ledger/``.

    Malformed ledger lines are reported, never dropped (bursar's own
    invariant): an under-counted total makes the hardware gate look further
    away than it is, and the gate is a decision the operator makes with money.
    """
    source = "bursar.report.mission_control_summary over ledger/*.md"
    empty_data = {"months": [], "malformed_lines": []}
    try:
        summary = local_sources.read_spend_summary(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable("spend", source, str(exc), empty_data)

    months: "dict" = {}
    for row in summary.get("rows") or ():
        month = str(row.get("month"))
        bucket = months.setdefault(month, {"month": month, "total_usd": 0.0, "by_category": {}})
        amount = _usd(row.get("total_usd"))
        bucket["by_category"][str(row.get("category"))] = amount
        bucket["total_usd"] = round(bucket["total_usd"] + amount, 6)

    gate = summary.get("gate") or {}
    data: "dict" = {
        "months": [months[key] for key in sorted(months)],
        "gate_tripped": bool(gate.get("gate_tripped")),
        "streak_months": int(gate.get("consecutive_months_over_threshold") or 0),
        "threshold_usd": _usd(gate.get("threshold_usd")),
        "malformed_lines": [str(error) for error in (summary.get("errors") or ())],
    }
    run_rate = _usd(gate.get("monthly_run_rate_usd"))
    if gate.get("monthly_run_rate_usd") is not None:
        data["run_rate_usd"] = run_rate

    # The Ledger page shows the rows themselves and the standing services
    # (D-140). Both come from the same parser bursar uses, read once more;
    # a failure here is reported in the note and costs the page those two
    # lists, never the totals above.
    try:
        extras = local_sources.read_ledger_extras(ctx.repo_root)
    except SourceUnavailable:
        extras = {"subscriptions": [], "lines": []}
    data["subscriptions"] = [
        {k: v for k, v in entry.items()} for entry in extras.get("subscriptions") or ()
    ]
    data["lines"] = [dict(line) for line in extras.get("lines") or ()]

    if not data["months"]:
        return Snapshot(
            name="spend",
            status=STATUS_EMPTY,
            rows_key="months",
            source=source,
            data={
                "months": [],
                "malformed_lines": data["malformed_lines"],
                "subscriptions": data["subscriptions"],
                "lines": [],
            },
            note=(
                "the Ledger was parsed and holds no cost entries yet. Fills as API and infra "
                "costs are logged (ledger/README.md)."
            ),
        )
    return Snapshot(
        name="spend",
        status=STATUS_LIVE,
        rows_key="months",
        source=source,
        data=data,
        as_of=str(gate.get("latest_month") or "") or None,
    )


def _usd(value: Any) -> float:
    """``bursar`` emits exact decimal STRINGS; CONTRACT's ``by_category`` is num.

    Converted here, once, at the boundary — and only for display. Nothing in
    this package does arithmetic that decides anything: the D-012 gate is
    computed by ``bursar`` on Decimals and its verdict is carried over as a
    boolean, so the float conversion can never move the gate.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------
# Registry — RULES.md, the pre-registration document, as data
# --------------------------------------------------------------------------


def build_registry(ctx: ExportContext) -> Snapshot:
    """The hypothesis slate, the amendments and the locked holdout, verbatim.

    RULES.md is binding and append-only; this reads it and never summarises a
    claim (a mechanism sketch re-worded is a second registration). The
    Research page shows the slate, the Graveyard reserves H11's berth from it.
    """
    source = "RULES.md — §4 slate, ## Amendment headings, §1 holdout table"
    empty_data = {"hypotheses": [], "amendments": [], "holdout": []}
    try:
        registry = local_sources.read_rules_registry(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable("registry", source, str(exc), empty_data)

    data = {
        "hypotheses": [dict(h) for h in registry.get("hypotheses") or ()],
        "amendments": [dict(a) for a in registry.get("amendments") or ()],
        "holdout": [dict(h) for h in registry.get("holdout") or ()],
    }
    if registry.get("registered_at"):
        data["registered_at"] = str(registry["registered_at"])
    if not data["hypotheses"]:
        return Snapshot(
            name="registry",
            status=STATUS_EMPTY,
            rows_key="hypotheses",
            source=source,
            data=data,
            note="RULES.md was read and carries no pre-registered hypothesis table yet",
        )
    latest = max(
        [a["date"] for a in data["amendments"] if a.get("date")]
        + ([data["registered_at"]] if data.get("registered_at") else []),
        default=None,
    )
    return Snapshot(
        name="registry",
        status=STATUS_LIVE,
        rows_key="hypotheses",
        source=source,
        data=data,
        as_of=latest,
    )



# --------------------------------------------------------------------------
# Research datasets — WRDS/CRSP, licensed to query and never recorded (D-154)
# --------------------------------------------------------------------------

#: RULES §1 fixes District 2's locked holdout for every tribute, and
#: ``districts/d2/wrds_source.py`` refuses any read that touches it *before the
#: SQL is sent* (D-142). It is a constant of the pre-registration, not a
#: measurement, so it is stated rather than derived — and stating it on every
#: dataset is the point: the page has to show that the window is refused at the
#: source, not merely excluded afterwards.
D2_HOLDOUT = {"district": "D2", "start": "2024-07-01", "end": "2026-06-30",
              "refused_at_source": True}

#: The licence line, verbatim, on every dataset. Short enough to sit in a row
#: and unambiguous enough that nobody has to look it up.
RESEARCH_ACCESS_LINE = "licensed academic — research only, never traded"

#: Why there is no feed here, in the page's own words.
RESEARCH_SENTENCE = (
    "queried at research time, never recorded — District 2 is paper-only by design"
)

DATASET_READY = "ready"
DATASET_LICENSED = "licensed"
DATASET_UNAVAILABLE = "unavailable"

#: The one dataset a local artefact can currently vouch for.
#: ``universe_loader`` builds District 2's membership table from
#: ``crsp.dsenames`` and nothing else (``WRDSEquityDataSource.listings``), so
#: that table proves *that* query works and makes no claim about ``crsp.dsf``
#: or ``crsp.dsedelist``. Claiming otherwise would be exactly the kind of
#: inferred green this contract exists to prevent.
_UNIVERSE_EVIDENCE_DATASET = "crsp.dsenames"


def _dataset_entries(inventory: "Mapping[str, Any]") -> "list[dict]":
    """One entry per licensed dataset, in the inventory's own order.

    A library the doc names tables for becomes one dataset per table
    (``crsp.dsf``, ``crsp.dsenames``, …) because that is the grain District 2
    queries at and the grain a licence question is actually asked at; a library
    the doc names no tables for stays one dataset. Anything the preflight did
    not find is not licensed and is not here at all.
    """
    present = {name.lower() for name in inventory.get("present") or ()}
    entries: "list[dict]" = []
    for library in inventory.get("libraries") or ():
        name = str(library.get("library") or "").lower()
        if not name or name not in present:
            continue
        tables = [str(t) for t in (library.get("tables") or ())]
        hypotheses = [str(h) for h in (library.get("hypotheses") or ())]
        # a library on the pre-registered D2 slate carries D2's locked holdout
        district = "D2" if hypotheses else ""
        for dataset_id in ([f"{name}.{table}" for table in tables] or [name]):
            entry = {
                "id": dataset_id,
                "label": dataset_id,
                "library": name,
                "what": str(library.get("what") or ""),
                "used_for": str(library.get("who") or ""),
                "access": RESEARCH_ACCESS_LINE,
                "note": RESEARCH_SENTENCE,
            }
            if district:
                entry["district"] = district
                entry["holdout"] = dict(D2_HOLDOUT)
            if hypotheses:
                entry["hypotheses"] = list(hypotheses)
            entries.append(entry)
    return entries


def build_datasets(ctx: ExportContext) -> Snapshot:
    """The research data District 2 may query but never records (D-142, D-154).

    Equities has no feed and never will: CRSP is not a tape we run, it is a
    library we hold a reader's card for, and the card says research only. So
    this snapshot answers a different question from ``recorder.json`` — not
    "what is arriving?" but "what are we licensed to ask for, and what can this
    machine prove it can ask?".

    Three per-dataset states, kept apart for the same reason the envelope keeps
    ``empty`` and ``unavailable`` apart:

    * ``ready`` — a local artefact on THIS machine proves the query runs.
    * ``licensed`` — the licence is real and credentials are configured here,
      but nothing has been pulled yet.
    * ``unavailable`` — no credentials on this machine, so we could not look.
      CI and the droplet live here, and that must not read as "not licensed".

    **Not one CRSP row, ticker or permno may appear in this file.** It is
    published. Coverage is counts and date spans computed by
    ``local_sources.read_d2_universe_summary``, which has no code path that
    returns a row; ``tests/capitol/test_research_datasets.py`` builds this
    snapshot over a table of recognisable tickers and asserts none of them
    reaches the JSON.
    """
    source = f"{local_sources.WRDS_DOC_PATH} (the licensed-library record) + local research artefacts"
    empty_data = {"datasets": [], "access": RESEARCH_ACCESS_LINE, "sentence": RESEARCH_SENTENCE}
    try:
        inventory = local_sources.read_wrds_inventory(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable(
            "datasets",
            source,
            f"{exc}. Absence here means 'we could not read which datasets are licensed', "
            "NOT 'District 2 has no research data'.",
            empty_data,
        )

    entries = _dataset_entries(inventory)
    if not entries:
        return Snapshot(
            name="datasets",
            status=STATUS_EMPTY,
            rows_key="datasets",
            source=source,
            data=empty_data,
            note=(
                "the WRDS inventory was read and records no licensed library yet. Fills when "
                "`python tools/check_wrds_access.py` has run on the machine with the account "
                "and its Present/Absent verdict is written into docs/wrds.md."
            ),
        )

    # Does this machine hold the artefact that proves the membership query runs?
    universe: "Optional[Mapping[str, Any]]" = None
    universe_note = None
    try:
        universe = local_sources.read_d2_universe_summary(ctx.repo_root)
    except SourceUnavailable as exc:
        universe_note = str(exc)

    configured = ctx.config.wrds_configured()
    no_credentials_note = (
        "licensed, but no WRDS credentials are configured on this machine, so we could not "
        "look. This is the expected state in CI and on the droplet — it means 'not looked at "
        "here', NOT 'not licensed'."
    )
    for entry in entries:
        proves_it = entry["id"] == _UNIVERSE_EVIDENCE_DATASET
        if proves_it and universe is not None:
            entry["status"] = DATASET_READY
            entry["coverage"] = dict(universe)
            entry["evidence"] = local_sources.D2_UNIVERSE_PATH
        elif not configured:
            # No credentials is the *prior* fact: without them nothing here
            # could have been pulled, so the missing artefact is a consequence
            # and not the reason. Reporting the missing file instead would drop
            # the one sentence that keeps "we could not look from this machine"
            # apart from "this dataset is not licensed".
            entry["status"] = DATASET_UNAVAILABLE
            entry["status_note"] = no_credentials_note
        else:
            entry["status"] = DATASET_LICENSED
            entry["status_note"] = (
                universe_note + "." if proves_it and universe_note else
                "licensed and credentials are configured on this machine; nothing has been "
                "pulled to a local artefact yet."
            )

    data = {
        "datasets": entries,
        "access": RESEARCH_ACCESS_LINE,
        "sentence": RESEARCH_SENTENCE,
    }
    recorded = inventory.get("recorded_date")
    return Snapshot(
        name="datasets",
        status=STATUS_LIVE,
        rows_key="datasets",
        source=source,
        data=data,
        as_of=f"{recorded}T00:00:00Z" if recorded else None,
    )


# --------------------------------------------------------------------------
# Observatory — RULES §5's tilt table, the regime reading, the hysteresis
# gate's state, and the mandatory dynamic-vs-static counterfactual (SPEC §11
# "Regime rotation", §14 Observatory page)
# --------------------------------------------------------------------------

#: Where a persisted counterfactual series would live, if one has ever been
#: written. No writer for this path exists anywhere in the repo today —
#: ``allocator.counterfactual.compare_dynamic_vs_static`` computes the
#: walk-forward comparison on demand and persists nothing — so this constant
#: is this builder's own convention for "ready for it" (CLAUDE.md task scope:
#: running the regime engine and persisting a counterfactual series is a data
#: decision, out of scope here). One line, each matching
#: ``allocator.counterfactual.DynamicVsStatic.series()``'s row shape.
COUNTERFACTUAL_JOURNAL_PATH = "data/allocator/counterfactual_series.jsonl"

_COUNTERFACTUAL_ROW_FIELDS = (
    "known_ts", "decision_ts", "dynamic_return", "static_return",
    "dynamic_equity", "static_equity", "dynamic_minus_static",
)


def _regime_section(journal: Any) -> "dict":
    """The latest reading from the Observatory's regime journal, or why not.

    Reads ``journal.verify()`` and ``journal.records()`` directly rather than
    the convenience ``journal.status()``, because that method's own note
    embeds the journal's on-disk path — harmless here (a relative path under
    the repo's gitignored ``data/``), but this snapshot is a published
    artifact and the task's instruction is stricter than CONTRACT rule 6
    requires: report the failure kind, never the path.
    """
    try:
        verification = journal.verify()
    except Exception as exc:  # noqa: BLE001 - "could not look" covers any failure here
        return {
            "status": STATUS_UNAVAILABLE,
            "note": f"the regime journal could not be verified ({type(exc).__name__})",
        }
    if not verification.ok:
        return {
            "status": STATUS_UNAVAILABLE,
            "note": (
                f"the regime journal does not verify ({verification.reason}) — a record was "
                "edited, deleted, reordered or forged after it was written"
            ),
        }
    try:
        records = journal.records()
    except Exception as exc:  # noqa: BLE001
        return {
            "status": STATUS_UNAVAILABLE,
            "note": f"the regime journal could not be read ({type(exc).__name__})",
        }
    if not records:
        return {
            "status": STATUS_EMPTY,
            "note": "no regime labels yet — the engine has not been run on recorded data",
        }
    latest = records[-1]
    return {
        "status": STATUS_LIVE,
        "label": latest.label,
        "confidence": float(latest.confidence),
        "as_of": latest.as_of.isoformat(),
        "known_ts": latest.known_ts.isoformat(),
        "explanation": latest.explanation,
    }


def _hysteresis_section(
    records: "Sequence[Any]", persistence_days: int, min_days_between_rotations: int
) -> "dict":
    """SPEC §11's hysteresis gate, evaluated over the journal's own history.

    **A stated assumption, not a live read**: nothing in the repo persists the
    allocator's actual current positioning or the date of its last structural
    rotation — that is runtime state a live deployment would hold, and no
    such deployment exists yet. This evaluates ``allocator.regime
    .resolve_regime`` from a cold start (``current_regime=None,
    last_rotation_on=None``) purely from the persistence rule, so
    ``eligible_for_tilt`` answers "has the latest label persisted long enough
    on its own to justify an initial tilt", never "would a live deployment
    rotate right now" — the rotation-cap half of the gate cannot be evaluated
    without that missing state and is reported as such.
    """
    base = {
        "persistence_days_required": persistence_days,
        "min_days_between_rotations": min_days_between_rotations,
    }
    if not records:
        base["status"] = STATUS_EMPTY
        base["note"] = "no regime readings yet, so there is nothing for the hysteresis gate to evaluate"
        return base

    from allocator.errors import PolicyError
    from allocator.regime import HysteresisPolicy, RegimeObservation, resolve_regime

    # One observation per calendar day: resolve_regime requires strictly
    # increasing dates, and the journal's immutability discipline allows two
    # records to share an as_of (a later, better-informed belief about the
    # same period, regime_journal.py "Immutability discipline"). The later
    # known_ts wins here, for display only — this builder never writes back.
    by_day: "dict" = {}
    for record in records:
        by_day[record.as_of.date()] = record
    ordered_days = sorted(by_day)

    try:
        history = tuple(
            RegimeObservation(day, by_day[day].label, by_day[day].confidence)
            for day in ordered_days
        )
        policy = HysteresisPolicy(
            persistence_days=persistence_days,
            min_days_between_rotations=min_days_between_rotations,
        )
        decision = resolve_regime(history, policy=policy)
    except PolicyError as exc:
        base["status"] = STATUS_UNAVAILABLE
        base["note"] = (
            f"the hysteresis gate could not be evaluated over the regime journal "
            f"({type(exc).__name__})"
        )
        return base

    base["status"] = STATUS_LIVE
    base["days_persisted"] = decision.persisted_days
    base["eligible_for_tilt"] = decision.rotated
    base["reason"] = decision.reason
    if decision.candidate_regime is not None:
        base["candidate_regime"] = decision.candidate_regime
    if decision.effective_regime is not None:
        base["effective_regime"] = decision.effective_regime
    if not decision.rotated and decision.persisted_days < persistence_days:
        # A best-effort calendar-day estimate ASSUMING the streak continues
        # uninterrupted from here — not a trading-calendar-exact date, and
        # said so on the page rather than presented as a commitment.
        remaining = persistence_days - decision.persisted_days
        base["earliest_persistence_met_date"] = (
            ordered_days[-1] + timedelta(days=remaining)
        ).isoformat()
    return base


def _counterfactual_section(repo_root: "Path") -> "dict":
    """SPEC §11's mandatory dynamic-vs-static line, from a persisted journal.

    No such journal exists anywhere in the repo today (``allocator
    .counterfactual`` computes the walk-forward comparison on demand and
    keeps no record of it) — see ``COUNTERFACTUAL_JOURNAL_PATH``. Honest-empty
    until one is written.
    """
    path = repo_root / COUNTERFACTUAL_JOURNAL_PATH
    empty = {"series": []}
    if not path.is_file():
        return {
            "status": STATUS_EMPTY,
            "note": (
                "no counterfactual journal yet — the dynamic-vs-static comparison "
                "(allocator.counterfactual.compare_dynamic_vs_static) runs on demand from live "
                "pod track records and nothing persists its output yet"
            ),
            **empty,
        }
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        rows = [json.loads(line) for line in lines]
    except (OSError, ValueError) as exc:
        return {
            "status": STATUS_UNAVAILABLE,
            "note": f"the counterfactual journal could not be read ({type(exc).__name__})",
            **empty,
        }

    cleaned = []
    for row in rows:
        if not isinstance(row, collections.abc.Mapping) or not set(_COUNTERFACTUAL_ROW_FIELDS) <= set(row):
            return {
                "status": STATUS_UNAVAILABLE,
                "note": "the counterfactual journal has a malformed row (missing a required field)",
                **empty,
            }
        cleaned.append({field: row[field] for field in _COUNTERFACTUAL_ROW_FIELDS})

    if not cleaned:
        return {
            "status": STATUS_EMPTY,
            "note": "the counterfactual journal exists and holds no rows yet",
            **empty,
        }
    return {
        "status": STATUS_LIVE,
        "series": cleaned,
        "gap": cleaned[-1]["dynamic_minus_static"],
    }


def build_observatory(ctx: ExportContext) -> Snapshot:
    """The Observatory page: the tilt table, the regime, the hysteresis gate,
    the counterfactual — SPEC §11 "Regime rotation" and §14 Observatory page.

    The tilt table comes straight from RULES.md §5 (never retyped — its
    numbers are pre-registration placeholders until a Phase 7 amendment, and
    this snapshot says so rather than presenting them as final). The regime
    reading and the hysteresis gate's state come from
    ``observatory.regime_journal`` — empty today, since nothing has run the
    engine on recorded data yet. The counterfactual line comes from a journal
    that does not exist anywhere in the repo yet (see
    ``COUNTERFACTUAL_JOURNAL_PATH``); this only makes the page ready to
    render it the day one is written — it does not create that journal.
    """
    source = (
        "RULES.md §5 (tilt table + hysteresis text); observatory.regime_journal.RegimeJournal; "
        f"a counterfactual journal at {COUNTERFACTUAL_JOURNAL_PATH} where one exists"
    )
    empty_data = {
        "tilt_table": {"rows": []},
        "regime": {},
        "hysteresis": {},
        "counterfactual": {"series": []},
    }
    try:
        tilt = local_sources.read_regime_tilt_table(ctx.repo_root)
    except SourceUnavailable as exc:
        return _unavailable("observatory", source, str(exc), empty_data)

    if not tilt["rows"]:
        return Snapshot(
            name="observatory",
            status=STATUS_EMPTY,
            source=source,
            data=empty_data,
            note="RULES.md §5 was read and carries no tilt table rows yet",
        )

    # The tilt table above is real content read from a file that is always in
    # the checkout, so a failure below must never blank it: `regime` and
    # `hysteresis` degrade to their own "unavailable" sections while the tilt
    # table and the top-level status stand — the same per-section honesty
    # `datasets.json` (D-154) and `cornucopia.json`'s per-feed rows already
    # practise inside one `live` envelope.
    try:
        from observatory.regime_journal import RegimeJournal
    except Exception as exc:  # noqa: BLE001 - observatory/ may be uninstallable here
        unavailable_note = (
            f"the Observatory regime journal is not importable here ({type(exc).__name__})"
        )
        regime = {"status": STATUS_UNAVAILABLE, "note": unavailable_note}
        hysteresis = {
            "status": STATUS_UNAVAILABLE,
            "note": unavailable_note,
            "persistence_days_required": tilt["persistence_days_required"],
            "min_days_between_rotations": tilt["min_days_between_rotations"],
        }
        records: "Sequence[Any]" = ()
    else:
        journal = RegimeJournal(ctx.repo_root / "data" / "observatory" / "regime_readings.jsonl")
        regime = _regime_section(journal)
        records = ()
        if regime["status"] == STATUS_LIVE:
            try:
                records = journal.records()
            except Exception:  # noqa: BLE001 - already reflected in `regime` above
                records = ()
        hysteresis = _hysteresis_section(
            records, tilt["persistence_days_required"], tilt["min_days_between_rotations"]
        )
    counterfactual = _counterfactual_section(ctx.repo_root)

    tilt_table: "dict" = {
        "rows": tilt["rows"],
        "persistence_days_required": tilt["persistence_days_required"],
        "min_days_between_rotations": tilt["min_days_between_rotations"],
        "max_rotations_per_window": tilt["max_rotations_per_window"],
        "is_placeholder": tilt["is_placeholder"],
    }
    if tilt["hysteresis_text"]:
        tilt_table["hysteresis_text"] = tilt["hysteresis_text"]
    if tilt["placeholder_note"]:
        tilt_table["placeholder_note"] = tilt["placeholder_note"]

    data = {
        "tilt_table": tilt_table,
        "regime": regime,
        "hysteresis": hysteresis,
        "counterfactual": counterfactual,
    }
    return Snapshot(
        name="observatory",
        rows_key="tilt_table.rows",
        status=STATUS_LIVE,
        source=source,
        data=data,
        as_of=regime.get("as_of") if regime.get("status") == STATUS_LIVE else None,
    )


#: Every source-fed builder, in the order the CLI reports them. ``arena_map``
#: and ``meta`` are derived from these and are built last, by the runner.
BUILDERS: "Sequence[Callable[[ExportContext], Snapshot]]" = (
    build_cornucopia,
    build_recorder,
    build_tributes,
    build_verdicts,
    build_factors,
    build_dsr,
    build_trials,
    build_calibration,
    build_fillsim,
    build_safeguards,
    build_spend,
    build_registry,
    build_datasets,
    build_observatory,
)
