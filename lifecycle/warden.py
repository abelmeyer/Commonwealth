"""The Warden: nightly predicate evaluation over the Cryochamber (SPEC §9).

SPEC §9: "The Warden (nightly, Prefect): evaluates every cryo predicate
against Cornucopia + Observatory. Predicate trips → alert + automatic
re-entry to Arena."

``evaluate_cryo_record``/``warden_run`` are the pure function at the center
of that job — no Prefect, no scheduling, no alerting, no database I/O. A
caller assembles the current ``readings`` snapshot from
Cornucopia/Observatory and the list of ``CryoRecord``\\ s, calls
``warden_run``, and acts on the verdicts (fire the alert, call
``lifecycle.revival.revive`` for anything tripped).

:class:`CryochamberRegistry` is the one impure thing here: *which* tributes
are frozen right now. It satisfies ``flows.contracts.Registry`` and is what
``flows.warden.default_dependencies`` sweeps over. It reads the committed
tribute manifests (SPEC §7) — see the class docstring for why that source
and not Supabase.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional, Sequence, Tuple

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate, evaluate_predicate, predicate_from_mapping


@dataclass(frozen=True)
class WardenVerdict:
    """One tribute's nightly predicate check.

    ``tripped`` is True only when EVERY predicate on the record holds
    (SPEC §7's worked example freezes a tribute on two conditions that must
    clear together). ``satisfied``/``unsatisfied`` partition the record's
    predicates so a caller can explain a still-frozen tribute without
    re-evaluating anything.
    """

    tribute_id: str
    tripped: bool
    satisfied: Tuple[RevivalPredicate, ...]
    unsatisfied: Tuple[RevivalPredicate, ...]


def evaluate_cryo_record(record: CryoRecord, readings: Mapping[str, float]) -> WardenVerdict:
    """The Warden's check for a single frozen tribute."""
    satisfied = []
    unsatisfied = []
    for predicate in record.predicates:
        if evaluate_predicate(predicate, readings):
            satisfied.append(predicate)
        else:
            unsatisfied.append(predicate)
    return WardenVerdict(
        tribute_id=record.tribute_id,
        tripped=not unsatisfied,
        satisfied=tuple(satisfied),
        unsatisfied=tuple(unsatisfied),
    )


def warden_run(
    records: Sequence[CryoRecord], readings: Mapping[str, float]
) -> Tuple[WardenVerdict, ...]:
    """The nightly job: evaluate every frozen tribute against one readings
    snapshot.

    Every record is evaluated against the SAME ``readings`` mapping — the
    Warden runs once per night over the whole Cryochamber, not once per
    tribute against a bespoke fetch, so a metric outage is visible as an
    ``UnusableReadingError`` for every record that references it rather than
    silently skipping just one. An outage comes in two shapes and both raise:
    the metric is absent (``MissingReadingError``) or it is present but not a
    finite number (``UnmeasurableReadingError`` — NaN is what the analytics
    return when they cannot compute, and a bare comparison would answer
    False for five operators and True for ``!=``, tripping an all-``!=``
    record straight into the Arena on no data).
    """
    return tuple(evaluate_cryo_record(record, readings) for record in records)


# ---------------------------------------------------------------------------
# Which tributes are frozen: the Cryochamber registry (flows.contracts.Registry)
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]

_MANIFEST_NAME = re.compile(r"^T-\d+.*\.md$")
"""Manifests are ``T-0001-*.md``; family ``__init__.py`` files and README-style
notes share ``tributes/``, so the id prefix is the discriminator rather than
"every .md under tributes/". Same rule as ``capitol.export.local_sources``."""


class CryochamberError(RuntimeError):
    """The Cryochamber could not be read, so the sweep must not proceed.

    Raised by :meth:`CryochamberRegistry.list_cryo_tributes`, which means it
    propagates out of ``flows.warden.sweep_once`` entirely rather than being
    isolated to one tribute — deliberately. Per-tribute isolation answers
    "this tribute's reading failed"; this is "we do not reliably know which
    tributes are frozen", and sweeping a roster you cannot vouch for is how a
    tribute gets revived, or silently skipped, on a misread file. Nothing is
    revived and the run goes red.
    """


