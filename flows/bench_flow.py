"""Bench loop (SPEC §16 standing loops, SPEC §9, D-098) — daily review, wired.

``bench/`` is built and tested (Track AZ, merged D-113) and is deliberate
about one thing: *it does not schedule itself.* "No loop, no Prefect flow, no
cron — the same shape as ``lifecycle.warden``, which is the pure function at
the centre of a nightly job and not the job" (``bench/README.md``). This
module is that job. It is the only thing the Bench was missing to become part
of the daily cadence, and until it existed the shadow record was evidence
nobody read on any particular morning.

One pass, per benched tribute: read the tribute's recorded shadow days from
the journal, summarise them with ``bench.shadow_performance``, read that
summary against the operator's ``ExitPolicy`` with ``bench.review_bench``,
render the memo with ``bench.render_review``, and write the whole thing down.
Every number, every threshold and every sentence of judgment comes from
``bench/``; this module computes nothing about a strategy and re-implements
nothing.

**It does not shadow-trade.** Driving ``bench.ShadowRunner`` over a live
event stream needs a pre-trade gate, a paper adapter and a position book per
benched tribute — the Victors' Village execution shell, which does not exist
in this repo (the same Phase 5/7 gap ``flows/allocator_flow.py`` flags). So
this loop reviews the record that shadow trading produces; it is not the
thing that produces it, and :func:`default_dependencies` says so in the one
place a future wiring session will look.

**No default thresholds, ever** (D-098). ``policy`` is optional and there is
no default anywhere in this module. Without one, the loop still reads and
records every tribute's shadow performance and says, in the artifact and in
the alert, that no operator policy was stated and therefore no recommendation
was formed. That is the honest degradation: the evidence keeps accumulating
where it can be read, and nothing invents the number that would turn it into
a verdict.

Per-tribute isolation, mirroring ``flows/warden.py`` and
``flows/mentor_flow.py``: a refusal from ``bench/`` — an unreadable journal,
a record with a duplicate or out-of-order day, a policy the package rejects —
is ``bench/`` doing its job on that tribute, and it is recorded as that
tribute's outcome while the sweep continues. Only a genuinely unexpected
exception makes ``run_once`` raise, and only after every tribute has had its
turn, so one broken record can never hide the other tributes' outcomes.

Severities used here: ``info`` for the routine summary, ``warn`` when a human
decision is now waiting (an exit proposal, or evidence supporting
re-promotion), ``error`` for refusals and unexpected failures. (Note for a
future reader: ``cornucopia.recorder.alerts.SlackAlerter`` colours
``info``/``warn``/``risk`` and falls back to the ``info`` colour for anything
else, so the ``error`` severity used elsewhere in this package renders grey.
Left as-is here for consistency with the existing loops rather than changed
under this track.)

This module proposes nothing of its own and applies nothing at all: every
``BenchReview`` it produces carries ``action_taken`` = "none: this package
proposes, a human disposes", and this loop adds no path that could change
that. Alerts are one-way (``flows/__init__.py`` invariant 2) and nothing here
touches the recorder (invariant 1).

``python -m flows.bench_flow`` is the standing-unit entry point
(``deploy/commonwealth-bench.{service,timer}``): see :func:`_main` /
:func:`_run_cli` at the bottom of this module for the CLI and its exit-code
contract, and :class:`BenchFlowConfig` for the environment it reads.
"""
from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from bench.errors import BenchError
from bench.exit import RECOMMEND_EXIT, RECOMMEND_REPROMOTION, ExitPolicy, review_bench
from bench.performance import shadow_performance
from bench.report import render_review

from .artifacts import iso_utc, omit_none, persist_or_alert
from .contracts import Alerter, ArtifactSink, BenchRoster, Clock, ShadowRecordSource, utc_now
from .skeleton import LoopMeta

log = logging.getLogger("flows.bench")


