"""The funnel: one tribute, one walk, manifest to lifecycle transition.

    manifest
      -> intake validation            (SPEC §7; CLAUDE.md mechanism floor)
      -> two-timestamp data audit     (CLAUDE.md; the floor under step 1)
      -> LLM audit checklist          (SPEC §8 step 1)
      -> sweep, every cell a trial    (SPEC §6; RULES §2's N)
      -> purged CV / DSR / PBO / regimes / plateau   (SPEC §8 steps 2-6)
      -> prosecution and defense      (SPEC §8 step 7)
      -> verdict                      (RULES §2)
      -> lifecycle transition         (SPEC §9)

Every one of those is imported. This module composes packages; it computes no
statistic, writes no charge, and defines no threshold of its own.

Where it halts, and why only there
----------------------------------
The funnel stops early at exactly two stages — the data door and the step-1
audit — because nothing after them can be run honestly if they fail. A sweep
over frames with a two-timestamp violation produces numbers that describe a
bug, and a prosecution over those numbers is an argument about nothing.

From the sweep onward it runs every remaining stage even after a hard fail,
for three reasons that all point the same way: RULES §7 reports every judged
tribute *with its numbers*; SPEC §7's ``death`` block requires a
``prosecutor_memo``, so a Graveyard entry needs the prosecution to have run;
and ``gamemaker.gauntlet`` already made this choice for its own gates. The
§9 destination is then decided once, at the verdict stage, from all the
evidence at once (:func:`funnel.disposition.decide`).

What this module will not do
----------------------------
* **It cannot read the locked holdout.** There is no parameter, field or
  branch here that accepts holdout data, and the record it returns carries
  ``gamemaker.verdict.HOLDOUT_NOT_RUN`` as a constant. RULES §1.
* **It cannot graduate a tribute.** The best outcome it can reach is
  ``judged``, and the record lists what still blocks RULES §2 ALIVE —
  always including the holdout, always including whatever the gauntlet's own
  ``graduation_blocked_by`` says.
* **It will not run experiments the trial counter did not see.** The counter
  is read before the sweep and again after; a mismatch is
  :class:`funnel.errors.UncountedTrialsError` and an unreadable counter is
  :class:`funnel.errors.TrialCounterUnavailable`. CLAUDE.md: if MLflow is
  down, do not run experiments.
* **It gives no LLM anything but text.** The step-1 client sees a prompt
  built from the manifest and the run's own metadata; the Prosecutor's client
  sees ``prosecutor.llm``'s prompts. Neither can write an order, an
  allocation, a risk limit, or this record.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple, Union

import pandas as pd

from audits.checklist import ChecklistReport, run_checklist
from audits.llm_client import LlmClient as AuditLlmClient
from cornucopia.trials import TrialRegistry
from gamemaker.family_wise import family_wise_report, render as render_family_wise
from gamemaker.gauntlet import GauntletConfig, RefitFold, run_gauntlet
from gamemaker.verdict import Verdict
from intake.manifest import ValidatedManifest, load_and_validate
from lifecycle.cryo import CryoRecord
from lifecycle.graveyard import DeathRecord
from lifecycle.states import Transition, transition
from prosecutor.dossier import CostReport
from prosecutor.llm import LlmClient as ProsecutorLlmClient
from prosecutor.prosecutor import Prosecutor, utc_now_iso
from prosecutor.record import ProsecutorFiling

from funnel import dsr_returns as dsr_returns_codec
from funnel.attribution import run_after_verdict
from funnel.disposition import (
    CryoPolicy,
    Destination,
    Disposition,
    decide,
    from_audit,
    from_integrity,
    graduation_blockers,
)
from funnel.dossier import build_dossier
from funnel.errors import TrialCounterUnavailable, UncountedTrialsError
from funnel.integrity import IntegrityReport, check_frames
from funnel.record import Artifact, TributeRecord
from funnel.stages import StageName, StageOutcome, StageResult, skipped
from funnel.store import NullStore, StoreReceipt
from funnel.sweeps import SweepOutcome, SweepRunner, select_on_train_refit

log = logging.getLogger("funnel.runner")

#: D-186/D-199: the family-wise counterfactual artifact, filed under GAUNTLET.
FAMILY_WISE_ARTIFACT_KEY = "gamemaker.family_wise"

Clock = Callable[[], str]

#: Manifest keys never placed in an LLM prompt. ``holdout_period`` is on this
#: list even though its only legal value is the string ``LOCKED`` (SPEC §7):
#: defense in depth costs nothing here, and the rule "no field whose name
#: contains 'holdout' is ever rendered into a prompt" is checkable by reading
#: one line, whereas "the value happens to be harmless today" is not.
PROMPT_EXCLUDED_KEYS = ("holdout_period", "cryo", "death")

#: Manifest keys the step-1 audit is given, in the order SPEC §7 lists them.
AUDIT_CONTEXT_KEYS = (
    "name",
    "district",
    "family",
    "author",
    "mechanism",
    "predicted_sign",
    "horizon",
    "universe",
    "entry_rules",
    "exit_rules",
    "sizing",
    "kill_criteria",
    "trials_at_entry",
)


@dataclass(frozen=True)
class FunnelConfig:
    """Everything the funnel needs that is not the tribute or the sweep.

    ``costs``, ``benchmark_sharpe`` and ``beta_to_benchmark`` are the run's
    cost basis and benchmark, which the Gamemakers do not produce. Leaving
    them unset is a real state of the record and draws the corresponding
    Prosecutor charges — see :mod:`funnel.dossier`.
    """

    git_sha: str
    gauntlet: GauntletConfig = field(default_factory=GauntletConfig)
    costs: Optional[CostReport] = None
    benchmark_sharpe: Optional[float] = None
    beta_to_benchmark: Optional[float] = None
    cryo_policy: CryoPolicy = field(default_factory=CryoPolicy)
    prosecutor_client: Optional[ProsecutorLlmClient] = None
    #: Per-fold refit for SPEC §8 step 2. ``None`` uses
    #: :func:`funnel.sweeps.select_on_train_refit` over the sweep's own
    #: matrix, which is the honest walk-forward for a parameter sweep. Pass
    #: ``False`` to run no refit at all (step 2 CONDITIONAL, steps 3-4 judge
    #: the in-sample series and the verdict says so).
    refit_fold: Union[RefitFold, None, bool] = None
    store: Any = field(default_factory=NullStore)
    #: D-207: where a licensed district's (D2's) DSR returns series is kept on
    #: the home node. Gitignored ``data/`` by default; tests pass a tmp dir.
    home_returns_root: Path = dsr_returns_codec.DEFAULT_HOME_ROOT
    clock: Clock = utc_now_iso
    extra_audit_context: Mapping[str, Any] = field(default_factory=dict)


class TributeFunnel:
    """Walks ONE tribute through the whole gauntlet and files the result.

    Args:
        manifest_path: the SPEC §7 markdown+YAML manifest. Validation runs
            through ``intake.manifest.load_and_validate``, so a manifest
            without a mechanism paragraph raises ``IntakeRejected`` here and
            never becomes a tribute — it is not a funnel outcome, because it
            never entered the funnel.
        audit_client: the cheap-tier ``audits.llm_client.LlmClient`` for
            SPEC §8 step 1.
        sweep_runner: a :class:`funnel.sweeps.SweepRunner`. Its ``frames``,
            when it has any, are what the data door audits.
        registry: ``cornucopia.trials.TrialRegistry`` — THE counter.
        config: :class:`FunnelConfig`.
    """

    def __init__(
        self,
        manifest_path: Union[str, Path],
        *,
        audit_client: AuditLlmClient,
        sweep_runner: SweepRunner,
        registry: TrialRegistry,
        config: FunnelConfig,
    ) -> None:
        self.manifest_path = Path(manifest_path)
        self.audit_client = audit_client
        self.sweep_runner = sweep_runner
        self.registry = registry
        self.config = config

    # -- the walk -------------------------------------------------------------

    def run(self) -> TributeRecord:
        """Run every stage and return the tribute record. Never raises for a
        failing tribute — a failure is an outcome, and it comes back on the
        record with its §9 disposition."""
        started_at = self.config.clock()
        stages: List[StageResult] = []
        artifacts: List[Artifact] = []

        validated = self._stage_intake(stages, artifacts)
        frontmatter = validated.frontmatter
        tribute_id = validated.tribute_id
        family = frontmatter["family"]
        district = frontmatter["district"]
        entered_status = frontmatter["status"]

        count_before = self._read_counter(family, district)

        halt: Optional[Disposition] = None
        integrity: Optional[IntegrityReport] = None
        audit: Optional[ChecklistReport] = None
        sweep: Optional[SweepOutcome] = None
        verdict: Optional[Verdict] = None
        filing: Optional[ProsecutorFiling] = None

        integrity, halt = self._stage_data_integrity(tribute_id, stages, artifacts)

        if halt is None:
            audit, halt = self._stage_audit(
                tribute_id, frontmatter, integrity, stages, artifacts
            )

        if halt is None:
            sweep = self._stage_sweep(stages, artifacts, tribute_id)
            verdict = self._stage_gauntlet(sweep, stages, artifacts, tribute_id, district)
            self._file_attribution_report(sweep, stages, artifacts, tribute_id)
            self._file_family_wise_report(sweep, stages, artifacts, tribute_id)
            filing = self._stage_prosecution(
                tribute_id, frontmatter, verdict, sweep, audit, stages, artifacts
            )

        disposition = self._stage_verdict(
            halt, integrity, audit, verdict, filing, stages
        )
        blockers = self._blockers(verdict, filing, audit, sweep, integrity)

        count_after = self._read_counter(family, district)
        self._check_counter(sweep, count_before, count_after)

        record = self._stage_lifecycle(
            tribute_id=tribute_id,
            frontmatter=frontmatter,
            entered_status=entered_status,
            disposition=disposition,
            blockers=blockers,
            stages=stages,
            artifacts=artifacts,
            sweep=sweep,
            verdict=verdict,
            count_before=count_before,
            count_after=count_after,
            started_at=started_at,
        )
        receipt = self._file(
            record, family=family, district=district, sweep=sweep, verdict=verdict
        )
        # The receipt is filed ON the record, so a write the schema made
        # impossible is visible to whoever reads the run later.
        return replace(record, store_receipt=receipt)

    # -- stage 1: intake ------------------------------------------------------

    def _stage_intake(
        self, stages: List[StageResult], artifacts: List[Artifact]
    ) -> ValidatedManifest:
        """SPEC §7. A rejection is raised, not recorded.

        ``IntakeRejected`` propagates out of :meth:`run` on purpose: a
        manifest that fails the linter never became a tribute, so there is no
        tribute record to put a verdict on. "No mechanism, no entry" means
        exactly that — not "enters and dies".
        """
        validated = load_and_validate(self.manifest_path)
        row = self.config.store.register_tribute(validated)
        artifacts.append(
            Artifact(
                key="intake.manifest",
                kind="json",
                stage=StageName.INTAKE,
                payload=dict(validated.frontmatter),
                tribute_id=validated.tribute_id,
            )
        )
        stages.append(
            StageResult(
                stage=StageName.INTAKE,
                outcome=StageOutcome.PASSED,
                summary=(
                    f"{self.manifest_path} passed the full SPEC §7 linter as "
                    f"{validated.tribute_id}"
                ),
                detail={
                    "manifest_path": str(self.manifest_path),
                    "registered_to_system_of_record": row is not None,
                    "status_at_entry": validated.frontmatter["status"],
                },
                artifact_keys=("intake.manifest",),
            )
        )
        return validated

    # -- the counter ----------------------------------------------------------

    def _read_counter(self, family: str, district: str) -> int:
        try:
            return int(self.registry.trial_count(family=family, district=district))
        except Exception as exc:  # noqa: BLE001 — see TrialCounterUnavailable
            raise TrialCounterUnavailable(
                "the MLflow trial counter could not be read for "
                f"family={family!r} district={district!r}: {type(exc).__name__}: {exc}. "
                "CLAUDE.md: if MLflow is down, do not run experiments — fix MLflow "
                "first. The trial counter is sacred."
            ) from exc

    def _check_counter(
        self, sweep: Optional[SweepOutcome], before: int, after: int
    ) -> None:
        """The counter must have moved by exactly the number of planned cells."""
        expected = sweep.planned_cells if sweep is not None else 0
        observed = after - before
        if observed != expected:
            raise UncountedTrialsError(
                f"the trial counter moved by {observed} over this run but "
                f"{expected} cell(s) were planned. Every sweep cell is a trial "
                "(RULES §2/§7) and no result may exist that N did not see."
            )

    # -- stage 2: the data door ----------------------------------------------

    def _stage_data_integrity(
        self, tribute_id: str, stages: List[StageResult], artifacts: List[Artifact]
    ) -> Tuple[Optional[IntegrityReport], Optional[Disposition]]:
        frames = getattr(self.sweep_runner, "frames", None)
        if not frames:
            stages.append(
                StageResult(
                    stage=StageName.DATA_INTEGRITY,
                    outcome=StageOutcome.FILED,
                    summary=(
                        "not run — this sweep runner exposes no frames, so the "
                        "returns under judgment were not produced from data this "
                        "check has seen. Recorded as a graduation blocker rather "
                        "than as a pass."
                    ),
                    detail={"frames_available": False},
                )
            )
            return None, None

        report = check_frames(frames)
        artifacts.append(
            Artifact(
                key="integrity.report",
                kind="json",
                stage=StageName.DATA_INTEGRITY,
                payload=report.to_dict(),
                tribute_id=tribute_id,
            )
        )
        halt = from_integrity(report)
        stages.append(
            StageResult(
                stage=StageName.DATA_INTEGRITY,
                outcome=StageOutcome.PASSED if halt is None else StageOutcome.FAILED,
                summary=report.summary(),
                detail=report.to_dict(),
                artifact_keys=("integrity.report",),
            )
        )
        if halt is not None:
            self._skip_rest(StageName.DATA_INTEGRITY, halt.reason, stages)
        return report, halt

    # -- stage 3: the step-1 audit -------------------------------------------

    def _stage_audit(
        self,
        tribute_id: str,
        frontmatter: Mapping[str, Any],
        integrity: Optional[IntegrityReport],
        stages: List[StageResult],
        artifacts: List[Artifact],
    ) -> Tuple[ChecklistReport, Optional[Disposition]]:
        report = run_checklist(
            self.audit_client, tribute_id, self._audit_context(frontmatter, integrity)
        )
        artifacts.append(
            Artifact(
                key="audit.checklist",
                kind="json",
                stage=StageName.AUDIT,
                payload={
                    "tribute_id": report.tribute_id,
                    "passed": report.passed,
                    "parse_error": report.parse_error,
                    "raw_response": report.raw_response,
                    "results": [
                        {"check": r.check, "status": r.status.value, "detail": r.detail}
                        for r in report.results
                    ],
                },
                tribute_id=tribute_id,
            )
        )
        halt = from_audit(report)
        if halt is None:
            outcome = StageOutcome.PASSED
            summary = "all ten SPEC §8 step-1 checks returned PASS"
        elif halt.destination is Destination.BLOCKED:
            outcome, summary = StageOutcome.BLOCKED, halt.reason
        else:
            outcome, summary = StageOutcome.FAILED, halt.reason
        stages.append(
            StageResult(
                stage=StageName.AUDIT,
                outcome=outcome,
                summary=summary,
                detail={
                    "passed": report.passed,
                    "parse_error": report.parse_error,
                    "results": {r.check: r.status.value for r in report.results},
                },
                artifact_keys=("audit.checklist",),
            )
        )
        if halt is not None:
            self._skip_rest(StageName.AUDIT, halt.reason, stages)
        return report, halt

    def _audit_context(
        self, frontmatter: Mapping[str, Any], integrity: Optional[IntegrityReport]
    ) -> Dict[str, Any]:
        """What the cheap model is told. Never the locked holdout (RULES §1).

        Built by allow-list, not by exclusion: only the SPEC §7 fields in
        :data:`AUDIT_CONTEXT_KEYS` are rendered, so a new manifest field
        cannot start appearing in prompts by accident. The exclusion list in
        :data:`PROMPT_EXCLUDED_KEYS` is the belt to that pair of braces.
        """
        context: Dict[str, Any] = {
            key: frontmatter[key]
            for key in AUDIT_CONTEXT_KEYS
            if key in frontmatter and key not in PROMPT_EXCLUDED_KEYS
        }
        if integrity is not None:
            context["data_integrity"] = integrity.summary()
        context.update(
            {
                k: v
                for k, v in self.config.extra_audit_context.items()
                if k not in PROMPT_EXCLUDED_KEYS
            }
        )
        return context

    # -- stage 4: the sweep ---------------------------------------------------

    def _stage_sweep(
        self, stages: List[StageResult], artifacts: List[Artifact], tribute_id: str
    ) -> SweepOutcome:
        outcome = self.sweep_runner.run()
        artifacts.append(
            Artifact(
                key="sweep.summary",
                kind="json",
                stage=StageName.SWEEP,
                payload=outcome.to_dict(),
                tribute_id=tribute_id,
            )
        )
        stages.append(
            StageResult(
                stage=StageName.SWEEP,
                outcome=StageOutcome.PASSED,
                summary=(
                    f"{outcome.planned_cells} cell(s) declared, "
                    f"{len(outcome.trials)} registered as trials before any ran; "
                    f"configuration {outcome.sweep_output.selected_index} selected on "
                    "in-sample Sharpe"
                ),
                detail=outcome.to_dict(),
                artifact_keys=("sweep.summary",),
            )
        )
        return outcome

    # -- stage 5: SPEC §8 steps 2-6 ------------------------------------------

    def _stage_gauntlet(
        self,
        sweep: SweepOutcome,
        stages: List[StageResult],
        artifacts: List[Artifact],
        tribute_id: str,
        district: str,
    ) -> Verdict:
        refit = self.config.refit_fold
        if refit is False:
            refit_fold: Optional[RefitFold] = None
        elif refit is None:
            refit_fold = select_on_train_refit(sweep.sweep_output.matrix)
        else:
            refit_fold = refit

        verdict = run_gauntlet(
            sweep.sweep_output, self.config.gauntlet, refit_fold=refit_fold
        )
        artifacts.append(
            Artifact(
                key="gamemaker.verdict",
                kind="json",
                stage=StageName.GAUNTLET,
                payload=verdict.to_dict(),
                tribute_id=tribute_id,
            )
        )
        artifacts.append(
            Artifact(
                key="gamemaker.verdict.memo",
                kind="markdown",
                stage=StageName.GAUNTLET,
                payload=verdict.render(),
                tribute_id=tribute_id,
            )
        )
        # D-198: the exact series the DSR gate scored, kept for the RULES §2
        # standing re-check. Filed only when there is an honest one to keep.
        gauntlet_keys: Tuple[str, ...] = ("gamemaker.verdict", "gamemaker.verdict.memo")
        dsr_payload = dsr_returns_codec.encode(verdict)
        if dsr_payload is not None and dsr_returns_codec.data_stays_home(district):
            # D-207: a licensed district's series stays on this machine. The
            # artifact — and so the local record, verdicts.stats and anything
            # downstream of either — carries only the values-free stub.
            try:
                dsr_payload = dsr_returns_codec.keep_at_home(
                    dsr_payload, tribute_id=tribute_id, root=self.config.home_returns_root
                )
            except Exception as exc:  # noqa: BLE001 - never file the values instead
                log.error("D-207: could not keep %s's returns series at home: %r", tribute_id, exc)
                dsr_payload = dsr_returns_codec.home_stub(dsr_payload, write_error=repr(exc))
        if dsr_payload is not None:
            artifacts.append(
                Artifact(
                    key=dsr_returns_codec.ARTIFACT_KEY,
                    kind="json",
                    stage=StageName.GAUNTLET,
                    payload=dsr_payload,
                    tribute_id=tribute_id,
                )
            )
            gauntlet_keys += (dsr_returns_codec.ARTIFACT_KEY,)
        failed = [g.gate for g in verdict.failed_gates]
        stages.append(
            StageResult(
                stage=StageName.GAUNTLET,
                outcome=StageOutcome.FAILED if failed else StageOutcome.PASSED,
                summary=(
                    f"steps 2-6 -> {verdict.status.value} at N = {verdict.n_trials} trials"
                    + (f"; FAILED gates: {failed}" if failed else "")
                ),
                detail={
                    "status": verdict.status.value,
                    "n_trials": verdict.n_trials,
                    "gates": {g.gate: g.status.value for g in verdict.gates},
                    "failed_gates": failed,
                    "holdout": verdict.holdout_status,
                },
                artifact_keys=gauntlet_keys,
            )
        )
        return verdict

    # -- SPEC §11 factor attribution: a report, filed after the verdict -----

    def _file_attribution_report(
        self,
        sweep: SweepOutcome,
        stages: List[StageResult],
        artifacts: List[Artifact],
        tribute_id: str,
    ) -> None:
        """D-010: attribution never affects the verdict — it is filed after it.

        Casts no PASSED/FAILED/BLOCKED outcome of its own and adds no
        ``StageName``: the artifact is filed under the GAUNTLET stage that
        already ran (same pattern as ``gamemaker.verdict`` and
        ``gamemaker.verdict.memo``), and only that stage's ``artifact_keys``
        is extended — its ``outcome``/``summary``/``detail`` are untouched,
        so the verdict this stage already recorded cannot be read as
        depending on attribution in any way
        (``tests/funnel/test_attribution_never_touches_verdict.py``).
        ``funnel.attribution.run_after_verdict`` never raises — a failed
        computation still comes back as an honest ``ran=False`` artifact —
        but this method does not trust that promise blindly either: a
        failure while BUILDING the artifact itself is caught here too, and
        in that one case no "attribution" key is filed at all.
        """
        try:
            target_returns = pd.Series(
                sweep.sweep_output.selected_returns, index=sweep.returns_index
            )
            frames = getattr(self.sweep_runner, "frames", None) or {}
            outcome = run_after_verdict(tribute_id, target_returns, frames)
            artifacts.append(
                Artifact(
                    key="attribution",
                    kind="json",
                    stage=StageName.GAUNTLET,
                    payload=outcome.to_dict(),
                    tribute_id=tribute_id,
                )
            )
            for i, result in enumerate(stages):
                if result.stage is StageName.GAUNTLET:
                    stages[i] = replace(
                        result, artifact_keys=result.artifact_keys + ("attribution",)
                    )
                    break
        except Exception as exc:  # noqa: BLE001 - D-010: never reaches the verdict or run()
            log.warning(
                "factor attribution artifact for %s could not be filed: %s: %s",
                tribute_id, type(exc).__name__, exc,
            )

    # -- D-186 family-wise counterfactual: a report, filed after the verdict --

    def _file_family_wise_report(
        self,
        sweep: SweepOutcome,
        stages: List[StageResult],
        artifacts: List[Artifact],
        tribute_id: str,
    ) -> None:
        """D-186/D-199: White's Reality Check, Hansen's SPA and the MCS over
        the whole sweep — report-only, never a gate.

        Same shape as :meth:`_file_attribution_report`: filed under the
        GAUNTLET stage that already ran, extending only that stage's
        ``artifact_keys``; its ``outcome``/``summary``/``detail`` — and the
        verdict — are untouched. ``arch`` is optional (D-088): without it the
        artifact says so (``available: false`` and the reason) rather than
        being skipped, so a reader can tell "not installed" from "not run".
        Any failure while building the artifact files nothing and is logged.
        """
        try:
            result = family_wise_report(sweep.sweep_output)
            payload = dict(result.__dict__)
            payload["rendered"] = render_family_wise(result)
            payload["gate"] = False  # D-133: binding use needs a RULES §2 amendment
            artifacts.append(
                Artifact(
                    key=FAMILY_WISE_ARTIFACT_KEY,
                    kind="json",
                    stage=StageName.GAUNTLET,
                    payload=payload,
                    tribute_id=tribute_id,
                )
            )
            for i, stage in enumerate(stages):
                if stage.stage is StageName.GAUNTLET:
                    stages[i] = replace(
                        stage, artifact_keys=stage.artifact_keys + (FAMILY_WISE_ARTIFACT_KEY,)
                    )
                    break
        except Exception as exc:  # noqa: BLE001 - D-186: never reaches the verdict or run()
            log.warning(
                "family-wise report for %s could not be filed: %s: %s",
                tribute_id, type(exc).__name__, exc,
            )

    # -- stage 6: SPEC §8 step 7 ---------------------------------------------

    def _stage_prosecution(
        self,
        tribute_id: str,
        frontmatter: Mapping[str, Any],
        verdict: Verdict,
        sweep: SweepOutcome,
        audit: Optional[ChecklistReport],
        stages: List[StageResult],
        artifacts: List[Artifact],
    ) -> ProsecutorFiling:
        dossier = build_dossier(
            tribute_id=tribute_id,
            manifest=frontmatter,
            verdict=verdict,
            sweep=sweep,
            audit=audit,
            costs=self.config.costs,
            benchmark_sharpe=self.config.benchmark_sharpe,
            beta_to_benchmark=self.config.beta_to_benchmark,
        )
        filing = Prosecutor(self.config.prosecutor_client, clock=self.config.clock).file(
            dossier
        )
        artifacts.append(
            Artifact(
                key="prosecution.filing",
                kind="json",
                stage=StageName.PROSECUTION,
                payload=filing.to_dict(),
                tribute_id=tribute_id,
            )
        )
        artifacts.append(
            Artifact(
                key="prosecution.memo",
                kind="markdown",
                stage=StageName.PROSECUTION,
                payload=filing.to_markdown(),
                tribute_id=tribute_id,
            )
        )
        unanswered = [c.code for c in filing.unanswered_material_charges]
        stages.append(
            StageResult(
                stage=StageName.PROSECUTION,
                outcome=StageOutcome.FILED,
                summary=(
                    f"{len(filing.charges)} charge(s), "
                    f"{len(filing.material_charges)} material, "
                    f"{len(unanswered)} unanswered material"
                ),
                detail={
                    "charges": list(filing.charge_codes),
                    "unanswered_material_charges": unanswered,
                    "llm_consulted": filing.llm_consulted,
                    "llm_error": filing.llm_error,
                },
                artifact_keys=("prosecution.filing", "prosecution.memo"),
            )
        )
        return filing

    # -- stage 7: the verdict -------------------------------------------------

    def _stage_verdict(
        self,
        halt: Optional[Disposition],
        integrity: Optional[IntegrityReport],
        audit: Optional[ChecklistReport],
        verdict: Optional[Verdict],
        filing: Optional[ProsecutorFiling],
        stages: List[StageResult],
    ) -> Disposition:
        if halt is not None:
            disposition = halt
        else:
            disposition = decide(
                integrity=integrity, audit=audit, verdict=verdict, filing=filing
            )
        # The verdict stage always runs, halt or not: a halt IS a judgment, and
        # it has to be filed and acted on like any other.
        if not any(s.stage is StageName.VERDICT for s in stages):
            stages.append(
                StageResult(
                    stage=StageName.VERDICT,
                    outcome=StageOutcome.FILED,
                    summary=(
                        f"{disposition.destination.value}"
                        + (f" · {disposition.cause}" if disposition.cause else "")
                        + f" — {disposition.reason}"
                    ),
                    detail=disposition.to_dict(),
                )
            )
        return disposition

    def _blockers(
        self,
        verdict: Optional[Verdict],
        filing: Optional[ProsecutorFiling],
        audit: Optional[ChecklistReport],
        sweep: Optional[SweepOutcome],
        integrity: Optional[IntegrityReport],
    ) -> Tuple[str, ...]:
        blockers = list(graduation_blockers(verdict, filing, audit))
        if verdict is None:
            blockers.insert(
                0,
                "SPEC §8 steps 2-8 — the gauntlet did not run: the funnel halted "
                "before the sweep, so no statistical evidence exists for this tribute",
            )
        if integrity is None:
            blockers.append(
                "CLAUDE.md two-timestamp rule — the data-integrity audit did not "
                "run: the returns under judgment were not produced from frames "
                "this funnel checked"
            )
        if sweep is not None and sweep.label_horizon_bars is None:
            blockers.append(
                "SPEC §8 step 2 — no label horizon was declared, so purged CV "
                "could not be applied to this sweep"
            )
        return tuple(blockers)

    # -- stage 8: the lifecycle transition ------------------------------------

    def _stage_lifecycle(
        self,
        *,
        tribute_id: str,
        frontmatter: Mapping[str, Any],
        entered_status: str,
        disposition: Disposition,
        blockers: Tuple[str, ...],
        stages: List[StageResult],
        artifacts: List[Artifact],
        sweep: Optional[SweepOutcome],
        verdict: Optional[Verdict],
        count_before: int,
        count_after: int,
        started_at: str,
    ) -> TributeRecord:
        """Apply the SPEC §9 transition and build the record.

        **One reading is worth stating explicitly, because it is a judgment and
        not a deduction.** ``lifecycle.states`` documents ``in_arena -> judged``
        as the transition taken when "the full Gamemaker gauntlet (SPEC §8, all
        8 steps through the locked final holdout) completes without a hard
        fail". The funnel cannot run step 8 and never will, so on the strictest
        reading of that sentence nothing it produces could ever leave
        ``in_arena``.

        This funnel reads ``judged`` as "steps 1-7 complete and a verdict is
        filed", and treats the outstanding holdout as precisely what separates
        ``judged`` from ``victor`` — which is also how the state machine is
        shaped, since ``judged -> victor`` is a transition of its own. The
        alternative (leave every clean tribute in ``in_arena`` forever) would
        make the funnel unable to record a completed judgment at all, and would
        hide the holdout dependency instead of naming it. Every judged record
        carries the holdout on its graduation-blocker list, so the weaker claim
        is visible on the artifact rather than implied by a status.

        Flagged for the integrator: this is the one place the funnel
        interprets a SPEC sentence rather than applying it, and it belongs in
        DECISIONS.md, which a worker session does not write to.
        """
        now = self.config.clock()
        today = now[:10]
        transitions: List[Transition] = []
        status = entered_status

        # SPEC §7/§9: a draft that is actually being run has entered the Arena.
        if status == "draft":
            transitions.append(transition(status, "in_arena"))
            status = "in_arena"

        death: Optional[DeathRecord] = None
        cryo: Optional[CryoRecord] = None
        memo_ref = self._memo_ref(artifacts, tribute_id, disposition, stages)

        if disposition.destination is Destination.GRAVEYARD:
            transitions.append(transition(status, "graveyard"))
            status = "graveyard"
            death = DeathRecord(
                tribute_id=tribute_id,
                date=today,
                cause=disposition.cause,
                prosecutor_memo=memo_ref,
            )
        elif disposition.destination is Destination.CRYO:
            transitions.append(transition(status, "cryo"))
            status = "cryo"
            cryo = CryoRecord(
                tribute_id=tribute_id,
                frozen=today,
                reasons=(disposition.cause,),
                predicates=self.config.cryo_policy.for_cause(disposition.cause),
            )
        elif disposition.destination is Destination.JUDGED:
            transitions.append(transition(status, "judged"))
            status = "judged"
        else:  # BLOCKED — the tribute keeps the status it entered with.
            status = entered_status
            transitions = []

        stages.append(
            StageResult(
                stage=StageName.LIFECYCLE,
                outcome=StageOutcome.FILED,
                summary=(
                    " -> ".join([entered_status] + [t.to_status for t in transitions])
                    if transitions
                    else f"no transition — the tribute stays {entered_status!r} "
                    "and needs work before it can be judged"
                ),
                detail={
                    "transitions": [
                        {"from": t.from_status, "to": t.to_status} for t in transitions
                    ],
                    "death": None if death is None else death.cause,
                    "cryo_reasons": None if cryo is None else list(cryo.reasons),
                    "memo_ref": memo_ref,
                },
            )
        )

        return TributeRecord(
            tribute_id=tribute_id,
            tribute_name=str(frontmatter.get("name", tribute_id)),
            manifest=dict(frontmatter),
            entered_status=entered_status,
            final_status=status,
            disposition=disposition,
            stages=tuple(stages),
            artifacts=tuple(artifacts),
            trials=sweep.trials if sweep is not None else (),
            transitions=tuple(transitions),
            graduation_blockers=blockers,
            trial_count_before=count_before,
            trial_count_after=count_after,
            death=death,
            cryo=cryo,
            started_at=started_at,
            finished_at=now,
        )

    def _memo_ref(
        self,
        artifacts: List[Artifact],
        tribute_id: str,
        disposition: Disposition,
        stages: List[StageResult],
    ) -> Optional[str]:
        """The memo a ``death.prosecutor_memo`` link points at (SPEC §7).

        When step 7 ran, that is the prosecution memo. When the funnel halted
        before it — a confirmed two-timestamp violation, a step-1 FAIL — there
        is no prosecution to link, so the funnel writes its own kill memo
        rather than leaving the required field empty. A death with no
        statement of why is the one kind this project must never file.
        """
        for artifact in artifacts:
            if artifact.key == "prosecution.memo":
                return artifact.ref
        if not disposition.is_death:
            return None
        memo = Artifact(
            key="kill.memo",
            kind="markdown",
            stage=StageName.VERDICT,
            payload=_render_kill_memo(tribute_id, disposition, stages),
            tribute_id=tribute_id,
        )
        artifacts.append(memo)
        return memo.ref

    # -- filing ---------------------------------------------------------------

    def _file(
        self,
        record: TributeRecord,
        *,
        family: str,
        district: str,
        sweep: Optional[SweepOutcome],
        verdict: Optional[Verdict],
    ) -> StoreReceipt:
        stats: Dict[str, Any] = {} if verdict is None else dict(verdict.to_dict())
        # SPEC §11 / D-010: attribution rides along in the verdict's own stats
        # blob (a free-form JSON column — no schema change) exactly like this
        # is already packaging dsr/pbo out of the verdict for storage. Absent
        # whenever the "attribution" artifact was never filed (the funnel
        # halted before the sweep) — never backfilled.
        try:
            stats["attribution"] = record.artifact("attribution").payload
        except KeyError:
            pass
        # D-198: the judged returns series rides the same free-form stats
        # blob, so flows/dsr_recheck_flow.py can recompute DSR at today's N.
        try:
            stats[dsr_returns_codec.STATS_KEY] = record.artifact(
                dsr_returns_codec.ARTIFACT_KEY
            ).payload
        except KeyError:
            pass
        # D-199: the family-wise report rides along the same way — report-only.
        try:
            stats["family_wise"] = record.artifact(FAMILY_WISE_ARTIFACT_KEY).payload
        except KeyError:
            pass
        return self.config.store.file_run(
            record,
            family=family,
            district=district,
            git_sha=self.config.git_sha,
            data_start=sweep.data_start if sweep else None,
            data_end=sweep.data_end if sweep else None,
            dsr=_gate_number(verdict, "dsr", "dsr"),
            pbo=_gate_number(verdict, "pbo", "pbo"),
            stats=stats,
        )

    # -- bookkeeping ----------------------------------------------------------

    @staticmethod
    def _skip_rest(halted_at: StageName, reason: str, stages: List[StageResult]) -> None:
        """Record every stage after ``halted_at`` as SKIPPED, with the reason.

        The verdict and lifecycle stages are excluded: they still run, because
        a halt is itself a judgment that has to be filed and acted on.
        """
        done = {s.stage for s in stages}
        for stage in (StageName.AUDIT, StageName.SWEEP, StageName.GAUNTLET, StageName.PROSECUTION):
            if stage not in done:
                stages.append(skipped(stage, halted_at, reason))


def _gate_number(verdict: Optional[Verdict], gate: str, key: str) -> Optional[float]:
    if verdict is None:
        return None
    try:
        result = verdict.gate(gate)
    except KeyError:
        return None
    value = result.detail.get(key)
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _render_kill_memo(
    tribute_id: str, disposition: Disposition, stages: List[StageResult]
) -> str:
    """The memo filed when a tribute dies before the Prosecutor is reached."""
    lines = [
        f"# Kill memo — {tribute_id}",
        "",
        f"**Destination:** {disposition.destination.value}"
        + (f" · cause `{disposition.cause}`" if disposition.cause else ""),
        "",
        f"**Rule:** {disposition.rule}"
        + ("" if disposition.pre_registered else "  \n*(threshold NOT pre-registered)*"),
        "",
        f"**Finding:** {disposition.reason}",
        "",
        "## Evidence",
        "",
    ]
    lines.extend(f"- {item}" for item in disposition.evidence)
    lines.extend(
        [
            "",
            "## Stages",
            "",
        ]
    )
    lines.extend(f"- `{s.outcome.value}` {s.stage.value} — {s.summary}" for s in stages)
    lines.extend(
        [
            "",
            "This tribute died before SPEC §8 step 7, so there is no prosecution "
            "memo to link: the defect was established without one. The locked "
            "holdout was not read (RULES §1).",
            "",
        ]
    )
    return "\n".join(lines)


__all__ = ["AUDIT_CONTEXT_KEYS", "FunnelConfig", "PROMPT_EXCLUDED_KEYS", "TributeFunnel"]