@dataclass(frozen=True)
class CryoTribute:
    """One frozen tribute as the Warden sweep sees it.

    Satisfies ``flows.contracts.CryoTribute`` (``id`` + ``revival_predicates``)
    and carries the rest of the manifest's cryo block so a caller — the
    reviver, an alert, the Capitol — never has to re-read the file.

    ``revival_predicates`` stays in its raw manifest shape (a list of
    ``{metric, op, value}`` dicts): that is exactly what
    ``flows.contracts.PredicateChecker.holds`` is typed to receive, and
    ``lifecycle.predicates.predicate_from_mapping`` is the single place that
    turns one into a validated :class:`RevivalPredicate`. :meth:`cryo_record`
    is the validated view when a caller wants one.
    """

    id: str
    revival_predicates: "list[dict[str, Any]]" = field(default_factory=list)
    frozen: Optional[str] = None
    reasons: Tuple[str, ...] = ()
    family: Optional[str] = None
    district: Optional[str] = None
    manifest_path: Optional[str] = None

    def predicates(self) -> Tuple[RevivalPredicate, ...]:
        """The manifest's predicates, validated. Raises on a malformed one."""
        return tuple(predicate_from_mapping(p) for p in self.revival_predicates)

    def cryo_record(self) -> CryoRecord:
        """This tribute as a validated :class:`~lifecycle.cryo.CryoRecord`.

        Raises ``ValueError`` for a cryo block that is not a legal record (no
        reason, no predicate, a malformed date) — the same refusals
        ``CryoRecord`` already makes, applied at the moment a caller needs a
        record rather than at listing time, so a tribute the sweep can still
        honestly report as "frozen, nothing machine-checkable" is not turned
        into a load-time crash.
        """
        return CryoRecord(
            tribute_id=self.id,
            frozen=self.frozen or "",
            reasons=tuple(self.reasons),
            predicates=self.predicates(),
        )