class BenchFlowConfig(BaseSettings):
    """Runtime configuration for ``python -m flows.bench_flow`` — same
    pydantic-settings pattern as ``cornucopia.kalshi.config.KalshiPollerConfig``
    (prefix, ``.env``, unknown keys ignored). Read once at CLI/deployment-
    definition start; every function above takes its dependencies as call
    arguments and never reads the environment itself.

    Same two variables and same names :func:`default_dependencies` already
    read via raw ``os.environ`` before this class existed — centralizing them
    here just gives ``python -m flows.bench_flow`` one documented place to
    see what it reads, without changing behaviour.
    """

    model_config = SettingsConfigDict(env_prefix="BENCH_", env_file=".env", extra="ignore")

    journal_path: Path = Field(default=Path("data/bench/shadow.jsonl"))
    slack_webhook_url: Optional[str] = Field(default=None)

BENCH_LOOP = LoopMeta(
    name="bench-shadow-review",
    spec_ref="SPEC §16 (standing loops), SPEC §9 (the Bench), D-098 (exit hooks)",
    # Daily, after the nightly QC audit (03:30) and the Warden sweep (04:00),
    # before the morning report (07:00) — so a fresh exit proposal is already
    # written down by the time a human reads the day's first document.
    schedule="0 5 * * *",
    depends_on=("recorder-health", "nightly-qc"),
)

#: Artifact name under ``data/flows/`` (``flows.artifacts``).
ARTIFACT_NAME = "bench_review"

#: The sentence ``bench/`` puts on every review, repeated on the run as a
#: whole so the artifact cannot be read as a transition that happened.
ACTION_TAKEN = "none: this loop reads shadow records and files memos; a human decides every exit"

# Per-tribute outcome statuses.
STATUS_REVIEWED = "reviewed"  # days + an operator policy -> a recommendation
STATUS_RECORDED = "recorded"  # days, no policy -> performance only, no recommendation
STATUS_NO_RECORD = "no_record"  # benched, nothing recorded yet
STATUS_REFUSED = "refused"  # bench/ refused this record, and said why
STATUS_ERROR = "error"  # genuinely unexpected; makes run_once raise


@dataclass(frozen=True)
class BenchOutcome:
    """One benched tribute's result from one pass."""

    tribute_id: str
    status: str
    shadow_days: int = 0
    recommendation: Optional[str] = None
    detail: Optional[str] = None
    summary: Optional[str] = None
    memo: Optional[str] = None
    performance: Optional[Any] = None  # bench.ShadowPerformance
    review: Optional[Any] = None  # bench.BenchReview

    @property
    def proposes_exit(self) -> bool:
        return self.recommendation == RECOMMEND_EXIT

    @property
    def supports_repromotion(self) -> bool:
        return self.recommendation == RECOMMEND_REPROMOTION

    def as_record(self) -> "dict[str, Any]":
        """This tribute's slice of the durable artifact."""
        record: "dict[str, Any]" = omit_none(
            {
                "tribute_id": self.tribute_id,
                "status": self.status,
                "shadow_days": self.shadow_days,
                "action_taken": ACTION_TAKEN,
                "recommendation": self.recommendation,
                "detail": self.detail,
                "summary": self.summary,
                "memo": self.memo,
            }
        )
        if self.performance is not None:
            record["performance"] = _performance_record(self.performance)
        review = self.review
        if review is not None:
            record["findings"] = list(review.findings)
            if review.proposal is not None:
                # bench/ builds this record itself; it already states the
                # exit is proposed and not applied.
                record["exit_proposal"] = review.proposal.as_record()
        return record


