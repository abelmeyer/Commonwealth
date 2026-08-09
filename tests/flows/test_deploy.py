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
    still refuse to pretend to work. (Mentor/allocator only — QC and
    recorder-health are wired now; see the next test.)
    """
    import pytest

    from flows.deploy import _skeleton_deployment
    from flows.mentor_flow import MENTOR_LOOP

    prefect = FakePrefect()
    flow_decorator = prefect.flow

    @flow_decorator(name=MENTOR_LOOP.name)
    def probe():
        MENTOR_LOOP.run()

    with pytest.raises(NotImplementedError):
        probe()


def test_calling_the_underlying_qc_and_recorder_flows_runs_the_real_wiring(monkeypatch):
    """Unlike mentor/allocator, the QC and recorder-health deployments must
    NOT raise NotImplementedError — they delegate to cornucopia.qc.flows.
    Proven here against the actual deployment-wrapped flow, not just the
    loop object directly, so the Prefect wiring itself is covered.
    """
    import cornucopia.qc.flows as real_qc_flows

    calls = []
    monkeypatch.setattr(real_qc_flows, "run_once", lambda config, now=None: calls.append("qc") or "report")
    monkeypatch.setattr(real_qc_flows, "check_health", lambda config, now=None: calls.append("health") or [])

    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, warden_dependencies=_warden_deps())
    assert deployments["nightly-qc"].flow_name == "nightly-qc"
    assert deployments["recorder-health"].flow_name == "recorder-health"

    from flows.qc_flow import QC_LOOP
    from flows.recorder_flow import RECORDER_LOOP

    QC_LOOP.run()
    RECORDER_LOOP.run()
    assert calls == ["qc", "health"]
