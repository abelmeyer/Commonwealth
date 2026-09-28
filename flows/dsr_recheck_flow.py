"""The DSR standing re-check (SPEC §16 standing loops, RULES §2, D-137's C22).

RULES §2 makes ALIVE conjunctive on "DSR >= 0.80 with N = full MLflow trial
count for its family+district scope" — a STANDING condition, not a one-time
check. ``gamemaker.gauntlet`` resolves N once, at judgment, and nothing before
this module re-checked it: every later trial anyone spends in the same
family+district scope raises N (D-003: the bar rises with every trial) and
can silently push an already-judged tribute below 0.80 with no new evidence
about the tribute itself. D-137 declined every alternative that would hide
that ("N counts passes only", "freeze the bar at judgment-time N") and
chartered this nightly sweep instead: read what a tribute was judged on, read
today's N, and say plainly whether the bar it cleared still holds.

**What "recompute" can honestly mean here, and why.** ``gamemaker.deflation``
is fixed math this module CALLS and never reimplements (CLAUDE.md). Every
public entry point that produces a DSR —
:func:`gamemaker.deflation.deflated_sharpe_ratio` and
:func:`gamemaker.deflation.probabilistic_sharpe_ratio` — takes the tribute's
full per-period returns series, because the skew/kurtosis-adjusted PSR
formula needs it, not just the summary Sharpe. Investigated before writing a
line of this module: ``funnel.store.SupabaseArtifactStore`` writes
``verdict.to_dict()`` (the DSR gate's ``detail`` — ``sharpe``, ``skew``,
``kurtosis``, ``n_obs``, ``sr_variance``, ``sr_star``, ``dsr`` — all summary
statistics) into ``public.verdicts.stats``, and
``capitol.export.readers.CapitolReader.verdicts()`` (the same reader the
Capitol exporter uses, per this track's charter) reads exactly that back.
**Until D-198 nowhere in this repository was the raw returns series
persisted.** (Since D-198 the funnel files it under ``stats["dsr_returns"]``
through ``funnel/dsr_returns.py``, and the production source below decodes it —
fail-closed: a payload that does not re-score to its own verdict is reported
unreadable. Tributes judged before D-198 stay unreadable.) So this
module's :class:`~flows.contracts.JudgedTributeSource` carries an optional
``returns`` field precisely so its logic is real and testable (the fixture
tests supply a genuine returns series and this module calls the genuine
``gamemaker.deflation`` functions on it, exactly as SPEC intends), but the
wired production source honestly reports ``returns`` absent for every
tribute today. **Per the hard fail-closed rule this track was chartered
under, "returns unreadable" is reported and the tribute is never re-scored —
not frozen, not waved through.** A future track that persists the returns
series (or a compact reproducible summary the deflation math can consume
without inventing a formula outside ``gamemaker/deflation.py``) turns this
from an honest no-op into a real nightly re-score with no change to this
module's logic. This is flagged in ``docs/decisions-inbox/w10.md`` (D-185)
rather than worked around.

**What "move to the Cryochamber" can honestly mean here, and why.** A
tribute's Cryochamber status, as ``lifecycle.warden.CryochamberRegistry``
reads it, lives in the tribute's own committed manifest frontmatter — a
pre-registration artifact this track is explicitly forbidden to edit (D-155:
"a predicate read from a manifest is in git ... changing it is a reviewable
diff"). So a decayed tribute here is moved the way D-155 already describes
the two stores dividing the work: "the manifest says what would thaw a
tribute, the database says what happened." This module validates the step
through ``lifecycle.states.transition`` (the existing lifecycle API — the
one thing this module is permitted to move a tribute's state through) and
records the resulting :class:`~lifecycle.states.Transition` as a
``lifecycle_events`` row with reason ``dsr_decay``, exactly like
``funnel.store.SupabaseArtifactStore._file_lifecycle_events`` already records
every other transition. A human still has to commit the manifest edit
(``status: cryo`` plus a ``cryo:`` block carrying this run's revival
predicate) before ``CryochamberRegistry``/the Warden will ever see the
tribute as frozen — this module says so in its alert rather than pretending
the lifecycle_events row alone completes the move.

**The revival predicate this module writes is honest about being unwired.**
It names the metric ``dsr_at_current_n >= 0.80``. ``lifecycle.predicates``
has no :class:`~lifecycle.predicates.ReadingSource` for that metric today
(D-155 lists exactly this gap for Cornucopia-side metrics: "they are not
faked, so a predicate naming one fails closed and says which metric it
was"). Until one exists, the Warden's nightly sweep will raise
``MissingReadingError`` for this predicate and the tribute stays frozen —
loud and recoverable, never silently treated as satisfied.

Per-tribute isolation, mirroring every other loop in this package: an
unreadable or malformed tribute is recorded as ``result.unreadable`` and the
sweep continues, but — deliberately stricter than ``flows/bench_flow.py`` and
matching ``flows/reconcile_flow.py`` instead — **any unreadable tribute makes
the whole run non-``ok``.** An "I could not tell" on a safety bar is not a
degraded-but-fine night; RULES §2 is the whole reason this project can be
trusted with the word "discovery", and a sweep that shrugged off one
unreadable tribute as a partial success would be exactly the "a tribute
whose N or returns cannot be read is reported, never re-scored as passing"
rule leaking through the back door of the exit code.

Alerts are one-way (``flows/__init__.py`` invariant 2) and nothing here
touches the recorder (invariant 1) or writes an order, allocation or risk
config (invariant 3) — the only state this module ever moves is a tribute's
lifecycle status, through ``lifecycle.states.transition``.

``python -m flows.dsr_recheck_flow`` is the standing-unit entry point
(``deploy/commonwealth-dsr-recheck.{service,timer}``): see :func:`_main` /
:func:`_run_cli` for the CLI and its exit-code contract, and
:class:`DsrRecheckFlowConfig` for the environment it reads.
"""
from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from gamemaker.deflation import PASS_BAR, deflated_sharpe_ratio
from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate
from lifecycle.states import transition
from lifecycle.taxonomy import validate_cryochamber_reason

