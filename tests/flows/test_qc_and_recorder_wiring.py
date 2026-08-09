"""QC and recorder-health are WIRED, not reimplemented (Track AK): they must
delegate to the real ``cornucopia.qc.flows`` machinery, source their schedule
from ``cornucopia.qc.config.QCConfig``, and never swallow a mid-run failure.

Exercised entirely with fakes/monkeypatches — no real ArcticDB store or
Slack webhook needed, matching the rest of ``tests/flows``.
"""
from __future__ import annotations

import pytest

from flows.qc_flow import QC_LOOP, qc_flow, run_qc_loop
from flows.recorder_flow import RECORDER_LOOP, check_recorder_health_loop, recorder_flow


class _FakeConfig:
    nightly_cron = "30 3 * * *"
    health_interval_seconds = 900.0


class _Boom(RuntimeError):
    pass


# -- schedule sourced from config, not duplicated as a literal ---------------

def test_qc_schedule_matches_the_real_qc_config():
    from cornucopia.qc.config import QCConfig

    assert QC_LOOP.schedule == QCConfig().nightly_cron


def test_recorder_health_schedule_matches_the_real_qc_config_interval():
    from cornucopia.qc.config import QCConfig

    config = QCConfig()
    assert RECORDER_LOOP.schedule == f"every {config.health_interval_seconds:.0f}s"


# -- injected fakes: prove delegation, not reimplementation ------------------

def test_qc_loop_delegates_to_the_injected_runner_and_returns_its_result():
    calls = []

    def fake_runner(config, now=None):
        calls.append((config, now))
        return "qc-report"

    result = run_qc_loop(config=_FakeConfig(), runner=fake_runner)

    assert result == "qc-report"
    assert len(calls) == 1
    assert calls[0][0].__class__ is _FakeConfig


def test_recorder_health_loop_delegates_to_the_injected_checker_and_returns_its_result():
    calls = []

    def fake_checker(config, now=None):
        calls.append((config, now))
        return ["stale-feed"]

    result = check_recorder_health_loop(config=_FakeConfig(), checker=fake_checker)

    assert result == ["stale-feed"]
    assert len(calls) == 1


def test_qc_flow_and_recorder_flow_wrappers_forward_through_the_loop_object():
    """``qc_flow``/``recorder_flow`` (what deploy.py's generic wrapper calls)
    must be a thin pass-through to QC_LOOP.run()/RECORDER_LOOP.run(), not a
    second, parallel implementation.
    """
    sentinel = object()

    def fake_runner(config, now=None):
        return sentinel

    assert qc_flow(config=_FakeConfig(), runner=fake_runner) is sentinel

    def fake_checker(config, now=None):
        return sentinel

    assert recorder_flow(config=_FakeConfig(), checker=fake_checker) is sentinel


# -- the central proof: a mid-run raise is reported, never swallowed ---------

def test_qc_loop_raises_mid_run_failure_and_does_not_swallow_it():
    def exploding_runner(config, now=None):
        raise _Boom("arctic store unreachable")

    with pytest.raises(_Boom, match="arctic store unreachable"):
        run_qc_loop(config=_FakeConfig(), runner=exploding_runner)


def test_recorder_health_loop_raises_mid_run_failure_and_does_not_swallow_it():
    def exploding_checker(config, now=None):
        raise _Boom("arctic store unreachable")

    with pytest.raises(_Boom, match="arctic store unreachable"):
        check_recorder_health_loop(config=_FakeConfig(), checker=exploding_checker)


def test_qc_loop_object_raises_mid_run_failure_through_run(monkeypatch):
    """Same proof, but through the public WiredLoop.run() surface that
    deploy.py's Prefect wrapper actually calls — not just the free function.
    """
    import cornucopia.qc.flows as real_qc_flows

    def boom(config, now=None):
        raise _Boom("audit blew up")

    monkeypatch.setattr(real_qc_flows, "run_once", boom)

    with pytest.raises(_Boom, match="audit blew up"):
        QC_LOOP.run()


def test_recorder_loop_object_raises_mid_run_failure_through_run(monkeypatch):
    import cornucopia.qc.flows as real_qc_flows

    def boom(config, now=None):
        raise _Boom("health check blew up")

    monkeypatch.setattr(real_qc_flows, "check_health", boom)

    with pytest.raises(_Boom, match="health check blew up"):
        RECORDER_LOOP.run()


# -- default wiring really does call cornucopia.qc.flows, not a stand-in -----

def test_default_qc_wiring_calls_cornucopia_qc_flows_run_once(monkeypatch):
    import cornucopia.qc.flows as real_qc_flows

    calls = []

    def fake_run_once(config, now=None):
        calls.append(config)
        return "ok"

    monkeypatch.setattr(real_qc_flows, "run_once", fake_run_once)

    assert qc_flow() == "ok"
    assert len(calls) == 1


def test_default_recorder_health_wiring_calls_cornucopia_qc_flows_check_health(monkeypatch):
    import cornucopia.qc.flows as real_qc_flows

    calls = []

    def fake_check_health(config, now=None):
        calls.append(config)
        return []

    monkeypatch.setattr(real_qc_flows, "check_health", fake_check_health)

    assert recorder_flow() == []
    assert len(calls) == 1
