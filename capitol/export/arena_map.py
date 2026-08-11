"""``arena_map.json`` — the landing page's data (CONTRACT §arena_map).

The Arena Map is a radial constellation (``docs/visual-layer.md`` §"The Arena
Map", operator idea #1, binding): the Cornucopia burning at the centre, nine
organ constellations in a ring, each a serif label plus a plain-language
sublabel, each clickable into its own page. This module derives it from the
snapshots the other builders just produced — it opens no file and queries
nothing itself, so the map can never disagree with the pages it links to.

**Dot semantics are the honest-empty language made visual**, and there is a
third state the reference image never had to express:

* ``filled``  — a real record exists. One dot, one record, no exceptions.
* ``accent``  — a real record touched in the last 24h (CONTRACT).
* ``hollow``  — a record slot that does not exist YET, carrying the milestone
  sentence that would fill it. A hollow dot is a promise, not a datum.
* **no dots at all**, zone ``state: "dark"`` — the zone's source could not be
  read. This is the state that matters. Drawing hollow "not yet" dots for a
  zone we cannot see would assert "there are no records here", which is exactly
  the unavailable → empty collapse CONTRACT rule 3 forbids, committed in
  pictures instead of numbers. A dark zone still shows its label, its
  milestone, and a note saying why it is dark — never hidden, never faked.

Recency (``accent``) is the one place the exporter is asked to do clock
arithmetic. It is computed against this export's own ``generated_at_utc``, not
against `now`, so a given (inputs, stamp) pair always yields the same file —
which is what keeps the determinism guard meaningful.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Mapping, Optional, Sequence, Tuple

from capitol.export.envelope import STATUS_LIVE, STATUS_UNAVAILABLE, Snapshot
from capitol.export.provenance import parse_utc

#: CONTRACT §arena_map: zone ids, in ring order. Not alphabetical — this is the
#: order a tribute travels through the season, which is what the ring depicts.
ZONE_ORDER = (
    "cornucopia_feeds",
    "arena",
    "gauntlet",
    "bench",
    "cryochamber",
    "graveyard",
    "victors_village",
    "observatory",
    "ledger",
)

ZONE_DARK = "dark"
ZONE_AWAITING = "awaiting"
ZONE_LIVE = "live"
ZONE_STATES = (ZONE_DARK, ZONE_AWAITING, ZONE_LIVE)

#: How many "not yet" slots an awaiting zone draws. Enough that the ring reads
#: as a constellation on day one rather than a blank circle; few enough that
#: nobody could mistake the hollow dots for a population count.
_AWAITING_SLOTS = 5

_RECENT = timedelta(hours=24)


def build_arena_map(snapshots: "Mapping[str, Snapshot]", generated_at_utc: str) -> Snapshot:
    """Derive the landing map from the other snapshots.

    Always ``live``: the map itself is real on day one — every zone exists,
    every zone says what it is and what would light it. What varies is the
    zones' states, never whether the page renders.

    No ``as_of``: the map is derived, so its as-of age is each source's, which
    the site reads from the file that zone links to. Stamping the build time
    here would put a second clock-derived value in the file and make the
    determinism guard weaker for no gain.
    """
    now = parse_utc(generated_at_utc)
    zones = [
        _feeds_zone(snapshots),
        _arena_zone(snapshots, now),
        _gauntlet_zone(snapshots, now),
        _roster_zone(
            snapshots, now,
            zone_id="bench",
            label="BENCH",
            sublabel="sound ideas, wrong season",
            tribute_status="bench",
            milestone=(
                "lights when a judged tribute is benched rather than killed — one the "
                "Gamemaker could not clear and the Prosecutor could not condemn"
            ),
        ),
        _roster_zone(
            snapshots, now,
            zone_id="cryochamber",
            label="CRYOCHAMBER",
            sublabel="frozen until the world changes",
            tribute_status="cryo",
            milestone=(
                "lights when a tribute is frozen with revival predicates attached — the "
                "conditions the world must meet before it thaws"
            ),
        ),
        _roster_zone(
            snapshots, now,
            zone_id="graveyard",
            label="GRAVEYARD",
            sublabel="every death, with its cause",
            tribute_status="graveyard",
            milestone=(
                "lights at the first death — one plaque per tribute, each naming a cause that "
                "was pre-committed in the manifest before the result was known"
            ),
        ),
        _roster_zone(
            snapshots, now,
            zone_id="victors_village",
            label="VICTORS' VILLAGE",
            sublabel="strategies trusted with money",
            tribute_status="victor",
            milestone=(
                "lights when a tribute clears every gate including the locked holdout AND the "
                "operator approves an allocation; nothing has been judged yet"
            ),
        ),
        _observatory_zone(snapshots, now),
        _ledger_zone(snapshots, now),
    ]
    data = {
        "center": _center(snapshots),
        "zones": zones,
        "legend": {
            "filled": "a real record",
            "hollow": "a slot that does not exist yet — its milestone says what fills it",
            "accent": "a real record touched in the last 24h",
            "dark": "the source could not be read — see the zone's note; NOT 'nothing here'",
        },
    }
    return Snapshot(
        name="arena_map",
        status=STATUS_LIVE,
        source="derived from the other snapshots in this export",
        data=data,
        rows_key="zones",
    )


# --------------------------------------------------------------------------
# Zone construction
# --------------------------------------------------------------------------


def _zone(
    zone_id: str,
    label: str,
    sublabel: str,
    state: str,
    milestone: str,
    dots: "Sequence[Mapping[str, Any]]" = (),
    note: "Optional[str]" = None,
) -> "dict":
    """One ring anchor. ``milestone`` is mandatory in every state.

    Even a live zone says what advances it next, so the map never has a corner
    that means something only to whoever wrote it.
    """
    if state not in ZONE_STATES:
        raise ValueError(f"{zone_id}: unknown zone state {state!r}")
    if not (milestone or "").strip():
        raise ValueError(f"{zone_id}: every zone names the milestone that advances it")
    if state == ZONE_DARK and dots:
        raise ValueError(
            f"{zone_id}: a dark zone must draw no dots — hollow dots would assert 'no records "
            "exist', which is the unavailable/empty collapse in visual form"
        )
    if state == ZONE_DARK and not (note or "").strip():
        raise ValueError(f"{zone_id}: a dark zone must say why it could not be read")
    zone = {
        "id": zone_id,
        "label": label,
        "sublabel": sublabel,
        "href": f"{zone_id}.html",
        "state": state,
        "milestone": milestone,
        "dots": [dict(dot) for dot in dots],
    }
    if note:
        # Extension beyond CONTRACT's zone keys: without it a dark zone shows
        # its milestone (what WOULD light it) and never says why it is dark,
        # which reads as "not started" rather than "not readable".
        zone["note"] = note
    return zone


def _dot(label: str, at: Any, now: Any, href: "Optional[str]" = None) -> "dict":
    """A filled dot, promoted to ``accent`` when its record is under 24h old."""
    kind = "filled"
    moment = parse_utc(at if isinstance(at, str) else None)
    if moment is not None and now is not None and (now - moment) <= _RECENT:
        kind = "accent"
    dot: "dict" = {"kind": kind, "label": label}
    if href:
        dot["href"] = href
    return dot


def _hollow(milestone: str, count: int = _AWAITING_SLOTS) -> "list[dict]":
    return [{"kind": "hollow", "label": "", "milestone": milestone} for _ in range(count)]


def _readable(snapshot: "Optional[Snapshot]") -> "Tuple[bool, Optional[str]]":
    """``(readable, why not)`` — the one question every zone asks its source."""
    if snapshot is None:
        return False, "the snapshot this zone reads was not produced by this export."
    if snapshot.status == STATUS_UNAVAILABLE:
        return False, snapshot.note
    return True, None


def _records(snapshot: "Optional[Snapshot]", key: str) -> "list":
    return list((snapshot.data or {}).get(key) or []) if snapshot else []


def _feeds_zone(snapshots: "Mapping[str, Snapshot]") -> "dict":
    milestone = (
        "lights while the recorder is up — one dot per audited feed in the most recent "
        "nightly QC report (run_qc.py writes them to data/qc/, which is not committed)"
    )
    snapshot = snapshots.get("cornucopia")
    readable, why = _readable(snapshot)
    if not readable:
        return _zone(
            "cornucopia_feeds", "CORNUCOPIA FEEDS", "the tape, audited nightly",
            ZONE_DARK, milestone, note=why,
        )
    feeds = _records(snapshot, "feeds")
    if not feeds:
        return _zone(
            "cornucopia_feeds", "CORNUCOPIA FEEDS", "the tape, audited nightly",
            ZONE_AWAITING, milestone, dots=_hollow(milestone),
        )
    dots = [
        {
            "kind": "filled" if not feed.get("gap_count") else "hollow",
            "label": f"{feed.get('venue')} {feed.get('channel')} {feed.get('symbol')}",
            "milestone": (
                "a gap or schema breach was found in this feed's last audited window"
                if feed.get("gap_count")
                else ""
            ),
        }
        for feed in feeds
    ]
    for dot in dots:
        if not dot["milestone"]:
            del dot["milestone"]
    return _zone(
        "cornucopia_feeds", "CORNUCOPIA FEEDS", "the tape, audited nightly",
        ZONE_LIVE, milestone, dots=dots,
    )


def _arena_zone(snapshots: "Mapping[str, Snapshot]", now: Any) -> "dict":
    milestone = (
        "lights when a tribute passes intake and is registered — a manifest becomes a "
        "competitor only when the operator runs the registrar, which spends a trial"
    )
    snapshot = snapshots.get("tributes")
    readable, why = _readable(snapshot)
    if not readable:
        return _zone("arena", "ARENA", "where tributes trade", ZONE_DARK, milestone, note=why)
    cards = _records(snapshot, "tributes")
    if not cards:
        return _zone(
            "arena", "ARENA", "where tributes trade", ZONE_AWAITING, milestone,
            dots=_hollow(milestone),
        )
    dots = [
        _dot(str(card.get("name") or card.get("id") or ""), card.get("created"), now)
        for card in cards
    ]
    return _zone("arena", "ARENA", "where tributes trade", ZONE_LIVE, milestone, dots=dots)


def _gauntlet_zone(snapshots: "Mapping[str, Snapshot]", now: Any) -> "dict":
    """Eight dots per judged tribute — one per SPEC §8 gate."""
    milestone = (
        "lights at the first judged tribute: eight gates in order, one dot each, coloured by "
        "PASS or FAIL"
    )
    snapshot = snapshots.get("verdicts")
    readable, why = _readable(snapshot)
    if not readable:
        return _zone(
            "gauntlet", "GAUNTLET", "eight gates, one verdict", ZONE_DARK, milestone, note=why
        )
    verdicts = _records(snapshot, "verdicts")
    if not verdicts:
        return _zone(
            "gauntlet", "GAUNTLET", "eight gates, one verdict", ZONE_AWAITING, milestone,
            dots=_hollow(milestone, 8),
        )
    dots = []
    for verdict in verdicts:
        for gate in verdict.get("gates") or ():
            dots.append(_dot(str(gate.get("gate") or ""), None, now))
    return _zone(
        "gauntlet", "GAUNTLET", "eight gates, one verdict", ZONE_LIVE, milestone, dots=dots
    )


def _roster_zone(
    snapshots: "Mapping[str, Snapshot]",
    now: Any,
    zone_id: str,
    label: str,
    sublabel: str,
    tribute_status: str,
    milestone: str,
) -> "dict":
    """A zone populated by tributes currently in one lifecycle status.

    Gated on the DATABASE being readable, not just the manifests: a manifest
    saying ``status: draft`` is the author's claim, while the roster of record
    is ``public.tributes``. With the database unreadable this zone is dark — a
    committed file cannot prove nobody died.
    """
    verdicts_readable, why = _readable(snapshots.get("verdicts"))
    if not verdicts_readable:
        return _zone(zone_id, label, sublabel, ZONE_DARK, milestone, note=why)
    tributes = snapshots.get("tributes")
    readable, why = _readable(tributes)
    if not readable:
        return _zone(zone_id, label, sublabel, ZONE_DARK, milestone, note=why)
    cards = [c for c in _records(tributes, "tributes") if c.get("status") == tribute_status]
    if not cards:
        return _zone(
            zone_id, label, sublabel, ZONE_AWAITING, milestone, dots=_hollow(milestone)
        )
    dots = [
        _dot(str(card.get("name") or card.get("id") or ""), card.get("created"), now)
        for card in cards
    ]
    return _zone(zone_id, label, sublabel, ZONE_LIVE, milestone, dots=dots)


def _observatory_zone(snapshots: "Mapping[str, Snapshot]", now: Any) -> "dict":
    """Regime readings — durable only inside a verdict's regime-split gate.

    Nothing in the repo persists an Observatory reading on its own (it computes
    on demand from caller-supplied frames), so the one place a regime LABEL
    becomes a record is the Gamemaker's regime-split gate. No verdict, no
    reading — and never a fabricated regime.
    """
    milestone = (
        "lights when a verdict records its regime-split gate; nothing persists a standalone "
        "regime reading yet, so the first one arrives with the first judgment"
    )
    snapshot = snapshots.get("verdicts")
    readable, why = _readable(snapshot)
    if not readable:
        return _zone(
            "observatory", "OBSERVATORY", "what regime we are in", ZONE_DARK, milestone, note=why
        )
    readings = [
        _dot("regime_splits", None, now)
        for verdict in _records(snapshot, "verdicts")
        for gate in (verdict.get("gates") or ())
        if gate.get("gate") == "regime_splits"
    ]
    if not readings:
        return _zone(
            "observatory", "OBSERVATORY", "what regime we are in", ZONE_AWAITING, milestone,
            dots=_hollow(milestone),
        )
    return _zone(
        "observatory", "OBSERVATORY", "what regime we are in", ZONE_LIVE, milestone, dots=readings
    )


def _ledger_zone(snapshots: "Mapping[str, Snapshot]", now: Any) -> "dict":
    """One dot per recorded month of spend; the D-012 gate rides along."""
    milestone = (
        "grows with every logged cost; the D-012 hardware gate trips only after three "
        "consecutive months above the LLM-spend threshold"
    )
    snapshot = snapshots.get("spend")
    readable, why = _readable(snapshot)
    if not readable:
        return _zone(
            "ledger", "LEDGER", "what the season costs", ZONE_DARK, milestone, note=why
        )
    months = _records(snapshot, "months")
    if not months:
        return _zone(
            "ledger", "LEDGER", "what the season costs", ZONE_AWAITING, milestone,
            dots=_hollow(milestone),
        )
    dots = [_dot(str(month.get("month") or ""), None, now) for month in months]
    return _zone("ledger", "LEDGER", "what the season costs", ZONE_LIVE, milestone, dots=dots)


def _center(snapshots: "Mapping[str, Snapshot]") -> "dict":
    """The particle burst: one mote per clean feed-day on record.

    ``motes`` is OMITTED — never ``0`` — when the QC directory cannot be read.
    Zero motes would draw an empty core and say "nothing has ever been
    recorded", when the truth is "this machine is not the recorder node".
    """
    center: "dict" = {
        "label": "Cornucopia",
        "sublabel": "the recorded tape",
        "href": "cornucopia.html",
        "milestone": (
            "thickens with every nightly QC report that comes back clean; reports are written "
            "by the recording node (run_qc.py) into data/qc/ and are not committed to git"
        ),
    }
    snapshot = snapshots.get("cornucopia")
    readable, why = _readable(snapshot)
    if not readable:
        center["state"] = ZONE_DARK
        center["note"] = why
        return center
    reports = _records(snapshot, "recent_reports")
    motes = sum(int(r.get("feed_count") or 0) for r in reports if r.get("ok"))
    center["state"] = ZONE_LIVE if motes else ZONE_AWAITING
    center["motes"] = motes
    if snapshot.note:
        center["note"] = snapshot.note
    return center