from .artifacts import iso_utc, omit_none, persist_or_alert
from .contracts import (
    Alerter,
    ArtifactSink,
    Clock,
    JudgedTributeSource,
    LifecycleEventSink,
    ScopedTrialCounter,
    utc_now,
)
from .skeleton import LoopMeta

log = logging.getLogger("flows.dsr_recheck")


class DsrRecheckFlowConfig(BaseSettings):
    """Runtime configuration for ``python -m flows.dsr_recheck_flow`` — same
    pydantic-settings pattern as ``flows.bench_flow.BenchFlowConfig``.

    ``home_node`` (D-207): set ``DSR_RECHECK_HOME_NODE=true`` on the machine
    that holds District 2's returns files. There a missing file is a real
    fault (unreadable, fail-closed); elsewhere (the droplet) it is the
    expected "returns held on the home node" report.
    """

    model_config = SettingsConfigDict(env_prefix="DSR_RECHECK_", env_file=".env", extra="ignore")

    slack_webhook_url: Optional[str] = Field(default=None)
    home_node: bool = Field(default=False)
    home_returns_root: Optional[str] = Field(default=None)

DSR_RECHECK_LOOP = LoopMeta(
    name="dsr-standing-recheck",
    spec_ref="RULES §2 (DSR is a standing condition), D-137 (work item C22)",
    # Nightly, after the Warden sweep (04:00 UTC) — a tribute the Warden just
    # revived tonight should not be re-frozen by a re-check reading a stale N
    # in the same run.
    schedule="30 4 * * *",
    depends_on=("nightly-warden",),
)

#: Artifact name under ``data/flows/`` (``flows.artifacts``), same directory
#: bench/reconcile persist theirs in.
ARTIFACT_NAME = "dsr_recheck"

#: SPEC §2's standing rule, restated on every run so the record explains
#: itself without a reader having to already know D-137.
ACTION_TAKEN = (
    "re-reads each judged tribute's stored verdict, re-reads N for its "
    "family+district scope, and recomputes DSR only when the tribute's "
    "per-period returns are available; a tribute that no longer clears is "
    "moved to the Cryochamber (reason dsr_decay) via lifecycle.states — a "
    "human still commits the manifest edit that lets the Warden see it as "
    "frozen"
)

REASON_DSR_DECAY = "dsr_decay"
PREDICATE_METRIC = "dsr_at_current_n"

