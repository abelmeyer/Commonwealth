"""The funnel — one tribute, end to end through the Gamemaker gauntlet.

Every other package in this repository owns one step. This one owns the
*order*: manifest → intake validation → the two-timestamp data audit → the
step-1 LLM checklist → the sweep (every cell a registered trial) → SPEC §8
steps 2-6 → the Prosecutor and the defense → the verdict → the SPEC §9
lifecycle transition, with every artifact filed on one tribute record.

    from funnel import FunnelConfig, TributeFunnel

    record = TributeFunnel(
        "tributes/T-0042.md",
        audit_client=cheap_model,
        sweep_runner=ArenaSweepRunner(...),
        registry=TrialRegistry(),
        config=FunnelConfig(git_sha=sha, costs=cost_report),
    ).run()

    record.final_status            # judged | cryo | graveyard | (unchanged)
    record.disposition.cause       # the SPEC §9 taxonomy cause, when it died
    record.graduation_blockers     # what still stands between it and ALIVE
    record.holdout_status          # always "not run" — RULES §1

Assembling those four arguments for a REAL tribute on REAL recorded data is
:mod:`funnel.run` (``python -m funnel.run T-0002 [--dry-run]``), which builds
them through :mod:`funnel.bindings` (which code a manifest names, and the
±50% surface its registered parameters imply), :mod:`funnel.data` (recorded
data read only through a holdout-clamped ``PITLoader.for_tribute``) and
:mod:`funnel.assembly` (the trial counter, the cost stack, and the SPEC §8
step-1 audit client — which it refuses to invent). Those modules are not
imported here: they pull in the store, the cost model and the sweep harness,
and a package that merely describes the funnel should not need any of them
(D-112).

This package composes; it does not compute. Every statistic comes from
``gamemaker``, every charge from ``prosecutor``, every threshold from
SPEC/RULES as those packages quote them, the state machine from
``lifecycle``, validation from ``intake``, trials from ``cornucopia.trials``,
and cells from ``sweep``. Nothing here reimplements any of it.

Three invariants, each enforced structurally rather than by convention:

**The locked holdout is unreachable.** No function, dataclass field or
configuration option in this package accepts holdout data. The record's
``holdout_status`` is the constant ``gamemaker.verdict.HOLDOUT_NOT_RUN`` and
:class:`funnel.record.TributeRecord` raises on any other value. RULES §1.

**A funnel run can never graduate a tribute.** ``judged`` is the ceiling, and
every record carries the list of conditions still outstanding for RULES §2
ALIVE — the gauntlet's own ``graduation_blocked_by`` verbatim, plus this run's
unproven gates and unanswered material objections.

**A funnel run can kill.** :mod:`funnel.disposition` maps confirmed defects
onto SPEC §9's two lists, with the sentence each mapping rests on and a flag
saying whether that mapping is pre-registered. :mod:`funnel.rehearsal` builds
synthetic tributes with known planted defects so that both directions — the
kill and the acquittal — are tested rather than assumed.
"""
from funnel.disposition import (
    CryoPolicy,
    Destination,
    Disposition,
    decide,
    graduation_blockers,
)
from funnel.dossier import build_dossier
from funnel.errors import (
    DispositionError,
    FunnelError,
    HoldoutReachError,
    TrialCounterUnavailable,
    UncountedTrialsError,
)
from funnel.integrity import ChannelIntegrity, IntegrityReport, check_frames
from funnel.record import Artifact, TributeRecord
from funnel.runner import FunnelConfig, TributeFunnel
from funnel.stages import StageName, StageOutcome, StageResult
from funnel.store import NullStore, StoreReceipt, SupabaseArtifactStore
from funnel.sweeps import (
    ArenaSweepRunner,
    MatrixSweepRunner,
    SweepOutcome,
    SweepRunner,
    TrialRef,
)

__all__ = [
    "ArenaSweepRunner",
    "Artifact",
    "ChannelIntegrity",
    "CryoPolicy",
    "Destination",
    "Disposition",
    "DispositionError",
    "FunnelConfig",
    "FunnelError",
    "HoldoutReachError",
    "IntegrityReport",
    "MatrixSweepRunner",
    "NullStore",
    "StageName",
    "StageOutcome",
    "StageResult",
    "StoreReceipt",
    "SupabaseArtifactStore",
    "SweepOutcome",
    "SweepRunner",
    "TrialCounterUnavailable",
    "TrialRef",
    "TributeFunnel",
    "TributeRecord",
    "UncountedTrialsError",
    "build_dossier",
    "check_frames",
    "decide",
    "graduation_blockers",
]
