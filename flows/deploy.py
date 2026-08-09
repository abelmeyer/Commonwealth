"""Prefect wiring for all five standing loops (SPEC §16).

Mirrors ``cornucopia/qc/flows.py``'s ``serve_flows``: ``prefect`` is imported
lazily (or, for tests, injected) so importing this module — and every other
module in this package — never requires Prefect to be installed. ``serve``
is the only function in this package that binds real Prefect decorators
around the pure logic in ``warden.py``, the two delegated loops (``qc_flow``,
``recorder_flow`` — Track AK, real logic delegated to ``cornucopia.qc.flows``,
never reimplemented) and the two loops with native bodies (``mentor_flow``,
``allocator_flow`` — Track AV); nothing here runs a flow body at import time.

All five loops are real as of Tracks T + AK + AV. None of them pretends:
the Mentor loop drafts and never registers; the Allocator/Report loop
proposes and never applies; the recorder is never touched by any of them.

Three loops are real: the Warden (``warden.run_once``), the Mentor loop
(``mentor_flow.run_once``), and the Allocator/Report loop
(``allocator_flow.generate_report``). Two are still honest skeletons —
``recorder-health`` and ``nightly-qc`` — declaring their schedule and
dependencies without pretending to work (out of scope for this track; see
their own module docstrings).

``prefect_module`` and every ``*_dependencies`` bundle are injectable so
``tests/flows/test_deploy.py`` can exercise the actual deployment wiring
(names, schedules, dependency declarations) against a fake Prefect shim and
fake dependencies, without the real ``prefect`` package or any of the
not-yet-built production infrastructure each loop's own
``default_dependencies()`` flags.
"""
from __future__ import annotations

from typing import Any, Optional, Union

from . import allocator_flow, mentor_flow, warden
from .qc_flow import QC_LOOP
from .recorder_flow import RECORDER_LOOP
from .skeleton import LoopSkeleton, WiredLoop

StandingLoop = Union[LoopSkeleton, WiredLoop]

SKELETONS = (RECORDER_LOOP, QC_LOOP)


def build_deployments(
    prefect_module: Optional[Any] = None,
    warden_dependencies: Optional[dict] = None,
    mentor_dependencies: Optional[dict] = None,
    allocator_dependencies: Optional[dict] = None,
):
    """Assemble every standing-loop deployment. Returns whatever the given
    (or real) ``prefect`` module's ``.to_deployment(...)`` calls return, in a
    dict keyed by loop name, so the caller can pass them straight to
    ``prefect.serve(*deployments.values())``.

    ``prefect_module`` must expose ``flow`` (a decorator factory accepting
    ``name=``, matching the real ``prefect.flow`` signature closely enough
    for ``.to_deployment(name=..., cron=...)`` / ``.to_deployment(name=...,
    interval=...)`` to work) — real usage needs nothing installed beyond
    ``requirements-services.txt``; tests pass a minimal fake.
    """
    if prefect_module is None:  # pragma: no cover - requires prefect installed
        import prefect as prefect_module  # type: ignore[no-redef]

    flow = prefect_module.flow
    w_deps = warden_dependencies if warden_dependencies is not None else warden.default_dependencies()
    m_deps = mentor_dependencies if mentor_dependencies is not None else mentor_flow.default_dependencies()
    a_deps = (
        allocator_dependencies
        if allocator_dependencies is not None
        else allocator_flow.default_dependencies()
    )

    @flow(name="warden-sweep")
    def warden_sweep_flow() -> warden.WardenSweepResult:
        return warden.run_once(
            w_deps["registry"], w_deps["predicate_checker"], w_deps["reviver"], w_deps["alerter"]
        )

    @flow(name=mentor_flow.MENTOR_LOOP.name)
    def mentor_run_flow() -> mentor_flow.MentorRunResult:
        return mentor_flow.run_once(
            m_deps["candidate_source"],
            m_deps["llm_client"],
            m_deps["rate_limiter"],
            m_deps["id_minter"],
            m_deps["trial_counter"],
            m_deps["alerter"],
            model_name=m_deps["model_name"],
            output_dir=m_deps["output_dir"],
        )

    @flow(name=allocator_flow.ALLOCATOR_LOOP.name)
    def allocator_report_flow() -> allocator_flow.MorningReport:
        return allocator_flow.generate_report(
            a_deps["live_record_source"], a_deps["reconciliation_source"], a_deps["alerter"]
        )

    deployments = {
        "warden-sweep": warden_sweep_flow.to_deployment(
            name="nightly", cron="0 4 * * *"  # after QC (3:30) so predicates see fresh data
        ),
        mentor_flow.MENTOR_LOOP.name: mentor_run_flow.to_deployment(
            name="scheduled", cron=mentor_flow.MENTOR_LOOP.schedule
        ),
        allocator_flow.ALLOCATOR_LOOP.name: allocator_report_flow.to_deployment(
            name="scheduled", cron=allocator_flow.ALLOCATOR_LOOP.schedule
        ),
    }

    for skeleton in SKELETONS:
        deployments[skeleton.name] = _skeleton_deployment(flow, skeleton)

    return deployments


def _skeleton_deployment(flow, skeleton: StandingLoop):
    @flow(name=skeleton.name)
    def _skeleton_flow() -> None:
        skeleton.run()

    kwargs = {"name": "scheduled"}
    if skeleton.schedule.startswith("every "):
        import datetime

        seconds = float(skeleton.schedule.removeprefix("every ").removesuffix("s"))
        kwargs["interval"] = datetime.timedelta(seconds=seconds)
    else:
        kwargs["cron"] = skeleton.schedule

    return _skeleton_flow.to_deployment(**kwargs)


def serve() -> None:  # pragma: no cover - requires prefect + a scheduler, blocks forever
    """Serve all five standing loops under Prefect. Needs
    ``requirements-services.txt``. Uses Prefect's local ephemeral API when no
    ``PREFECT_API_URL`` is configured, same as ``cornucopia.qc.flows.serve_flows``.
    """
    import prefect

    deployments = build_deployments(prefect_module=prefect)
    prefect.serve(*deployments.values())
