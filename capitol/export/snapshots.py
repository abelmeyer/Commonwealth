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
import re
from dataclasses import dataclass, field
from datetime import datetime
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
    source = "ArcticDB store: data/arctic, newest row per feed"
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


#: Every source-fed builder, in the order the CLI reports them. ``arena_map``
#: and ``meta`` are derived from these and are built last, by the runner.
BUILDERS: "Sequence[Callable[[ExportContext], Snapshot]]" = (
    build_cornucopia,
    build_recorder,
    build_tributes,
    build_verdicts,
    build_factors,
    build_trials,
    build_calibration,
    build_fillsim,
    build_safeguards,
    build_spend,
    build_registry,
    build_datasets,
)
