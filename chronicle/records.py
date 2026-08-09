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
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence, Tuple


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

    @property
    def is_dead(self) -> bool:
        return self.status == "graveyard"

    @property
    def is_frozen(self) -> bool:
        return self.status == "cryo"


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
        id=row["id"],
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
    """
    verdicts_by_tribute: "dict[str, list[VerdictRecord]]" = {}
    for vrow in verdict_rows:
        v = verdict_from_row(vrow)
        verdicts_by_tribute.setdefault(v.tribute_id, []).append(v)

    entries = []
    for trow in tribute_rows:
        t = tribute_from_row(trow)
        vs = verdicts_by_tribute.get(t.id, [])
        vs_sorted = tuple(sorted(vs, key=lambda v: v.judged_at or "", reverse=True))
        entries.append(ChronicleEntry(tribute=t, verdicts=vs_sorted))
    return tuple(entries)
