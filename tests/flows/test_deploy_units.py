"""Structural checks on the checked-in ``deploy/`` systemd unit files
(D-150: the units that run on the droplet are files in this repo, reviewable
and testable rather than pasted-once heredocs).

Nothing here starts systemd, imports ``prefect``, or touches the droplet —
these read the unit files as text (and, for the ExecStart check, resolve a
``-m`` target with ``importlib.util.find_spec`` the same way ``python -m``
itself would, without running any module body).
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

DEPLOY_DIR = Path("deploy")


def _service_files() -> "list[Path]":
    return sorted(DEPLOY_DIR.glob("*.service"))


def _timer_files() -> "list[Path]":
    return sorted(DEPLOY_DIR.glob("*.timer"))


def _field(text: str, key: str) -> "list[str]":
    return re.findall(rf"^{key}=(.*)$", text, flags=re.MULTILINE)


def test_every_timer_has_a_matching_service():
    timers = _timer_files()
    assert timers, "deploy/ has no *.timer files — this test would pass vacuously"
    for timer in timers:
        service = timer.with_suffix(".service")
        assert service.exists(), f"{timer.name} has no matching {service.name}"


def test_every_service_execstart_names_something_that_actually_runs():
    """``-m <module>`` must resolve to a real, importable module in this
    repo (the shape every ``flows.*`` standing loop uses); a direct script
    path — ``commonwealth-recorder``/``commonwealth-kalshi``, the two
    long-lived ``Restart=always`` daemons with no timer — must exist on
    disk. Either way, ExecStart never points at nothing.
    """
    services = _service_files()
    assert services, "deploy/ has no *.service files — this test would pass vacuously"
    for service in services:
        text = service.read_text()
        execstarts = _field(text, "ExecStart")
        assert execstarts, f"{service.name} has no ExecStart"
        for execstart in execstarts:
            parts = execstart.split()
            assert parts and parts[0].endswith("/python"), (
                f"{service.name}: ExecStart does not run python: {execstart!r}"
            )
            if "-m" in parts:
                module = parts[parts.index("-m") + 1]
                spec = importlib.util.find_spec(module)
                assert spec is not None, f"{service.name}: -m {module} is not importable"
            else:
                script = parts[-1]
                assert Path(script).exists(), (
                    f"{service.name}: script {script!r} does not exist in this repo"
                )


def test_every_service_logs_under_data():
    services = _service_files()
    assert services
    for service in services:
        text = service.read_text()
        for key in ("StandardOutput", "StandardError"):
            values = _field(text, key)
            assert values, f"{service.name} has no {key}"
            for value in values:
                assert value.startswith("append:/opt/commonwealth/data/"), (
                    f"{service.name}: {key}={value!r} is not a log path under data/"
                )


def test_the_new_bench_and_reconcile_units_follow_the_established_conventions():
    """Pins this track's two new pairs against the exact shape
    ``commonwealth-qc.{service,timer}``/``commonwealth-warden.{service,timer}``
    already established: WorkingDirectory, oneshot, EnvironmentFile, the
    ``-m flows.<name>`` ExecStart, log path, and a Persistent timer.
    """
    for name, module, log in (
        ("bench", "flows.bench_flow", "bench.log"),
        ("reconcile", "flows.reconcile_flow", "reconcile.log"),
    ):
        service = (DEPLOY_DIR / f"commonwealth-{name}.service").read_text()
        timer = (DEPLOY_DIR / f"commonwealth-{name}.timer").read_text()

        assert "WorkingDirectory=/opt/commonwealth" in service
        assert "Type=oneshot" in service
        assert "EnvironmentFile=-/opt/commonwealth/.env" in service
        assert f"ExecStart=/opt/commonwealth/.venv/bin/python -m {module}" in service
        assert f"StandardOutput=append:/opt/commonwealth/data/{log}" in service
        assert f"StandardError=append:/opt/commonwealth/data/{log}" in service

        assert "Persistent=true" in timer
        assert "WantedBy=timers.target" in timer


def test_bench_timer_matches_the_flow_s_own_declared_schedule():
    """The install convention (commonwealth-qc.timer's own header comment,
    D-150): the systemd ``OnCalendar`` is kept in sync BY HAND with the
    schedule the Python module declares, since a timer cannot read it. This
    proves the two currently agree, so a future change to one that forgets
    the other fails here instead of drifting silently.
    """
    from flows.bench_flow import BENCH_LOOP

    minute, hour = BENCH_LOOP.schedule.split()[:2]
    timer = (DEPLOY_DIR / "commonwealth-bench.timer").read_text()
    assert f"OnCalendar=*-*-* {int(hour):02d}:{int(minute):02d}:00 UTC" in timer


def test_reconcile_timer_is_hourly_matching_reconcile_loop_schedule():
    from flows.reconcile_flow import RECONCILE_LOOP

    assert RECONCILE_LOOP.schedule == "0 * * * *"  # SPEC §12's own requirement
    timer = (DEPLOY_DIR / "commonwealth-reconcile.timer").read_text()
    assert "OnCalendar=*-*-* *:00:00 UTC" in timer


def test_the_dsr_recheck_unit_follows_the_established_conventions():
    """RULES §2 / D-137's C22: pins the new pair against the same shape
    every other standing-loop unit pair already follows."""
    service = (DEPLOY_DIR / "commonwealth-dsr-recheck.service").read_text()
    timer = (DEPLOY_DIR / "commonwealth-dsr-recheck.timer").read_text()

    assert "WorkingDirectory=/opt/commonwealth" in service
    assert "Type=oneshot" in service
    assert "EnvironmentFile=-/opt/commonwealth/.env" in service
    assert "ExecStart=/opt/commonwealth/.venv/bin/python -m flows.dsr_recheck_flow" in service
    assert "StandardOutput=append:/opt/commonwealth/data/dsr_recheck.log" in service
    assert "StandardError=append:/opt/commonwealth/data/dsr_recheck.log" in service

    assert "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer


def test_dsr_recheck_timer_matches_the_flow_s_own_declared_schedule():
    from flows.dsr_recheck_flow import DSR_RECHECK_LOOP

    minute, hour = DSR_RECHECK_LOOP.schedule.split()[:2]
    timer = (DEPLOY_DIR / "commonwealth-dsr-recheck.timer").read_text()
    assert f"OnCalendar=*-*-* {int(hour):02d}:{int(minute):02d}:00 UTC" in timer