@dataclass(frozen=True)
class BenchRunResult:
    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    outcomes: "tuple[BenchOutcome, ...]" = field(default_factory=tuple)
    policy: Optional[ExitPolicy] = None
    reviewed_on: Optional[str] = None
    persisted_path: Optional[str] = None
    persist_error: Optional[str] = None

    @property
    def exits_proposed(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.proposes_exit)

    @property
    def repromotions_supported(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.supports_repromotion)

    @property
    def refused(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_REFUSED)

    @property
    def failed(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == STATUS_ERROR)

    @property
    def with_records(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.shadow_days > 0)

    @property
    def ok(self) -> bool:
        return not self.failed

    def summary(self) -> str:
        return (
            f"bench review @ {self.ran_at}: {len(self.outcomes)} benched tribute(s), "
            f"{len(self.with_records)} with a shadow record, "
            f"{len(self.exits_proposed)} exit proposal(s), "
            f"{len(self.repromotions_supported)} supporting re-promotion, "
            f"{len(self.refused)} refused, {len(self.failed)} failed"
        )

    def render(self) -> str:
        lines = [self.summary(), ""]
        if self.policy is None:
            lines.append(
                "No operator ExitPolicy was supplied, so no recommendation was formed for any "
                "tribute (D-098: thresholds are stated by a human or they do not exist). Shadow "
                "performance was still read and recorded."
            )
            lines.append("")
        else:
            lines.append(
                f"Policy set by {self.policy.set_by} on {self.policy.set_on}; "
                f"min_shadow_days={self.policy.min_shadow_days}, "
                f"exit at or below {self.policy.net_pnl_ceiling:+.2f}, "
                f"re-promotion at or above {self.policy.repromotion_net_pnl_floor:+.2f}."
            )
            lines.append("")
        for outcome in self.outcomes:
            head = f"  - {outcome.tribute_id}: {outcome.status}"
            if outcome.recommendation:
                head += f" -> {outcome.recommendation}"
            lines.append(head)
            if outcome.summary:
                lines.append(f"      {outcome.summary}")
            if outcome.detail:
                lines.append(f"      {outcome.detail}")
        lines.append("")
        lines.append(f"Action taken by this loop: {ACTION_TAKEN}.")
        return "\n".join(lines)

    def artifact_data(self) -> "dict[str, Any]":
        stamp = iso_utc(self.ran_at)
        data: "dict[str, Any]" = {
            "date": stamp[:10],
            "ran_at_utc": stamp,
            "reviewed_on": self.reviewed_on or stamp[:10],
            "action_taken": ACTION_TAKEN,
            "policy_stated": self.policy is not None,
            "benched_tributes": [o.tribute_id for o in self.outcomes],
            "exits_proposed": list(self.exits_proposed),
            "repromotions_supported": list(self.repromotions_supported),
            "refused": list(self.refused),
            "failed": list(self.failed),
            "tributes": [o.as_record() for o in self.outcomes],
            "rendered_report": self.render(),
        }
        if self.policy is not None:
            data["policy"] = self.policy.as_record()
        else:
            data["policy_absent_because"] = (
                "no operator ExitPolicy was supplied; D-098 forbids a default threshold, so no "
                "recommendation was formed this run"
            )
        return data

    def artifact_status(self) -> "tuple[str, Optional[str]]":
        if self.with_records:
            return "live", None
        if not self.outcomes:
            return "empty", (
                "no tribute is on the Bench: nothing has been demoted from the Victors' "
                "Village yet, which cannot happen before the first victor is funded"
            )
        return "empty", (
            f"{len(self.outcomes)} tribute(s) on the Bench, none with a recorded shadow day "
            "yet — shadow trading is driven by the execution shell, which is not built"
        )


class BenchRunError(RuntimeError):
    """Raised by :func:`run_once` (not :func:`review_batch`) when one or more
    tributes hit an unexpected error, after every benched tribute was given a
    turn. A refusal from ``bench/`` is normal control flow for this loop and
    never raises this — only a genuinely unexpected exception does.
    """

    def __init__(self, result: BenchRunResult) -> None:
        super().__init__(
            f"{len(result.failed)} benched tribute(s) failed unexpectedly during review: "
            f"{result.failed}"
        )
        self.result = result


