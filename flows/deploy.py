"""Prefect wiring for every standing loop (SPEC §16, §9, §12).

Mirrors ``cornucopia/qc/flows.py``'s ``serve_flows``: ``prefect`` is imported
lazily (or, for tests, injected) so importing this module — and every other
module in this package — never requires Prefect to be installed. ``serve``
is the only function in this package that binds real Prefect decorators
around the pure logic in ``warden.py``, the two delegated loops (``qc_flow``,
``recorder_flow`` — Track AK, real logic delegated to ``cornucopia.qc.flows``,
never reimplemented) and the two loops with native bodies (``mentor_flow``,
``allocator_flow`` — Track AV); nothing here runs a flow body at import time.

Seven deployments now: the original five (SPEC §16's numbered loops) plus
the Bench review (SPEC §9 / D-098) and the hourly reconciliation sweep
(SPEC §12), added when the loops' outputs were made durable. None of them
pretends: the Mentor loop drafts and never registers; the Allocator/Report
loop proposes and never applies; the Bench loop files memos and transitions
nothing; the reconciliation sweep alerts and records a halt but cannot halt
anything itself; the recorder is never touched by any of them.

Five have real bodies — the Warden (``warden.run_once``), the Mentor loop
(``mentor_flow.run_once``), the Allocator/Report loop
(``allocator_flow.generate_report``), the Bench review
(``bench_flow.run_once``) and the reconciliation sweep
(``reconcile_flow.run_once``). Two delegate to ``cornucopia.qc.flows``
(``recorder-health``, ``nightly-qc``).

A real body is not the same as a wired production dependency: the Mentor,
Allocator, Bench and reconciliation loops each still have at least one
``default_dependencies()`` entry that raises ``NotImplementedError`` on
first use, naming what does not exist. Scheduling one of those against a
live Prefect server fails on schedule, loudly — which is the intended
behaviour, and the reason none of them was given a plausible-looking stub.

``prefect_module`` and every ``*_dependencies`` bundle are injectable so
``tests/flows/test_deploy.py`` can exercise the actual deployment wiring
(names, schedules, dependency declarations) against a fake Prefect shim and
fake dependencies, without the real ``prefect`` package or any of the
not-yet-built production infrastructure each loop's own
``default_dependencies()`` flags. ``build_deployments`` must stay
constructible with none of the heavy service dependencies installed (D-112);
``tests/flows/test_no_live_infrastructure.py`` proves it with those modules
blocked at ``sys.meta_path``.
"""
from __future__ import annotations

from typing import Any, Optional, Union

from . import allocator_flow, bench_flow, mentor_flow, reconcile_flow, warden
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
    bench_dependencies: Optional[dict] = None,
    reconcile_dependencies: Optional[dict] = None,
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

    Every dependency bundle is read with ``.get`` rather than ``[]`` for the
    keys added after a loop first shipped (``store``, ``policy``): a caller
    holding an older bundle gets the loop it had, not a ``KeyError`` at
    deployment-definition time.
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
    b_deps = (
        bench_dependencies if bench_dependencies is not None else bench_flow.default_dependencies()
    )
    r_deps = (
        reconcile_dependencies
        if reconcile_dependencies is not None
        else reconcile_flow.default_dependencies()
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
            a_deps["live_record_source"],
            a_deps["reconciliation_source"],
            a_deps["alerter"],
            store=a_deps.get("store"),
        )

    @flow(name=bench_flow.BENCH_LOOP.name)
    def bench_review_flow() -> bench_flow.BenchRunResult:
        return bench_flow.run_once(
            b_deps["roster"],
            b_deps["record_source"],
            b_deps["alerter"],
            policy=b_deps.get("policy"),
            store=b_deps.get("store"),
        )

    @flow(name=reconcile_flow.RECONCILE_LOOP.name)
    def reconciliation_sweep_flow() -> reconcile_flow.ReconciliationSweepResult:
        return reconcile_flow.run_once(
            r_deps["reconciliation_source"], r_deps["alerter"], store=r_deps.get("store")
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
        bench_flow.BENCH_LOOP.name: bench_review_flow.to_deployment(
            name="scheduled", cron=bench_flow.BENCH_LOOP.schedule
        ),
        reconcile_flow.RECONCILE_LOOP.name: reconciliation_sweep_flow.to_deployment(
            name="scheduled", cron=reconcile_flow.RECONCILE_LOOP.schedule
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
    """Serve every standing loop under Prefect. Needs
    ``requirements-services.txt``. Uses Prefect's local ephemeral API when no
    ``PREFECT_API_URL`` is configured, same as ``cornucopia.qc.flows.serve_flows``.
    """
    import prefect

    deployments = build_deployments(prefect_module=prefect)
    prefect.serve(*deployments.values())
