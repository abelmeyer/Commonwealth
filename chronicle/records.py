"""Normalize raw ``tributes``/``verdicts`` rows into Chronicle's working types.

Input shape matches what :class:`intake.registrar.TributeRegistrar` writes
(the ``public.tributes`` row payload, SPEC §7 manifest frontmatter) and what
:class:`gamemaker.verdict.Verdict.to_dict` emits (the ``public.verdicts``
payload, SPEC §8 steps 2-6). This module never talks to a database or a file
— it only reshapes dicts that were already fetched, so it is testable with
plain literals and imports cleanly with no optional dependency.

Nothing here filters. A row with an unrecognized or missing field is kept
with that field ``None`` rather than dropped — silent omission is exactly
the failure mode this package exists to prevent (see the package docstring).

**Self-defense (turning-point C7).** Until this change the Chronicle's
completeness was a property of its *input*, not of the Chronicle: a death was
classified by ``tribute.status`` matching ``"graveyard"``/``"cryo"`` exactly,
which is case-sensitive, whitespace-sensitive and blind to what the verdict
itself said. It was safe only because ``public.tributes.status`` carries a
lowercase CHECK constraint one layer up (``docs/redteam-report.md`` §6), so a
miscased status could not be stored. That is a guarantee living in a different
system from the code that depends on it, and it evaporates the day entries are
built from raw manifest frontmatter, a second reader, or an import. Three
defenses now travel with the code:

* **Status is normalized here** (:func:`normalize_status`) — case and
  surrounding/internal whitespace — with the value exactly as recorded kept
  alongside it, so a miscased row is still classified *and* still visible as a
  data-quality problem rather than silently tidied.
* **The verdict is cross-checked** (:attr:`VerdictRecord.implied_disposition`),
  so a stale ``"judged"`` status sitting over a graveyard verdict cannot hide a
  death. Classification is a union: either source claiming a death is enough.
* **Rows are reconciled against entries** (:func:`build_entries`), so a row
  that would have been dropped — duplicate id, missing id — stops the build
  instead of vanishing from the log.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence, Tuple

from chronicle.errors import ChronicleReconciliationError

#: The two SPEC §9 deaths, spelled the way the manifest enum spells them.
GRAVEYARD = "graveyard"
CRYO = "cryo"

#: Every status that means "this tribute is on the kill list".
DEAD_STATUSES = frozenset({GRAVEYARD, CRYO})

#: The leading word of a ``gamemaker.verdict.Verdict.disposition``, mapped to
#: the death it names. Matched against the FIRST word only, never as a
#: substring, and the reason is in the real vocabulary: the cryochamber
#: disposition reads "cryochamber — statistical failure …; Graveyard-vs-
#: Cryochamber is the integrator's §9 call", so a substring search for
#: "graveyard" would classify that cryo verdict as a permanent death, and a
#: substring search over "no §9 death claimed on this evidence" would find a
#: death in a verdict explicitly declining to claim one.
_DISPOSITION_HEADS = {
    "graveyard": GRAVEYARD,
    "cryochamber": CRYO,
    "cryo": CRYO,
}

_FIRST_WORD_RE = re.compile(r"[a-z0-9]+")


def normalize_status(value: Any) -> Optional[str]:
    """Fold a status to its canonical spelling: ``"  Graveyard\\n"`` → ``"graveyard"``.

    Case and whitespace only. Synonyms are deliberately **not** mapped —
    "dead", "buried", "killed" stay unrecognized, because a synonym table is
    this package deciding what somebody else's word meant, and an unrecognized
    status is a visible anomaly (it renders as itself, and lands in the
    kill-list "unexpected status" section if it reaches one) whereas a wrong
    guess is an invisible one.

    Returns ``None`` for ``None`` and for a value that is empty once stripped:
    "no status recorded" and "status recorded as blank" are the same fact, and
    both are honestly ``None``.
    """
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    collapsed = " ".join(text.split())
    return collapsed.lower() or None


@dataclass(frozen=True)
class DeathRecord:
    """SPEC §7 manifest ``death:`` block. Present only for Graveyard tributes."""

    cause: Optional[str] = None
    date: Optional[str] = None
    prosecutor_memo: Optional[str] = None


@dataclass(frozen=True)
class CryoRecord:
    """SPEC §7 manifest ``cryo:`` block. Present only for Cryochamber tributes."""

    frozen: Optional[str] = None
    reasons: Tuple[str, ...] = ()
    revival_predicates: Tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class TributeRecord:
    """One row of ``public.tributes`` (SPEC §7 manifest), normalized.

    ``raw`` keeps the full original row so a renderer that needs a field this
    dataclass does not surface (e.g. ``capacity_estimate_usd``) can still
    reach it without this module growing a field for every manifest key.

    ``status`` is **normalized** (:func:`normalize_status`) by ``__post_init__``
    — on every construction path, not only :func:`tribute_from_row`, because a
    guarantee that depends on which constructor was used is not a guarantee.
    ``status_as_recorded`` keeps the source spelling verbatim, so the anomaly
    survives the fix: normalizing without recording what was normalized would
    swap a silent drop for a silent edit.
    """

    id: str
    name: Optional[str] = None
    district: Optional[str] = None
    family: Optional[str] = None
    author: Optional[str] = None
    status: Optional[str] = None
    mechanism: Optional[str] = None
    trials_at_entry: Optional[int] = None
    death: Optional[DeathRecord] = None
    cryo: Optional[CryoRecord] = None
    raw: Mapping[str, Any] = field(default_factory=dict)
    status_as_recorded: Optional[str] = None

    def __post_init__(self) -> None:
        if self.status_as_recorded is None:
            object.__setattr__(self, "status_as_recorded", self.status)
        object.__setattr__(self, "status", normalize_status(self.status))

    @property
    def status_was_normalized(self) -> bool:
        """True when the stored status was not already canonical.

        Not an error — the row is classified correctly either way — but it is a
        fact about the source worth publishing, since the only way a miscased
        status reaches here is a writer that bypassed the ``tributes.status``
        CHECK constraint.
        """
        return self.status_as_recorded is not None and self.status_as_recorded != self.status

    @property
    def is_dead(self) -> bool:
        return self.status == GRAVEYARD

    @property
    def is_frozen(self) -> bool:
        return self.status == CRYO

    @property
    def status_classification(self) -> Optional[str]:
        """``"graveyard"``/``"cryo"`` if this tribute's own status says so."""
        return self.status if self.status in DEAD_STATUSES else None