def review_batch(
    roster: BenchRoster,
    record_source: ShadowRecordSource,
    alerter: Alerter,
    *,
    policy: Optional[ExitPolicy] = None,
    reviewed_on: Optional[str] = None,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> BenchRunResult:
    """One Bench pass. Never raises on a per-tribute failure — collects it
    into an outcome and continues. Use :func:`run_once` to turn a non-empty
    ``failed`` into a hard failure for Prefect.

    ``reviewed_on`` defaults to the run's own UTC date. ``bench.review_bench``
    requires it explicitly and reads no clock of its own, precisely so the
    date on a decision document is a stated fact rather than a side effect;
    passing it lets an operator review a record "as of" the day they actually
    read it.
    """
    ran_at = clock()
    reviewed_on = reviewed_on or iso_utc(ran_at)[:10]
    outcomes: "list[BenchOutcome]" = []

    for tribute_id in roster.benched_tributes():
        outcomes.append(
            _review_one(tribute_id, record_source, policy=policy, reviewed_on=reviewed_on)
        )

    result = BenchRunResult(
        ran_at=ran_at,
        outcomes=tuple(outcomes),
        policy=policy,
        reviewed_on=reviewed_on,
    )

    if store is not None:
        status, note = result.artifact_status()
        path, error = persist_or_alert(
            store,
            alerter,
            ARTIFACT_NAME,
            result.artifact_data(),
            ran_at=ran_at,
            status=status,
            source="flows.bench_flow.review_batch (SPEC §9, D-098)",
            what="The bench review",
            note=note,
        )
        result = replace(result, persisted_path=path, persist_error=error)

    _alert(result, alerter)
    return result


def _review_one(
    tribute_id: str,
    record_source: ShadowRecordSource,
    *,
    policy: Optional[ExitPolicy],
    reviewed_on: str,
) -> BenchOutcome:
    """One tribute, fully isolated: nothing it raises escapes this function."""
    try:
        days = tuple(record_source.days(tribute_id))
    except BenchError as exc:
        return BenchOutcome(tribute_id, STATUS_REFUSED, detail=f"shadow record unreadable: {exc}")
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("bench loop: unexpected error reading the shadow record for %s", tribute_id)
        return BenchOutcome(tribute_id, STATUS_ERROR, detail=repr(exc))

    if not days:
        return BenchOutcome(
            tribute_id,
            STATUS_NO_RECORD,
            detail=(
                "on the Bench with no shadow day recorded yet — no evidence either way, which "
                "is not the same as flat performance"
            ),
        )

    try:
        performance = shadow_performance(days)
    except BenchError as exc:
        return BenchOutcome(
            tribute_id,
            STATUS_REFUSED,
            shadow_days=len(days),
            detail=f"shadow record refused by bench.shadow_performance: {exc}",
        )
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("bench loop: unexpected error summarising %s", tribute_id)
        return BenchOutcome(tribute_id, STATUS_ERROR, shadow_days=len(days), detail=repr(exc))

    if policy is None:
        return BenchOutcome(
            tribute_id,
            STATUS_RECORDED,
            shadow_days=performance.days,
            summary=performance.summary_line(),
            detail=(
                "no operator ExitPolicy stated, so no recommendation was formed (D-098); the "
                "shadow record is recorded and unchanged"
            ),
            performance=performance,
        )

    try:
        review = review_bench(performance, policy, reviewed_on=reviewed_on)
        memo = render_review(review, days)
    except BenchError as exc:
        return BenchOutcome(
            tribute_id,
            STATUS_REFUSED,
            shadow_days=performance.days,
            summary=performance.summary_line(),
            detail=f"review refused: {exc}",
            performance=performance,
        )
    except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
        log.exception("bench loop: unexpected error reviewing %s", tribute_id)
        return BenchOutcome(
            tribute_id,
            STATUS_ERROR,
            shadow_days=performance.days,
            performance=performance,
            detail=repr(exc),
        )

    return BenchOutcome(
        tribute_id,
        STATUS_REVIEWED,
        shadow_days=performance.days,
        recommendation=review.recommendation,
        summary=performance.summary_line(),
        memo=memo,
        performance=performance,
        review=review,
    )


def _alert(result: BenchRunResult, alerter: Alerter) -> None:
    """One routine summary, plus one alert per class of thing a human has to
    look at. Fire-and-forget; no return value is read, and nothing here can
    take an action.
    """
    decisions = result.exits_proposed + result.repromotions_supported
    if decisions:
        alerter.send(
            title="Bench: a human decision is waiting",
            message=(
                f"{len(result.exits_proposed)} exit proposal(s) "
                f"({', '.join(result.exits_proposed) or 'none'}) and "
                f"{len(result.repromotions_supported)} record(s) supporting re-promotion "
                f"({', '.join(result.repromotions_supported) or 'none'}). Nothing has been "
                "transitioned: this loop files the argument, a human decides (SPEC §9, D-098)."
            ),
            severity="warn",
        )
    if result.refused:
        alerter.send(
            title="Bench: shadow record(s) refused",
            message=(
                f"{len(result.refused)} benched tribute(s) have a shadow record bench/ would "
                f"not read: {', '.join(result.refused)}. A refused record is evidence that is "
                "not usable, not evidence of poor performance — see the artifact for each "
                "refusal's stated reason."
            ),
            severity="error",
        )
    if result.failed:
        alerter.send(
            title="Bench: unexpected review failure",
            message=(
                f"{len(result.failed)} benched tribute(s) failed unexpectedly (not a bench/ "
                f"refusal): {', '.join(result.failed)}. See logs for tracebacks."
            ),
            severity="error",
        )
    alerter.send(title="Bench review", message=result.render(), severity="info")


def run_once(
    roster: BenchRoster,
    record_source: ShadowRecordSource,
    alerter: Alerter,
    *,
    policy: Optional[ExitPolicy] = None,
    reviewed_on: Optional[str] = None,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> BenchRunResult:
    """:func:`review_batch` plus turning any unexpected per-tribute error into
    a hard failure (:class:`BenchRunError`) once every benched tribute has
    been reviewed — the same split as ``flows.warden.sweep_once``/``run_once``
    and ``flows.mentor_flow.draft_batch``/``run_once``.
    """
    result = review_batch(
        roster,
        record_source,
        alerter,
        policy=policy,
        reviewed_on=reviewed_on,
        store=store,
        clock=clock,
    )
    if not result.ok:
        raise BenchRunError(result)
    return result


def _performance_record(performance: Any) -> "dict[str, Any]":
    """``ShadowPerformance`` as JSON, with the derived rates alongside.

    ``capitol/CONTRACT.md`` §5: a statistic that could not be computed (a
    Sharpe on one day, a hit rate with no decided days) is OMITTED, never
    written as ``null`` or as a zero — "not computable" and "zero" are
    different facts about a shadow record and the second flatters it.
    """
    record = omit_none(asdict(performance))
    derived = omit_none(
        {
            "complete": performance.complete,
            "hit_rate": performance.hit_rate,
            "blocked_rate": performance.blocked_rate,
            "fill_rate": performance.fill_rate,
        }
    )
    record["derived"] = derived
    record["summary_line"] = performance.summary_line()
    record["evidence_basis"] = "shadow days only — never a backtest (SPEC §9, bench/)"
    return record


def default_dependencies(config: Optional[BenchFlowConfig] = None):  # pragma: no cover - exercised only against real infra
    """Production dependency bundle.

    ``config`` defaults to :class:`BenchFlowConfig` read from the
    environment/``.env`` — a small, documented seam so ``python -m
    flows.bench_flow`` (see :func:`_main`) can pass one already-parsed
    config object instead of this function re-reading ``os.environ`` a
    second time.

    Two of the four pieces are real today. The journal IS the built
    ``bench.ShadowJournal`` over the ``village.ledger.AuditLedger`` the gate
    and the paper adapter already write to, and the artifact store is a
    directory and a JSON writer — but the journal is built on FIRST USE, not
    at construction (D-112): a deployment DEFINITION must not touch the
    filesystem, and ``AuditLedger`` is a path plus a hash chain that a real
    read will validate.

    Two pieces do not exist and are flagged rather than faked:

    * **the roster** — which tributes are currently on the Bench is lifecycle
      state written by the allocator's drawdown ladder and the Victors'
      Village, and no persisted pod/tribute status store exists in this repo.
      Reading ``ShadowJournal.tributes()`` instead would look like a working
      wiring and would silently answer a different question: it lists
      tributes that already have shadow days, so a tribute benched this
      morning — precisely the one a reviewer wants flagged as "no evidence
      yet" — would be invisible.
    * **the policy** — D-098, and ``bench/`` itself, refuse a default
      threshold. ``None`` here is not a gap in this module; it is the state
      the project is actually in, and the loop degrades to recording
      performance without forming a recommendation, which it says out loud.

    Nothing here shadow-trades. Producing the daily records needs the
    execution shell (gate + paper adapter + position book + event stream) that
    ``flows/allocator_flow.py`` flags as the same Phase 5/7 gap.
    """
    from cornucopia.recorder.alerts import SlackAlerter

    from .artifacts import ArtifactStore

    config = config if config is not None else BenchFlowConfig()
    journal_path = str(config.journal_path)

    class _LazyShadowRecordSource:
        """Builds ``bench.ShadowJournal`` on first read, not at construction
        (D-112) — a deployment definition creates no ledger and touches no
        path."""

        def __init__(self, path: str) -> None:
            self._path = path
            self._journal: Any = None

        def days(self, tribute_id: str) -> Any:
            if self._journal is None:
                from bench.journal import ShadowJournal

                self._journal = ShadowJournal(self._path)
            return self._journal.days(tribute_id)

    class _NotBuilt:
        """Raises on first use, naming exactly what has no implementation
        yet — see the two flagged gaps above."""

        def __init__(self, what: str) -> None:
            self._what = what

        def __getattr__(self, _name: str) -> Any:
            raise NotImplementedError(
                f"{self._what} does not exist in this repo yet. Wire a real implementation "
                "here (flows.bench_flow.default_dependencies) before scheduling this loop "
                "against Prefect."
            )

    return {
        "roster": _NotBuilt(
            "a roster of currently-benched tributes (lifecycle/Victors' Village status store)"
        ),
        "record_source": _LazyShadowRecordSource(journal_path),
        "alerter": SlackAlerter(config.slack_webhook_url),
        "store": ArtifactStore(),
        # D-098: no default. An operator states every threshold, with their
        # name and the date, or no recommendation is formed at all.
        "policy": None,
    }


def bench_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over :func:`run_once`."""
    return run_once(*args, **kwargs)


def _run_cli(deps: "dict[str, Any]", *, reviewed_on: Optional[str] = None) -> "tuple[int, str]":
    """Dependencies in, ``(exit code, one summary line)`` out. Kept separate
    from :func:`_main` (argparse, logging, the real :func:`default_dependencies`)
    so ``tests/flows`` can drive all three exit paths against fakes without
    touching the environment or real infrastructure.

    Exit 0: the pass ran and reviewed at least one tribute with a recorded
    shadow day. Exit 2: honestly nothing to do today — no benched tribute, or
    a benched tribute with no shadow day recorded yet (the normal state
    before the Victors' Village execution shell exists). Exit 1: the pass
    failed outright — an unbuilt production dependency
    (:func:`default_dependencies`'s ``roster`` placeholder raises
    ``NotImplementedError``) or an unexpected per-tribute error from
    ``bench/`` (:class:`BenchRunError`, raised only after every benched
    tribute has had its turn).
    """
    try:
        result = run_once(
            deps["roster"],
            deps["record_source"],
            deps["alerter"],
            policy=deps.get("policy"),
            reviewed_on=reviewed_on,
            store=deps.get("store"),
        )
    except (NotImplementedError, BenchRunError) as exc:
        return 1, f"bench flow FAILED: {exc}"

    status, note = result.artifact_status()
    if status == "empty":
        return 2, f"bench flow: nothing to do -- {note}"
    return 0, f"bench flow done: {result.summary()}"


def _main(argv: Optional["list[str]"] = None) -> int:  # pragma: no cover - exercised only as a systemd ExecStart; _run_cli carries the tested logic
    """Entry point for ``deploy/commonwealth-bench.service`` (see
    ``deploy/``): one daily Bench review pass, default (real) dependencies
    built from :class:`BenchFlowConfig`. See :func:`_run_cli` for the exit
    codes this returns.
    """
    parser = argparse.ArgumentParser(description="Daily Bench shadow-trading review (SPEC §9, D-098)")
    parser.add_argument(
        "--reviewed-on", default=None, help="ISO date to stamp the review as (default: today, UTC)"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    code, line = _run_cli(default_dependencies(BenchFlowConfig()), reviewed_on=args.reviewed_on)
    (log.info if code == 0 else log.error)(line)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