class CryochamberRegistry:
    """Every tribute currently in ``cryo`` status, read from the manifests.

    Satisfies ``flows.contracts.Registry``.

    **Why the committed manifests and not Supabase.** CLAUDE.md names Supabase
    the system-of-record for tributes, and it is — for *state* the system
    writes: verdicts, allocations, fills. But ``cryo.revival_predicates`` is
    not state; it is **pre-registration**. SPEC §7 puts it in the manifest's
    YAML frontmatter, ``tools.lint_manifests`` enforces its shape there, and
    RULES.md's whole doctrine is that a condition written down in advance and
    never tuned afterwards is the only kind worth acting on. A predicate read
    from a database row can be edited by anyone with the service key, at any
    time, leaving no trace; a predicate read from a manifest is in git, signed
    by a commit, and changing it is a reviewable diff. Since the one thing this
    registry feeds is an *automatic* re-entry that spends a RULES §7 trial, the
    tamper-evident source is the right one, and it is also the source
    ``mission_control/pages/cryochamber.py`` and the Capitol already read.

    Supabase remains the place the resulting status *change* is recorded. The
    two are not in conflict: the manifest says what would thaw a tribute, the
    database says what happened.

    **Construction touches nothing.** The manifests are read on each call to
    :meth:`list_cryo_tributes`, never at ``__init__`` (D-112: a deployment
    definition builds this object while merely describing a schedule), and
    nothing is cached — a manifest edited between sweeps is seen by the next
    one, which is the behaviour a nightly job wants.
    """

    def __init__(self, repo_root: "Optional[Path | str]" = None) -> None:
        self._repo_root = Path(repo_root) if repo_root is not None else REPO_ROOT

    @property
    def repo_root(self) -> Path:
        return self._repo_root

    @property
    def tributes_dir(self) -> Path:
        return self._repo_root / "tributes"

    def describe(self) -> str:
        return f"committed tribute manifests ({self.tributes_dir})"

    # ------------------------------------------------------------------ read

    def list_cryo_tributes(self) -> "list[CryoTribute]":
        """Every frozen tribute, ordered by id.

        An empty Cryochamber returns ``[]`` — the honest answer today, and not
        an error: nothing is frozen yet. A *missing* ``tributes/`` directory is
        an error, because "there is no tribute directory" and "no tribute is
        frozen" are different facts and only the second one is a quiet night
        (same distinction ``capitol.export.local_sources`` draws).

        A tribute whose cryo block carries no machine-checkable predicate is
        returned with an empty ``revival_predicates`` list, not dropped: the
        sweep already treats that as "never revives on its own" rather than a
        failure, and dropping it would hide a frozen tribute from the roster
        entirely.
        """
        if not self.tributes_dir.is_dir():
            raise CryochamberError(
                f"no tributes/ directory at {self.tributes_dir} — the Cryochamber cannot "
                "be enumerated, so this sweep cannot know what is frozen"
            )
        return sorted(self._read_all(), key=lambda t: t.id)

    def get(self, tribute_id: str) -> CryoTribute:
        """One frozen tribute by id. Raises :class:`CryochamberError` if it is
        not in the Cryochamber — including when it is a real tribute in some
        other status, because reviving something that is not frozen is not a
        thing this system does."""
        for tribute in self.list_cryo_tributes():
            if tribute.id == tribute_id:
                return tribute
        raise CryochamberError(
            f"{tribute_id!r} is not in the Cryochamber at {self.tributes_dir}"
        )

    # --------------------------------------------------------------- parsing

    def _manifest_paths(self) -> "list[Path]":
        return [p for p in sorted(self.tributes_dir.rglob("*.md")) if _MANIFEST_NAME.match(p.name)]

    def _read_all(self) -> "Iterator[CryoTribute]":
        from tools import lint_manifests as linter  # lazy: pulls pyyaml

        for path in self._manifest_paths():
            rel = path.relative_to(self._repo_root).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
                frontmatter = linter.parse_frontmatter(text)
            except (OSError, linter.ManifestError) as exc:
                # We cannot read this file's status, so we cannot rule out that
                # it is a frozen tribute. Refuse the whole roster rather than
                # skip it: a Cryochamber with an unreadable member is not a
                # Cryochamber we can sweep.
                raise CryochamberError(
                    f"tribute manifest {rel} could not be parsed: {exc}. Its status is "
                    "therefore unknown, and an unknown status could be 'cryo'"
                ) from exc

            if frontmatter.get("status") != "cryo":
                continue
            yield self._to_tribute(path, rel, frontmatter)

    def _to_tribute(self, path: Path, rel: str, frontmatter: "Mapping[str, Any]") -> CryoTribute:
        from intake.errors import IntakeRejected
        from intake.manifest import load_and_validate

        # Full SPEC §7 validation, but only for the manifests that claim to be
        # frozen — a half-finished draft elsewhere in tributes/ is not this
        # job's business and must not stop tonight's sweep.
        try:
            load_and_validate(path)
        except IntakeRejected as exc:
            raise CryochamberError(
                f"frozen tribute manifest {rel} does not pass tools.lint_manifests: {exc}. "
                "A manifest that fails intake cannot be the basis of an automatic "
                "re-entry to the Arena"
            ) from exc

        cryo = frontmatter.get("cryo") or {}
        if not isinstance(cryo, Mapping):
            raise CryochamberError(
                f"{rel}: status is 'cryo' but the cryo block is {type(cryo).__name__}, "
                "not a mapping (SPEC §7)"
            )
        raw_predicates = cryo.get("revival_predicates") or []
        if not isinstance(raw_predicates, Sequence) or isinstance(raw_predicates, (str, bytes)):
            raise CryochamberError(
                f"{rel}: cryo.revival_predicates must be a list of "
                "{{metric, op, value}} entries (SPEC §7)"
            )
        reasons = cryo.get("reasons") or ()
        if isinstance(reasons, (str, bytes)):
            reasons = (reasons,)

        tribute_id = str(frontmatter.get("id") or "").strip()
        if not tribute_id:
            raise CryochamberError(f"{rel}: frozen tribute has no id")

        return CryoTribute(
            id=tribute_id,
            revival_predicates=[dict(p) if isinstance(p, Mapping) else p for p in raw_predicates],
            frozen=str(cryo["frozen"]) if cryo.get("frozen") is not None else None,
            reasons=tuple(str(r) for r in reasons),
            family=frontmatter.get("family"),
            district=frontmatter.get("district"),
            manifest_path=rel,
        )