@dataclass(frozen=True)
class GateRecord:
    """One gate of a :class:`gamemaker.verdict.Verdict` (SPEC §8 steps 2-6)."""

    gate: str
    spec_step: Optional[int] = None
    status: str = "NOT_RUN"
    value: Optional[float] = None
    comparison: str = ""
    reason: str = ""
    threshold: Mapping[str, Any] = field(default_factory=dict)
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerdictRecord:
    """One row of ``public.verdicts`` (:meth:`gamemaker.verdict.Verdict.to_dict`).

    ``gates`` holds every gate the source verdict carried — this module never
    drops one, regardless of its status.
    """

    tribute_id: str
    status: Optional[str] = None
    disposition: Optional[str] = None
    n_trials: Optional[int] = None
    holdout: Optional[str] = None
    graduation_blocked_by: Tuple[str, ...] = ()
    gates: Tuple[GateRecord, ...] = ()
    judged_at: Optional[str] = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    def gate(self, name: str) -> Optional[GateRecord]:
        for g in self.gates:
            if g.gate == name:
                return g
        return None

    @property
    def raw_sharpe(self) -> Optional[float]:
        """Undeflated Sharpe, read from the ``dsr`` gate's detail (§8 step 3)."""
        dsr_gate = self.gate("dsr")
        if dsr_gate is None:
            return None
        value = dsr_gate.detail.get("sharpe")
        return float(value) if value is not None else None

    @property
    def deflated_sharpe(self) -> Optional[float]:
        """DSR, read from the ``dsr`` gate's own value (§8 step 3)."""
        dsr_gate = self.gate("dsr")
        return dsr_gate.value if dsr_gate is not None else None

    @property
    def implied_disposition(self) -> Optional[str]:
        """The death this verdict itself names, if it names one.

        ``gamemaker.verdict.Verdict.disposition`` is a sentence that *leads*
        with the outcome — "graveyard — PBO > 0.5 is permanent death …",
        "cryochamber — statistical failure …", "continues to SPEC §8 step 7 …",
        "not established — …". Only that leading word is read (see
        :data:`_DISPOSITION_HEADS` for why a substring search is wrong), and an
        unrecognized lead word yields ``None``: this cross-check exists to
        catch a death a status hid, so it may only ever *add* a death, never
        withdraw one on a guess about free text.
        """
        text = normalize_status(self.disposition)
        if text is None:
            return None
        head = _FIRST_WORD_RE.match(text)
        return _DISPOSITION_HEADS.get(head.group(0)) if head else None