# Per-tribute outcome statuses.
STATUS_CLEARS = "clears"  # recomputed DSR still >= PASS_BAR
STATUS_DECAYED = "decayed"  # recomputed DSR < PASS_BAR; moved to cryo
STATUS_UNREADABLE = "unreadable"  # N or returns could not be read/recomputed; fail-closed
#: D-207: a licensed district's series lives on the home node and this machine
#: is not it. Reported, not re-scored, and NOT a failed night — the re-check
#: for that tribute runs where the file is.
STATUS_HELD_AT_HOME = "held_on_home_node"
STATUS_ERROR = "error"  # genuinely unexpected; makes run_once raise


@dataclass(frozen=True)
class RecheckOutcome:
    """One tribute's standing re-check, at this run."""

    tribute_id: str
    status: str
    family: Optional[str] = None
    district: Optional[str] = None
    n_at_judgment: Optional[int] = None
    dsr_at_judgment: Optional[float] = None
    n_today: Optional[int] = None
    dsr_today: Optional[float] = None
    still_clears: Optional[bool] = None
    frozen: bool = False
    detail: Optional[str] = None

    def as_record(self) -> "dict[str, Any]":
        return omit_none(
            {
                "tribute_id": self.tribute_id,
                "status": self.status,
                "family": self.family,
                "district": self.district,
                "n_at_judgment": self.n_at_judgment,
                "dsr_at_judgment": self.dsr_at_judgment,
                "n_today": self.n_today,
                "dsr_today": self.dsr_today,
                "still_clears": self.still_clears,
                "frozen": self.frozen,
                "detail": self.detail,
            }
        )


@dataclass(frozen=True)
class DsrRecheckResult:
    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    outcomes: "tuple[RecheckOutcome, ...]" = field(default_factory=tuple)
    persisted_path: Optional[str] = None
    persist_error: Optional[str] = None

    @property
    def clears(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_CLEARS)

    @property
    def decayed(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_DECAYED)

    @property
    def frozen(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.frozen)

    @property
    def unreadable(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_UNREADABLE)

    @property
    def held_at_home(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_HELD_AT_HOME)

    @property
    def failed(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_ERROR)

    @property
    def ok(self) -> bool:
        """Stricter than ``flows.bench_flow``, matching ``flows.reconcile_flow``:
        an unreadable tribute is never scored as a fine night on a safety bar.
        """
        return not (self.unreadable or self.failed)

    def summary(self) -> str:
        return (
            f"DSR re-check @ {self.ran_at}: {len(self.outcomes)} judged tribute(s), "
            f"{len(self.clears)} still clear, {len(self.decayed)} decayed "
            f"({len(self.frozen)} moved to cryo), {len(self.unreadable)} unreadable, "
            f"{len(self.failed)} failed"
            + (
                f", {len(self.held_at_home)} held on the home node"
                if self.held_at_home
                else ""
            )
        )

    def render(self) -> str:
        lines = [self.summary(), ""]
        for outcome in self.outcomes:
            head = f"  - {outcome.tribute_id}: {outcome.status}"
            if outcome.n_at_judgment is not None and outcome.n_today is not None:
                head += f" (N {outcome.n_at_judgment} -> {outcome.n_today})"
            lines.append(head)
            if outcome.detail:
                lines.append(f"      {outcome.detail}")
        lines.append("")
        lines.append(f"Action taken by this loop: {ACTION_TAKEN}.")
        return "\n".join(lines)

    def artifact_data(self) -> "dict[str, Any]":
        stamp = iso_utc(self.ran_at)
        return {
            "date": stamp[:10],
            "checked_at": stamp,
            "action_taken": ACTION_TAKEN,
            "clears": list(self.clears),
            "decayed": list(self.decayed),
            "frozen": list(self.frozen),
            "unreadable": list(self.unreadable),
            "held_on_home_node": list(self.held_at_home),
            "failed": list(self.failed),
            "rows": [o.as_record() for o in self.outcomes],
            "rendered_report": self.render(),
        }

    def artifact_status(self) -> "tuple[str, Optional[str]]":
        if self.outcomes:
            return "live", None
        return "empty", (
            "no tribute is currently judged/ALIVE — the standing re-check has nothing "
            "to compare tonight"
        )


class DsrRecheckError(RuntimeError):
    """Raised by :func:`run_once` (not :func:`recheck_batch`) when one or more
    tributes were unreadable or failed unexpectedly, after every tribute was
    given a turn.
    """

    def __init__(self, result: DsrRecheckResult) -> None:
        super().__init__(
            f"{len(result.unreadable)} tribute(s) unreadable, {len(result.failed)} failed "
            f"unexpectedly during the DSR standing re-check: "
            f"{result.unreadable + result.failed}"
        )
        self.result = result


