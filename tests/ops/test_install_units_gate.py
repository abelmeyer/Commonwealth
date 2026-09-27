"""The droplet gate's `install-units` action (W14, Round 20).

The gate is run for real under bash, with two constants rewritten in a copy
(the repo root it cd's into, and the systemd unit directory) and `systemctl`
replaced by a shim on PATH that records its arguments. Everything else is the
script exactly as it ships.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GATE = REPO / "ops" / "actions-gate.sh"
NEVER = ("commonwealth-recorder.service", "commonwealth-kalshi.service")

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _var(name: str, text: str | None = None) -> list[str]:
    text = text if text is not None else GATE.read_text()
    m = re.search(rf'^{name}="([^"]*)"$', text, re.M)
    assert m, f"{name} not found in the gate"
    return m.group(1).split()


def test_allowlist_never_includes_the_recorder_or_the_poller():
    units = _var("install_units")
    for unit in NEVER:
        assert unit not in units
    assert not any(u.startswith(("commonwealth-recorder.", "commonwealth-kalshi.")) for u in units)


def test_allowlist_is_real_files_and_starts_only_allowlisted_timers():
    units, timers = _var("install_units"), _var("install_timers")
    assert "commonwealth-dsr-recheck.timer" in timers
    for u in units:
        assert (REPO / "deploy" / u).is_file(), u
    for t in timers:
        assert t.endswith(".timer") and t in units
    # no allowlisted service may run the recorder or the poller under another name
    for u in units:
        body = (REPO / "deploy" / u).read_text()
        exec_lines = [ln for ln in body.splitlines() if ln.startswith("ExecStart")]
        for ln in exec_lines:
            assert "run_recorder" not in ln and "kalshi" not in ln.lower(), ln


def test_workflow_offers_the_action():
    wf = (REPO / ".github" / "workflows" / "droplet.yml").read_text()
    assert re.search(r"^\s+- install-units$", wf, re.M)


# -- run the gate --------------------------------------------------------------

def _staged(tmp_path: Path, *, units: str | None = None) -> tuple[Path, Path, Path]:
    text = GATE.read_text()
    unit_dir = tmp_path / "systemd"
    unit_dir.mkdir()
    text = text.replace("cd /opt/commonwealth\n", f"cd {REPO}\n", 1)
    text = text.replace('cd "${COMMONWEALTH_REPO:-/opt/commonwealth}"\n', f"cd {REPO}\n", 1)
    text = text.replace("unit_dir=/etc/systemd/system\n", f"unit_dir={unit_dir}\n", 1)
    if units is not None:
        text = re.sub(r'^install_units="[^"]*"$', f'install_units="{units}"', text, count=1, flags=re.M)
    gate = tmp_path / "gate.sh"
    gate.write_text(text)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "systemctl.log"
    shim = bindir / "systemctl"
    shim.write_text(f'#!/usr/bin/env bash\necho "$*" >> {log}\n'
                    'case "$1" in is-active) echo active ;; esac\n')
    shim.chmod(0o755)
    return gate, unit_dir, log


def _run(gate: Path, tmp_path: Path, command: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, SSH_ORIGINAL_COMMAND=command,
               PATH=f"{tmp_path / 'bin'}:{os.environ.get('PATH', '')}")
    return subprocess.run(["bash", str(gate)], env=env, capture_output=True, text=True, timeout=30)


def test_install_units_copies_reloads_and_starts_only_the_timer(tmp_path):
    gate, unit_dir, log = _staged(tmp_path)
    out = _run(gate, tmp_path, "install-units")
    assert out.returncode == 0, out.stdout + out.stderr
    assert sorted(p.name for p in unit_dir.iterdir()) == sorted(_var("install_units"))
    for p in unit_dir.iterdir():
        assert p.read_bytes() == (REPO / "deploy" / p.name).read_bytes()
    calls = log.read_text().splitlines()
    assert calls[0] == "daemon-reload"
    assert "enable --now commonwealth-dsr-recheck.timer" in calls
    started = [c for c in calls if c.startswith(("enable", "start", "restart"))]
    assert started == ["enable --now commonwealth-dsr-recheck.timer"]


def test_install_units_takes_no_argument(tmp_path):
    gate, unit_dir, log = _staged(tmp_path)
    out = _run(gate, tmp_path, "install-units commonwealth-recorder.service")
    assert out.returncode == 64 and "REFUSED" in out.stdout
    assert not any(unit_dir.iterdir()) and not log.exists()


@pytest.mark.parametrize("tampered", [
    "commonwealth-dsr-recheck.timer commonwealth-recorder.service",
    "commonwealth-kalshi.service",
])
def test_a_tampered_allowlist_is_refused_before_anything_is_copied(tmp_path, tampered):
    gate, unit_dir, log = _staged(tmp_path, units=tampered)
    out = _run(gate, tmp_path, "install-units")
    assert out.returncode == 64 and "never installed" in out.stdout
    assert not any(unit_dir.iterdir()) and not log.exists()


def test_unknown_action_lists_install_units(tmp_path):
    gate, _, _ = _staged(tmp_path)
    out = _run(gate, tmp_path, "reboot")
    assert out.returncode == 64 and "install-units" in out.stdout