@dataclass(frozen=True)
class ChronicleEntry:
    """One tribute plus every verdict on record for it, newest first.

    This is the unit every renderer in :mod:`chronicle.render` works over.
    ``verdicts`` may be empty — a hard-fail before ``judged`` (SPEC §8) or a
    tribute still ``draft``/``in_arena`` has a tribute record but no verdict
    yet, and the honesty property still requires it to appear.
    """

    tribute: TributeRecord
    verdicts: Tuple[VerdictRecord, ...] = ()

    @property
    def latest_verdict(self) -> Optional[VerdictRecord]:
        return self.verdicts[0] if self.verdicts else None

    @property
    def verdict_classification(self) -> Optional[str]:
        """The death named by the newest verdict that states a disposition at all.

        The newest *informative* verdict decides, and an older one is consulted
        only when the newer ones recorded no disposition text whatsoever. Two
        failures are being avoided at once. Reading only ``verdicts[0]`` would
        let a verdict row with an empty disposition column mask the judgment
        underneath it. Scanning all verdicts for any death, on the other hand,
        would mark a tribute that re-entered and was re-judged (SPEC §9 — every
        judgment is kept, none overwritten) as permanently dead on the strength
        of a superseded verdict, which is fabricating a death rather than
        preventing an omission.
        """
        for verdict in self.verdicts:
            if verdict.disposition is None or not str(verdict.disposition).strip():
                continue
            return verdict.implied_disposition
        return None

    @property
    def classification(self) -> Optional[str]:
        """``"graveyard"`` / ``"cryo"`` / ``None`` — the union of both sources.

        Either the tribute's own (normalized) status or its verdict's
        disposition claiming a death is enough to put it on the kill list.
        Graveyard wins a disagreement, because the two sections of the kill
        list are both *on* the kill list — nothing is hidden either way — and
        between "reported as permanently dead when it was frozen" and "reported
        as frozen when a verdict said permanently dead", only the second
        understates a death. The disagreement itself is never swallowed: see
        :attr:`status_disagreement`.
        """
        claims = {self.tribute.status_classification, self.verdict_classification}
        if GRAVEYARD in claims:
            return GRAVEYARD
        if CRYO in claims:
            return CRYO
        return None

    @property
    def status_disagreement(self) -> Optional[str]:
        """A sentence naming the status/verdict conflict, or ``None``.

        Fires only when the verdict names a death the status does not match —
        the ``"judged"``-status-over-a-graveyard-verdict vector from
        ``docs/redteam-report.md`` §6, and the graveyard/cryo mix-up. A verdict
        that names no death is not a disagreement: a graveyard tribute whose
        latest verdict passed the statistics was killed at SPEC §8 step 7 by
        the Prosecutor, which is the normal path, not an anomaly.
        """
        from_verdict = self.verdict_classification
        if from_verdict is None:
            return None
        from_status = self.tribute.status_classification
        if from_status == from_verdict:
            return None
        recorded = self.tribute.status_as_recorded
        return (
            f"verdict disposition says {from_verdict!r} but the tribute status is "
            f"{recorded!r}; reported as {self.classification!r} — the more severe of the two, "
            "because a status cannot retire a death a verdict recorded"
        )


def _death_from_row(data: Optional[Mapping[str, Any]]) -> Optional[DeathRecord]:
    if not data:
        return None
    return DeathRecord(
        cause=data.get("cause"),
        date=data.get("date"),
        prosecutor_memo=data.get("prosecutor_memo"),
    )


def _cryo_from_row(data: Optional[Mapping[str, Any]]) -> Optional[CryoRecord]:
    if not data:
        return None
    predicates = data.get("revival_predicates") or ()
    reasons = data.get("reasons") or ()
    return CryoRecord(
        frozen=data.get("frozen"),
        reasons=tuple(reasons),
        revival_predicates=tuple(predicates),
    )


def tribute_from_row(row: Mapping[str, Any]) -> TributeRecord:
    """Build a :class:`TributeRecord` from a ``public.tributes`` row.

    ``death``/``cryo`` are read from the row's own top-level keys if present
    (as :mod:`intake.registrar` would store them) and, failing that, from the
    embedded ``frontmatter`` mapping (SPEC §7's manifest shape), so this
    function works against either a flattened row or the raw manifest dict.
    """
    frontmatter = row.get("frontmatter") or {}
    return TributeRecord(
        # ``.get``, not ``[...]``: a row with no id is a reconciliation failure
        # with a message that says so (see :func:`build_entries`), not a bare
        # ``KeyError`` from three frames down.
        id=row.get("id"),
        name=row.get("name") or frontmatter.get("name"),
        district=row.get("district") or frontmatter.get("district"),
        family=row.get("family") or frontmatter.get("family"),
        author=row.get("author") or frontmatter.get("author"),
        status=row.get("status") or frontmatter.get("status"),
        mechanism=row.get("mechanism") or frontmatter.get("mechanism"),
        trials_at_entry=row.get("trials_at_entry") or frontmatter.get("trials_at_entry"),
        death=_death_from_row(row.get("death") or frontmatter.get("death")),
        cryo=_cryo_from_row(row.get("cryo") or frontmatter.get("cryo")),
        raw=row,
    )


