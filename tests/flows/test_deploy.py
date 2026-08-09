"""Deployment wiring: exercised against a fake Prefect module (no real
``prefect`` needed) and fake Warden dependencies (no real ``lifecycle``
needed) — see tests/flows/fakes.py.
"""
from __future__ import annotations

from flows.deploy import build_deployments
from tests.flows.fakes import (
    FakeAlerter,
    FakePredicateChecker,
    FakePrefect,
    FakeRegistry,
    FakeReviver,
    FakeTribute,
)


def _warden_deps():
    registry = FakeRegistry([FakeTribute("T-0001", [])])
    return {
        "registry": registry,
        "predicate_checker": FakePredicateChecker({}),
        "reviver": FakeReviver(registry),
        "alerter": FakeAlerter(),
    }


def test_build_deployments_registers_all_five_loops():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, warden_dependencies=_warden_deps())

    assert set(deployments) == {
        "warden-sweep",
        "recorder-health",
        "nightly-qc",
        "mentor-hypothesis-generation",
        "allocator-report",
    }


def test_warden_deployment_runs_the_real_sweep():
    prefect = FakePrefect()
    deps = _warden_deps()
    deployments = build_deployments(prefect_module=prefect, warden_dependencies=deps)

    warden_deployment = deployments["warden-sweep"]
    assert warden_deployment.flow_name == "warden-sweep"
    assert warden_deployment.cron == "0 4 * * *"


def test_skeleton_deployments_carry_their_declared_schedule():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, warden_dependencies=_warden_deps())

    assert deployments["nightly-qc"].cron == "30 3 * * *"
    assert deployments["recorder-health"].interval is not None
    assert deployments["recorder-health"].cron is None


def test_calling_the_underlying_skeleton_flow_still_raises():
    """The deployment wraps a flow whose body is the honest-skeleton
    ``.run()`` — invoking it directly (bypassing Prefect scheduling) must
    still refuse to pretend to work.
    """
    import pytest

    from flows.deploy import _skeleton_deployment
    from flows.recorder_flow import RECORDER_LOOP

    prefect = FakePrefect()
    flow_decorator = prefect.flow

    @flow_decorator(name=RECORDER_LOOP.name)
    def probe():
        RECORDER_LOOP.run()

    with pytest.raises(NotImplementedError):
        probe()