def recheck_batch(
    source: JudgedTributeSource,
    trial_counter: ScopedTrialCounter,
    alerter: Alerter,
    *,
    lifecycle_sink: Optional[LifecycleEventSink] = None,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> DsrRecheckResult:
    """One nightly pass. Never raises on a per-tribute failure — collects it
    into an outcome and continues. Use :func:`run_once` to turn a non-empty
    ``unreadable``/``failed`` into a hard failure for Prefect.
    """
    ran_at = clock()
    frozen_on = iso_utc(ran_at)[:10]
    outcomes = tuple(
        _recheck_one(row, trial_counter, lifecycle_sink=lifecycle_sink, frozen_on=frozen_on)
        for row in source.judged_tributes()
    )

    result = DsrRecheckResult(ran_at=ran_at, outcomes=outcomes)

    if store is not None:
        status, note = result.artifact_status()
        path, error = persist_or_alert(
            store,
            alerter,
            ARTIFACT_NAME,
            result.artifact_data(),
            ran_at=ran_at,
            status=status,
            source="flows.dsr_recheck_flow.recheck_batch (RULES §2, D-137 C22)",
            what="The DSR standing re-check",
            note=note,
        )
        result = replace(result, persisted_path=path, persist_error=error)

    _alert(result, alerter)
    return result


def _recheck_one(
    row: "Mapping[str, Any]",
    trial_counter: ScopedTrialCounter,
    *,
    lifecycle_sink: Optional[LifecycleEventSink],
    frozen_on: str,
) -> RecheckOutcome:
    """One tribute, fully isolated: nothing it raises escapes this function."""
    tribute_id = row.get("tribute_id")
    family = row.get("family")
    district = row.get("district")
    n_then = row.get("n_trials")
    dsr_then = row.get("dsr")

    if not tribute_id:
        return RecheckOutcome("<unknown>", STATUS_UNREADABLE, detail="row has no tribute_id")
    if not family or not district:
        return RecheckOutcome(
            tribute_id,
            STATUS_UNREADABLE,
            detail=f"no family/district on the stored verdict (family={family!r}, district={district!r})",
        )
    if n_then is None or dsr_then is None:
        return RecheckOutcome(
            tribute_id,
            STATUS_UNREADABLE,
            family=family,
            district=district,
            detail="no stored N or DSR at judgment for this tribute — cannot compare",
        )

    try:
        n_today = int(trial_counter.trial_count(family=family, district=district))
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("dsr recheck: trial count unreadable for %s", tribute_id)
        return RecheckOutcome(
            tribute_id,
            STATUS_UNREADABLE,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            detail=f"trial count for {family}/{district} unreadable: {exc!r}",
        )

    returns = row.get("returns")
    detail = row.get("dsr_detail") or {}
    sr_variance = detail.get("sr_variance")

    if returns is None and row.get("returns_held_at_home"):
        return RecheckOutcome(
            tribute_id,
            STATUS_HELD_AT_HOME,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            n_today=n_today,
            detail="returns held on the home node — re-check runs there (D-207)",
        )

    if returns is None or sr_variance is None:
        return RecheckOutcome(
            tribute_id,
            STATUS_UNREADABLE,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            n_today=n_today,
            detail=(
                (row.get("returns_note") or "per-period returns are not available for this tribute")
                + "; DSR cannot be recomputed and is reported, not re-scored"
            ),
        )

    try:
        result = deflated_sharpe_ratio(returns, n_trials=n_today, sr_variance=float(sr_variance))
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("dsr recheck: gamemaker.deflation refused to recompute %s", tribute_id)
        return RecheckOutcome(
            tribute_id,
            STATUS_UNREADABLE,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            n_today=n_today,
            detail=f"gamemaker.deflation.deflated_sharpe_ratio refused: {exc!r}",
        )

    dsr_today = float(result.dsr)
    still_clears = dsr_today >= PASS_BAR

    if still_clears:
        return RecheckOutcome(
            tribute_id,
            STATUS_CLEARS,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            n_today=n_today,
            dsr_today=dsr_today,
            still_clears=True,
        )

    try:
        frozen = _freeze(
            tribute_id,
            dsr_today=dsr_today,
            frozen_on=frozen_on,
            lifecycle_sink=lifecycle_sink,
        )
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("dsr recheck: could not freeze decayed tribute %s", tribute_id)
        return RecheckOutcome(
            tribute_id,
            STATUS_ERROR,
            family=family,
            district=district,
            n_at_judgment=int(n_then),
            dsr_at_judgment=float(dsr_then),
            n_today=n_today,
            dsr_today=dsr_today,
            still_clears=False,
            detail=f"no longer clears (DSR {dsr_today:.4f} < {PASS_BAR}) but could not be "
            f"frozen: {exc!r}",
        )

    return RecheckOutcome(
        tribute_id,
        STATUS_DECAYED,
        family=family,
        district=district,
        n_at_judgment=int(n_then),
        dsr_at_judgment=float(dsr_then),
        n_today=n_today,
        dsr_today=dsr_today,
        still_clears=False,
        frozen=frozen,
        detail=(
            f"DSR decayed below {PASS_BAR} at N={n_today} (was {dsr_then:.4f} at N={n_then}); "
            "recorded as judged -> cryo (reason dsr_decay); a human must still commit the "
            "manifest edit (status: cryo, revival predicate dsr_at_current_n >= "
            f"{PASS_BAR}) before the Warden's nightly sweep can see this tribute as frozen"
        ),
    )


def _freeze(
    tribute_id: str,
    *,
    dsr_today: float,
    frozen_on: str,
    lifecycle_sink: Optional[LifecycleEventSink],
) -> bool:
    """Validate and record the ``judged -> cryo`` move. Returns whether a
    ``lifecycle_events`` row was actually written (False with no sink
    configured — the transition is still valid and reported, just not
    persisted).

    ``lifecycle.states.transition`` is the ONE call this module ever uses to
    move a tribute's lifecycle state — never a direct write to a status
    column, never a manifest edit. It raises
    :class:`~lifecycle.states.IllegalTransitionError` for a tribute this
    module should never have scoped in (only ``judged`` tributes are legal
    ``-> cryo``; this is defense in depth against a source that scoped in a
    ``victor``/``bench`` tribute, which decays through a different path this
    module does not implement).
    """
    validate_cryochamber_reason(REASON_DSR_DECAY)
    predicate = RevivalPredicate(metric=PREDICATE_METRIC, op=">=", value=PASS_BAR)
    CryoRecord(
        tribute_id=tribute_id,
        frozen=frozen_on,
        reasons=(REASON_DSR_DECAY,),
        predicates=(predicate,),
    )
    applied = transition("judged", "cryo")

    if lifecycle_sink is None:
        return False
    lifecycle_sink.record_transition(
        tribute_id,
        applied.from_status,
        applied.to_status,
        reason=REASON_DSR_DECAY,
        actor="warden",
    )
    return True


def _alert(result: DsrRecheckResult, alerter: Alerter) -> None:
    """One routine summary, plus one alert per class of thing a human has to
    look at. Fire-and-forget; nothing here can take an action beyond the one
    lifecycle_events row :func:`_freeze` already wrote.
    """
    if result.frozen:
        alerter.send(
            title="DSR standing re-check: tribute(s) no longer clear the bar",
            message=(
                f"{len(result.frozen)} tribute(s) recorded judged -> cryo (reason "
                f"dsr_decay): {', '.join(result.frozen)}. This is RECORDED in "
                "lifecycle_events only — a human must still commit the manifest edit "
                "(status: cryo, revival predicate dsr_at_current_n >= "
                f"{PASS_BAR}) before the Warden's nightly sweep will see it as frozen. "
                "See the artifact for each tribute's numbers."
            ),
            severity="warn",
        )
    if result.unreadable:
        alerter.send(
            title="DSR standing re-check: tribute(s) unreadable",
            message=(
                f"{len(result.unreadable)} judged tribute(s) could not be re-checked: "
                f"{', '.join(result.unreadable)}. Fail-closed (D-155's rule applied here): "
                "not re-scored as passing. See the artifact for each reason."
            ),
            severity="error",
        )
    if result.failed:
        alerter.send(
            title="DSR standing re-check: unexpected failure",
            message=(
                f"{len(result.failed)} tribute(s) failed unexpectedly (not a routine "
                f"unreadable): {', '.join(result.failed)}. See logs for tracebacks."
            ),
            severity="error",
        )
    alerter.send(title="DSR standing re-check", message=result.render(), severity="info")


def run_once(
    source: JudgedTributeSource,
    trial_counter: ScopedTrialCounter,
    alerter: Alerter,
    *,
    lifecycle_sink: Optional[LifecycleEventSink] = None,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> DsrRecheckResult:
    """:func:`recheck_batch` plus turning any unreadable/failed tribute into a
    hard failure (:class:`DsrRecheckError`) once every tribute has been
    checked — the same split as ``flows.reconcile_flow.sweep_once``/``run_once``.
    """
    result = recheck_batch(
        source, trial_counter, alerter, lifecycle_sink=lifecycle_sink, store=store, clock=clock
    )
    if not result.ok:
        raise DsrRecheckError(result)
    return result


def judged_row(
    tribute: "Mapping[str, Any]",
    verdict: "Mapping[str, Any]",
    stats: "Mapping[str, Any]",
    *,
    home_root: Any,
    home_node: bool = False,
) -> "dict[str, Any]":
    """One :class:`~flows.contracts.JudgedTributeSource` row from a stored
    tribute + verdict (``stats`` already JSON-decoded).

    D-198: the series rides ``stats["dsr_returns"]`` and
    ``funnel.dsr_returns.decode`` hands it back only when it re-scores to the
    verdict's own DSR at the judgment-time N. D-207: for a licensed district
    that key holds a values-free stub; the series is read from the home
    node's file (sha256 checked against the stub, then the same decode). No
    file on this machine means "held on the home node" — unless this machine
    IS the home node, where a missing file is unreadable.
    """
    from funnel.dsr_returns import STATS_KEY, decode, is_home_stub, read_home

    tribute_id = str(tribute.get("id") or verdict.get("tribute_id") or "")
    dsr_detail: "Mapping[str, Any]" = {}
    for gate in stats.get("gates") or ():
        if isinstance(gate, Mapping) and gate.get("gate") == "dsr":
            dsr_detail = gate.get("detail") or {}
            break

    payload = stats.get(STATS_KEY)
    held_at_home = False
    if is_home_stub(payload):
        returns, why_not, missing = read_home(payload, tribute_id=tribute_id, root=home_root)
        if missing and home_node:
            why_not = (
                "this is the home node and the returns file for this verdict is missing "
                f"(expected under {home_root}/{tribute_id}/) — fail-closed"
            )
        held_at_home = missing and not home_node
    else:
        returns, why_not = decode(payload)
    return {
        "tribute_id": tribute_id,
        "family": tribute.get("family"),
        "district": tribute.get("district"),
        "n_trials": verdict.get("n_trials"),
        "dsr": verdict.get("dsr"),
        "dsr_detail": dsr_detail,
        "returns": returns,
        "returns_note": why_not or None,
        "returns_held_at_home": held_at_home,
    }


def default_dependencies(config: Optional[DsrRecheckFlowConfig] = None):  # pragma: no cover - exercised only against real infra
    """Production dependency bundle.

    ``source`` wraps ``capitol.export.readers.CapitolReader`` — the same
    reader the Capitol exporter uses (this track's charter) — built lazily so
    a deployment DEFINITION touches no network (D-112). ``trial_counter``
    wraps ``cornucopia.trials.TrialRegistry``, imported lazily (MLflow is a
    services-node dependency). ``lifecycle_sink`` writes ``lifecycle_events``
    through the same client the reader opens.

    All three raise ``NotImplementedError``/``CredentialsNotConfigured`` on
    first use, not at construction, exactly like every other loop's
    ``default_dependencies`` in this package.
    """
    from cornucopia.recorder.alerts import SlackAlerter

    from .artifacts import ArtifactStore

    config = config if config is not None else DsrRecheckFlowConfig()
    from funnel.dsr_returns import DEFAULT_HOME_ROOT

    home_root = config.home_returns_root or DEFAULT_HOME_ROOT

    class _CapitolJudgedTributeSource:
        """Reads judged tributes + their verdicts through
        ``capitol.export.readers.CapitolReader`` — one source of truth with
        the Capitol exporter. ``returns`` is the D-198 payload decoded by
        ``funnel.dsr_returns.decode`` — ``None`` (with ``returns_note``
        saying why) whenever it is absent or does not reproduce the verdict.
        A District 2 verdict carries a values-free stub (D-207); see
        :func:`judged_row`.
        """

        def judged_tributes(self):
            from capitol.export.readers import CapitolReader, build_client

            reader = CapitolReader(build_client())
            tributes = {
                str(t["id"]): t
                for t in reader.tributes(status="judged")
                if t.get("id")
            }
            if not tributes:
                return []
            latest_verdict: "dict[str, Any]" = {}
            for verdict in reader.verdicts():
                tribute_id = str(verdict.get("tribute_id") or "")
                if tribute_id in tributes and tribute_id not in latest_verdict:
                    latest_verdict[tribute_id] = verdict  # newest first, already ordered

            rows = []
            for tribute_id, tribute in tributes.items():
                verdict = latest_verdict.get(tribute_id)
                if verdict is None:
                    continue
                stats = verdict.get("stats") or {}
                if isinstance(stats, str):
                    import json as _json

                    try:
                        stats = _json.loads(stats)
                    except ValueError:
                        stats = {}
                rows.append(
                    judged_row(
                        tribute,
                        verdict,
                        stats,
                        home_root=home_root,
                        home_node=bool(config.home_node),
                    )
                )
            return rows

    class _TrialRegistryCounter:
        def __init__(self) -> None:
            self._registry: Any = None

        def trial_count(self, *, family: str, district: str) -> int:
            if self._registry is None:
                from cornucopia.trials import TrialRegistry

                self._registry = TrialRegistry()
            return self._registry.trial_count(family=family, district=district)

    class _SupabaseLifecycleSink:
        """Appends one ``lifecycle_events`` row — the same table and shape
        ``funnel.store.SupabaseArtifactStore._file_lifecycle_events`` writes,
        never a second implementation of that write.
        """

        def __init__(self) -> None:
            self._client: Any = None

        def record_transition(
            self, tribute_id: str, from_status: str, to_status: str, *, reason: str, actor: str
        ) -> None:
            if self._client is None:
                from capitol.export.readers import build_client

                self._client = build_client()
            self._client.table("lifecycle_events").insert(
                {
                    "tribute_id": tribute_id,
                    "from_status": from_status,
                    "to_status": to_status,
                    "reason": reason,
                    "actor": actor,
                }
            ).execute()

    return {
        "source": _CapitolJudgedTributeSource(),
        "trial_counter": _TrialRegistryCounter(),
        "lifecycle_sink": _SupabaseLifecycleSink(),
        "alerter": SlackAlerter(config.slack_webhook_url),
        "store": ArtifactStore(),
    }


def dsr_recheck_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over :func:`run_once`."""
    return run_once(*args, **kwargs)


def _run_cli(deps: "dict[str, Any]") -> "tuple[int, str]":
    """Dependencies in, ``(exit code, one summary line)`` out — see
    ``flows.bench_flow._run_cli`` for why this is kept separate from
    :func:`_main`.

    Exit 0: the pass checked at least one judged tribute and every one was
    either still clearing or cleanly frozen for decaying. Exit 2: honestly
    nothing to do — no tribute is currently judged/ALIVE. Exit 1: the pass
    failed outright — an unbuilt production dependency raising
    ``NotImplementedError``/``CredentialsNotConfigured``, or one or more
    tributes unreadable/failed (:class:`DsrRecheckError` — fail-closed, never
    scored as a fine night).
    """
    try:
        result = run_once(
            deps["source"],
            deps["trial_counter"],
            deps["alerter"],
            lifecycle_sink=deps.get("lifecycle_sink"),
            store=deps.get("store"),
        )
    except (NotImplementedError, DsrRecheckError) as exc:
        return 1, f"dsr recheck flow FAILED: {exc}"
    except Exception as exc:  # noqa: BLE001 - CredentialsNotConfigured and similar
        return 1, f"dsr recheck flow FAILED: {exc!r}"

    status, note = result.artifact_status()
    if status == "empty":
        return 2, f"dsr recheck flow: nothing to do -- {note}"
    return 0, f"dsr recheck flow done: {result.summary()}"


def _main(argv: Optional["list[str]"] = None) -> int:  # pragma: no cover - exercised only as a systemd ExecStart; _run_cli carries the tested logic
    """Entry point for ``deploy/commonwealth-dsr-recheck.service`` (see
    ``deploy/``): one nightly DSR standing re-check pass, default (real)
    dependencies built from :class:`DsrRecheckFlowConfig`. See
    :func:`_run_cli` for the exit codes this returns.
    """
    parser = argparse.ArgumentParser(
        description="Nightly DSR standing re-check (RULES §2, D-137 C22)"
    )
    parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    code, line = _run_cli(default_dependencies(DsrRecheckFlowConfig()))
    (log.info if code == 0 else log.error)(line)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