def _gate_from_row(data: Mapping[str, Any]) -> GateRecord:
    return GateRecord(
        gate=data.get("gate", "?"),
        spec_step=data.get("spec_step"),
        status=data.get("status", "NOT_RUN"),
        value=data.get("value"),
        comparison=data.get("comparison", ""),
        reason=data.get("reason", ""),
        threshold=data.get("threshold") or {},
        detail=data.get("detail") or {},
    )


def verdict_from_row(row: Mapping[str, Any]) -> VerdictRecord:
    """Build a :class:`VerdictRecord` from a ``public.verdicts`` row.

    Every element of ``row["gates"]`` becomes a :class:`GateRecord` — none are
    filtered by status, so a FAIL gate is preserved exactly like a PASS one.
    """
    gates_data: Sequence[Mapping[str, Any]] = row.get("gates") or ()
    return VerdictRecord(
        tribute_id=row["tribute_id"],
        status=row.get("status"),
        disposition=row.get("disposition"),
        n_trials=row.get("n_trials"),
        holdout=row.get("holdout"),
        graduation_blocked_by=tuple(row.get("graduation_blocked_by") or ()),
        gates=tuple(_gate_from_row(g) for g in gates_data),
        judged_at=row.get("judged_at"),
        raw=row,
    )


def build_entries(
    tribute_rows: Sequence[Mapping[str, Any]],
    verdict_rows: Sequence[Mapping[str, Any]] = (),
) -> Tuple[ChronicleEntry, ...]:
    """Join tribute rows with their verdicts into one :class:`ChronicleEntry` each.

    Every tribute row produces exactly one entry, regardless of whether it has
    a verdict — this is the join the honesty property depends on: nothing in
    ``tribute_rows`` is ever dropped for lacking a match in ``verdict_rows``.
    Verdicts for a tribute are ordered newest-first by ``judged_at`` (rows
    without a timestamp sort last, stably).

    **Reconciled, not trusted (C7).** Rows in and entries out are counted, and
    ids are required to be present and unique. A duplicate id is not a harmless
    oddity here: downstream, ``chronicle.generator.generate`` keys pages by
    ``tributes/<id>.md``, so two rows sharing an id silently render as one page
    and one of the two tributes disappears from the log with no error anywhere.
    That is precisely the failure RULES §7 forbids, so it raises.
    """
    verdicts_by_tribute: "dict[str, list[VerdictRecord]]" = {}
    for vrow in verdict_rows:
        v = verdict_from_row(vrow)
        verdicts_by_tribute.setdefault(v.tribute_id, []).append(v)

    entries = []
    seen: "dict[str, int]" = {}
    duplicates: "list[str]" = []
    missing_ids: "list[int]" = []
    for position, trow in enumerate(tribute_rows):
        t = tribute_from_row(trow)
        if t.id is None or not str(t.id).strip():
            missing_ids.append(position)
        elif t.id in seen:
            duplicates.append(t.id)
        else:
            seen[t.id] = position
        vs = verdicts_by_tribute.get(t.id, [])
        vs_sorted = tuple(sorted(vs, key=lambda v: v.judged_at or "", reverse=True))
        entries.append(ChronicleEntry(tribute=t, verdicts=vs_sorted))

    if missing_ids:
        raise ChronicleReconciliationError(
            f"{len(missing_ids)} tribute row(s) at position(s) {missing_ids} carry no id; "
            "an unidentified row cannot be reconciled against the rendered log, and a page "
            "it shared with another row would overwrite one of them"
        )
    if duplicates:
        raise ChronicleReconciliationError(
            f"duplicate tribute id(s) {sorted(set(duplicates))} in {len(tribute_rows)} source "
            "rows: each renders to the same tributes/<id>.md page, so one of every pair would "
            "be dropped from the Chronicle without an error. Fix the source rows"
        )
    if len(entries) != len(tribute_rows):  # pragma: no cover - loop is 1:1 by construction
        raise ChronicleReconciliationError(
            f"{len(tribute_rows)} tribute rows produced {len(entries)} entries; the join "
            "dropped a row"
        )
    return tuple(entries)
