"""Prefect wiring for all five standing loops (SPEC §16).

Mirrors ``cornucopia/qc/flows.py``'s ``serve_flows``: ``prefect`` is imported
lazily (or, for tests, injected) so importing this module — and every other
module in this package — never requires Prefect to be installed. ``serve``
is the only function in this package that binds real Prefect decorators
around the pure logic in ``warden.py``, the two wired loops (``qc_flow``,
``recorder_flow`` — real logic, delegated to ``cornucopia.qc.flows``, never
reimplemented) and the two remaining honest skeletons (``mentor_flow``,
``allocator_flow``); nothing here runs a flow body at import time.

``prefect_module`` and ``warden_dependencies`` are injectable so
``tests/flows/test_deploy.py`` can exercise the actual deployment wiring
(names, schedules, dependency declarations, retry policy) against a fake
Prefect shim and fake Warden dependencies, without either the real ``prefect``
package or the real (not-yet-built) ``lifecycle`` package.
"""
from __future__ import annotations

from typing import Any, Optional, Union

from . import warden
from .allocator_flow import ALLOCATOR_LOOP
from .mentor_flow import MENTOR_LOOP
from .qc_flow import QC_LOOP
from .recorder_flow import RECORDER_LOOP
from .skeleton import LoopSkeleton, WiredLoop

StandingLoop = Union[LoopSkeleton, WiredLoop]

SKELETONS = (RECORDER_LOOP, QC_LOOP, MENTOR_LOOP, ALLOCATOR_LOOP)


def build_deployments(
    prefect_module: Optional[Any] = None,
    warden_dependencies: Optional[dict] = None,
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
    deps = warden_dependencies if warden_dependencies is not None else warden.default_dependencies()

    @flow(name="warden-sweep")
    def warden_sweep_flow() -> warden.WardenSweepResult:
        return warden.run_once(
            deps["registry"], deps["predicate_checker"], deps["reviver"], deps["alerter"]
        )

    deployments = {
        "warden-sweep": warden_sweep_flow.to_deployment(
            name="nightly", cron="0 4 * * *"  # after QC (3:30) so predicates see fresh data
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
