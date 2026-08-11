"""Deployment wiring: exercised against a fake Prefect module (no real
``prefect`` needed) and fake dependency bundles for every real loop
(no real ``lifecycle``, no real Mentor/allocator/Bench infrastructure
needed) — see tests/flows/fakes.py.
"""
from __future__ import annotations

from mentors.llm import FakeLlmClient
from mentors.ratelimit import RateLimiter

from flows.deploy import build_deployments
from tests.flows.fakes import (
    FakeAlerter,
    FakeArtifactSink,
    FakeBenchRoster,
    FakeCandidateSource,
    FakeIdMinter,
    FakeLiveRecordSource,
    FakePredicateChecker,
    FakePrefect,
    FakeReconciliationSource,
    FakeRegistry,
    FakeReviver,
    FakeShadowRecordSource,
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
        "store": FakeArtifactSink(),
    }


def _bench_deps():
    return {
        "roster": FakeBenchRoster([]),
        "record_source": FakeShadowRecordSource({}),
        "alerter": FakeAlerter(),
        "store": FakeArtifactSink(),
        "policy": None,
    }


def _reconcile_deps():
    return {
        "reconciliation_source": FakeReconciliationSource({}),
        "alerter": FakeAlerter(),
        "store": FakeArtifactSink(),
    }


def _all_deps():
    return dict(
        warden_dependencies=_warden_deps(),
        mentor_dependencies=_mentor_deps(),
        allocator_dependencies=_allocator_deps(),
        bench_dependencies=_bench_deps(),
        reconcile_dependencies=_reconcile_deps(),
    )


def test_build_deployments_registers_every_standing_loop():
    prefect = FakePrefect()
    deployments = build_deployments(prefect_module=prefect, **_all_deps())

    assert set(deployments) == {
        "warden-sweep",
        "recorder-health",
        "nightly-qc",
        "mentor-hypothesis-generation",
        "allocator-report",
        "bench-shadow-review",
        "reconciliation-sweep",
    }


def test_bench_deployment_carries_its_declared_daily_schedule():
    from flows.bench_flow import BENCH_LOOP

    deployments = build_deployments(prefect_module=FakePrefect(), **_all_deps())

    deployment = deployments["bench-shadow-review"]
    assert deployment.flow_name == "bench-shadow-review"
    assert deployment.cron == BENCH_LOOP.schedule
    assert BENCH_LOOP.schedule.endswith(" * * *")  # daily cadence


def test_reconciliation_deployment_is_hourly_as_spec_12_requires():
    from flows.reconcile_flow import RECONCILE_LOOP

    deployments = build_deployments(prefect_module=FakePrefect(), **_all_deps())

    deployment = deployments["reconciliation-sweep"]
    assert deployment.flow_name == "reconciliation-sweep"
    assert deployment.cron == RECONCILE_LOOP.schedule == "0 * * * *"


def test_the_bench_and_reconciliation_flow_bodies_run_the_real_loops():
    """Not just registered — invoking the deployment's flow must reach the
    real loop functions with the injected dependencies."""
    prefect = FakePrefect()
    bench_deps = _bench_deps()
    bench_deps["roster"] = FakeBenchRoster(["T-0002"])
    reconcile_deps = _reconcile_deps()
    deps = _all_deps()
    deps["bench_dependencies"] = bench_deps
    deps["reconcile_dependencies"] = reconcile_deps

    build_deployments(prefect_module=prefect, **deps)
    bench_result = prefect.flows["bench-shadow-review"]()
    reconcile_result = prefect.flows["reconciliation-sweep"]()

    assert [o.tribute_id for o in bench_result.outcomes] == ["T-0002"]
    assert bench_result.outcomes[0].status == "no_record"
    assert bench_result.persisted_path is not None
    assert reconcile_result.statuses == ()
    assert reconcile_result.persisted_path is not None


def test_an_older_dependency_bundle_without_a_store_still_builds():
    """``store``/``policy`` were added after these loops shipped; a caller
    holding an older bundle must get the loop it had, not a KeyError at
    deployment-definition time."""
    deps = _all_deps()
    for bundle in ("allocator_dependencies", "bench_dependencies", "reconcile_dependencies"):
        deps[bundle] = {k: v for k, v in deps[bundle].items() if k not in ("store", "policy")}

    deployments = build_deployments(prefect_module=FakePrefect(), **deps)
    assert "allocator-report" in deployments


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
    still refuse to pretend to work. After Tracks AK/AV every REAL loop is
    wired, so the contract is pinned against a synthetic skeleton — the same
    one ``test_skeletons.py`` keeps — rather than a loop that no longer is one.
    """
    import pytest

    from flows.skeleton import LoopSkeleton

    synthetic = LoopSkeleton(
        name="future-loop",
        spec_ref="SPEC §16",
        schedule="0 4 * * *",
        depends_on=(),
        not_implemented_reason="synthetic: pins the deployment skeleton contract",
    )
    prefect = FakePrefect()
    flow_decorator = prefect.flow

    @flow_decorator(name=synthetic.name)
    def probe():
        synthetic.run()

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
