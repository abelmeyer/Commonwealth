"""Deployment wiring: exercised against a fake Prefect module (no real
``prefect`` needed) and fake dependency bundles for all three real loops
(no real ``lifecycle``, no real Mentor/allocator infrastructure needed) —
see tests/flows/fakes.py.
"""
from __future__ import annotations

from mentors.llm import FakeLlmClient
from mentors.ratelimit import RateLimiter

from flows.deploy import build_deployments
from tests.flows.fakes import (
    FakeAlerter,
    FakeCandidateSource,
    FakeIdMinter,
    FakeLiveRecordSource,
    FakePredicateChecker,
    FakePrefect,
    FakeReconciliationSource,
    FakeRegistry,
    FakeReviver,
    FakeTribute,
    FakeTrialCounter,
)


def _warden_deps():
    registry = FakeRegistry([FakeTribute("T-0001", [])])
    return {
        "registry": registry,
        "predicate_checker": FakePredicateChecker({}),
        "reviver": FakeReviver(registry),
        "alerter": FakeAlerter(),
    }


def _mentor_deps():
    return {
        "candidate_source": FakeCandidateSource([]),
        "llm_client": FakeLlmClient([]),
        "rate_limiter": RateLimiter(max_per_window=5),
        "id_minter": FakeIdMinter(),
        "trial_counter": FakeTrialCounter(0),
        "alerter": FakeAlerter(),
        "model_name": "claude-sonnet-5",
        "output_dir": "drafts/mentor",
    }


def _allocator_deps():
    return {
        "live_record_source": FakeLiveRecordSource([]),
        "reconciliation_source": FakeReconciliationSource({}),
        "alerter": FakeAlerter(),
    }


def _all_deps():
    return dict(
        warden_dependencies=_warden_deps(),
        mentor_dependencies=_mentor_deps(),
        allocator_dependencies=_allocator_deps(),
    )


def test_build_deployments_registers_all_five_loops():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

    assert set(deployments) == {
        "warden-sweep",
        "recorder-health",
        "nightly-qc",
        "mentor-hypothesis-generation",
        "allocator-report",
    }


def test_warden_deployment_runs_the_real_sweep():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

    warden_deployment = deployments["warden-sweep"]
    assert warden_deployment.flow_name == "warden-sweep"
    assert warden_deployment.cron == "0 4 * * *"


def test_mentor_deployment_carries_its_declared_schedule():
    from flows.mentor_flow import MENTOR_LOOP

    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

    mentor_deployment = deployments["mentor-hypothesis-generation"]
    assert mentor_deployment.flow_name == "mentor-hypothesis-generation"
    assert mentor_deployment.cron == MENTOR_LOOP.schedule


def test_allocator_deployment_carries_its_declared_schedule():
    from flows.allocator_flow import ALLOCATOR_LOOP

    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

    allocator_deployment = deployments["allocator-report"]
    assert allocator_deployment.flow_name == "allocator-report"
    assert allocator_deployment.cron == ALLOCATOR_LOOP.schedule


def test_skeleton_deployments_carry_their_declared_schedule():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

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
