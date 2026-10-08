"""The droplet gate's tape-* actions and the runner's ship/verify/prune, against a
local directory standing in for R2 (D-193)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from cornucopia.tape import gate as G
from cornucopia.tape import layout as L
from cornucopia.tape import manifest as M
from cornucopia.tape import ship
from cornucopia.tape.writer import TapeWriter
from tests.tape.util import Clock, at, trades

REPO = Path(__file__).resolve().parents[2]
FEED = "KRAKEN.BTC-USD"


def _record(root, days=("2026-09-01",), feeds=("BTC-USD",)):
    """One part per (day, feed) at 10:00, sealed; returns the writer's clock."""
    first = days[0]
    y, m, d = (int(x) for x in first.split("-"))
    clock = Clock(at(y, m, d, 10))
    w = TapeWriter(root, now_fn=clock, nonce="w")
    for day in days:
        y, m, d = (int(x) for x in day.split("-"))
        clock.t = at(y, m, d, 10).timestamp()
        for sym in feeds:
            w.write("trades", trades(at(y, m, d, 10), n=3, symbol=sym))
        clock.advance(hours=1)
        w.roll()
    return clock


def _ready_root(tmp_path, days=("2026-09-01",)):
    root = tmp_path / "droplet"
    _record(root, days)
    G.compact(root, at(2026, 9, 30))
    return root


# -- gate: days / pull / prune ---------------------------------------------------

def test_days_lists_only_closed_compacted_days_with_hashes_from_disk(tmp_path):
    root = tmp_path / "droplet"
    _record(root, ("2026-09-01", "2026-09-02"))
    listing = G.days(root, at(2026, 9, 2, 12))
    assert listing["days"] == []                                  # 09-01 closed but not compacted
    assert {w["date"] for w in listing["waiting"]} == {"2026-09-01", "2026-09-02"}
    G.compact(root, at(2026, 9, 2, 12))
    listing = G.days(root, at(2026, 9, 2, 12))
    [day] = listing["days"]
    assert (day["channel"], day["feed"], day["date"], day["age_days"]) == ("trades", FEED, "2026-09-01", 1)
    [f] = day["files"]
    path = L.day_dir(root, "trades", FEED, "2026-09-01") / f["name"]
    assert f["sha256"] == M.sha256_file(path) and day["mismatch"] == []
    assert day["digest"] == M.day_digest(day["files"])
    json.dumps(listing)


def test_days_reports_a_file_whose_bytes_changed(tmp_path):
    root = _ready_root(tmp_path)
    [path] = L.day_dir(root, "trades", FEED, "2026-09-01").glob("live-c-*.parquet")
    path.write_bytes(path.read_bytes() + b"x")
    [day] = G.days(root, at(2026, 9, 30))["days"]
    assert day["mismatch"] == [path.name]


def test_pull_serves_only_a_listed_file_of_a_ready_day(tmp_path):
    import io

    root = _ready_root(tmp_path)
    [day] = G.days(root, at(2026, 9, 30))["days"]
    name = day["files"][0]["name"]
    buf = io.BytesIO()
    G.pull(root, "trades", FEED, "2026-09-01", name, buf, at(2026, 9, 30))
    assert M.sha256_bytes(buf.getvalue()) == day["files"][0]["sha256"]
    for bad in ("live-c-000000000000.parquet", "_manifest.json", "../../x.parquet"):
        with pytest.raises((G.Refused, L.LayoutError)):
            G.pull(root, "trades", FEED, "2026-09-01", bad, io.BytesIO(), at(2026, 9, 30))
    with pytest.raises(G.Refused, match="not closed"):
        G.pull(root, "trades", FEED, "2026-09-01", name, io.BytesIO(), at(2026, 9, 1, 12))


def test_prune_refuses_every_unsafe_case_and_deletes_nothing(tmp_path):
    root = _ready_root(tmp_path)
    d = L.day_dir(root, "trades", FEED, "2026-09-01")
    [day] = G.days(root, at(2026, 9, 30))["days"]
    digest = day["digest"]
    with pytest.raises(G.Refused, match="days old"):
        G.prune(root, "trades", FEED, "2026-09-01", digest, at(2026, 9, 15))   # exactly 14: too young
    with pytest.raises(G.Refused, match="does not match"):
        G.prune(root, "trades", FEED, "2026-09-01", "0" * 64, at(2026, 9, 30))
    with pytest.raises(G.Refused, match="64 lowercase hex"):
        G.prune(root, "trades", FEED, "2026-09-01", "abc", at(2026, 9, 30))
    (d / "live-20260901T22-stray.parquet").write_bytes(b"x")
    with pytest.raises(G.Refused, match="unlisted"):
        G.prune(root, "trades", FEED, "2026-09-01", digest, at(2026, 9, 30))
    (d / "live-20260901T22-stray.parquet").unlink()
    with pytest.raises(G.Refused, match="no local day"):
        G.prune(root, "trades", FEED, "2026-09-02", digest, at(2026, 9, 30))
    assert d.is_dir() and list(d.glob("live-c-*.parquet"))

    msg = G.prune(root, "trades", FEED, "2026-09-01", digest, at(2026, 9, 16))   # 15 days: allowed
    assert msg.startswith("PRUNED trades KRAKEN.BTC-USD 2026-09-01: 1 file(s), 3 rows")
    assert not d.exists() and not (L.tape_dir(root) / "trades").exists()


def test_prune_refuses_a_day_changed_after_the_listing(tmp_path):
    root = _ready_root(tmp_path)
    [day] = G.days(root, at(2026, 9, 30))["days"]
    [path] = L.day_dir(root, "trades", FEED, "2026-09-01").glob("live-c-*.parquet")
    path.write_bytes(path.read_bytes()[:-1] + b"\0")
    with pytest.raises(G.Refused, match="does not match"):
        G.prune(root, "trades", FEED, "2026-09-01", day["digest"], at(2026, 9, 30))
    assert path.exists()


# -- the shell gate ----------------------------------------------------------------

@pytest.fixture
def shell_gate(tmp_path):
    """ops/actions-gate.sh with its three fixed paths pointed at this checkout and a temp root."""
    root = tmp_path / "tape"
    text = (REPO / "ops" / "actions-gate.sh").read_text()
    text = text.replace("cd /opt/commonwealth\n", f"cd {REPO}\n", 1)
    text = text.replace('cd "${COMMONWEALTH_REPO:-/opt/commonwealth}"\n', f"cd {REPO}\n", 1)
    text = text.replace("tape_root=/opt/commonwealth/data/tape", f"tape_root={root}")
    text = text.replace("tape_py=/opt/commonwealth/.venv/bin/python", f"tape_py={sys.executable}")
    script = tmp_path / "gate.sh"
    script.write_text(text)

    def run(command):
        env = dict(os.environ, SSH_ORIGINAL_COMMAND=command)
        return subprocess.run(["bash", str(script)], env=env, capture_output=True, timeout=120)

    run.root = root
    return run


@pytest.mark.parametrize("command", [
    "tape-days now",
    "tape-compact x",
    "tape-pull trades KRAKEN.BTC-USD 2026-09-01",
    "tape-pull trades KRAKEN.BTC-USD 2026-09-01 live-c-0123456789ab.parquet extra",
    "tape-pull trades;id KRAKEN.BTC-USD 2026-09-01 live-c-0123456789ab.parquet",
    "tape-pull trades ../etc 2026-09-01 live-c-0123456789ab.parquet",
    "tape-pull trades KRAKEN.a..b 2026-09-01 live-c-0123456789ab.parquet",
    "tape-pull trades KRAKEN.BTC-USD 2026-9-1 live-c-0123456789ab.parquet",
    "tape-pull trades KRAKEN.BTC-USD 2026-09-01 hist-0001.parquet",
    "tape-pull trades KRAKEN.BTC-USD 2026-09-01 live-c-*.parquet",
    "tape-pull trades KRAKEN.BTC-USD 2026-09-01 $(id).parquet",
    "tape-prune trades KRAKEN.BTC-USD 2026-09-01 " + "A" * 64,
    "tape-prune trades KRAKEN.BTC-USD 2026-09-01 " + "0" * 63,
    "tape-prune Trades KRAKEN.BTC-USD 2026-09-01 " + "0" * 64,
])
def test_the_shell_gate_refuses_malformed_tape_commands(shell_gate, command):
    proc = shell_gate(command)
    assert proc.returncode == 64, (command, proc.stdout, proc.stderr)
    assert b"REFUSED" in proc.stderr and proc.stdout == b""


def test_the_shell_gate_runs_the_tape_actions(shell_gate):
    _record(shell_gate.root)
    proc = shell_gate("tape-compact")
    assert proc.returncode == 0 and b"compacted 1 part(s)" in proc.stdout
    proc = shell_gate("tape-days")
    listing = json.loads(proc.stdout)
    [day] = listing["days"]
    name = day["files"][0]["name"]
    proc = shell_gate(f"tape-pull trades {FEED} 2026-09-01 {name}")
    assert proc.returncode == 0 and M.sha256_bytes(proc.stdout) == day["files"][0]["sha256"]
    # a real day, a well-formed digest that does not match: the Python side refuses (65)
    proc = shell_gate(f"tape-prune trades {FEED} 2026-09-01 {'0' * 64}")
    assert proc.returncode == 65 and b"REFUSED" in proc.stdout
    assert L.day_dir(shell_gate.root, "trades", FEED, "2026-09-01").is_dir()


def test_the_existing_actions_still_refuse_arguments(shell_gate):
    proc = shell_gate("status now")
    assert proc.returncode == 64 and b"takes no argument" in proc.stdout


def test_the_gate_workflow_and_ship_workflow_agree_on_the_actions():
    gate = (REPO / "ops" / "actions-gate.sh").read_text()
    for action in ("tape-compact", "tape-days", "tape-pull", "tape-prune"):
        assert re.search(rf"^  {action}\)$", gate, re.M), action
    wf = (REPO / ".github" / "workflows" / "tape-ship.yml").read_text()
    assert 'cron: "15 1 * * *"' in wf and "workflow_dispatch" in wf
    # secrets reach only env, never a command line or an echo
    for line in wf.splitlines():
        if "secrets." in line:
            assert re.match(r"^\s+[A-Z0-9_]+: \$\{\{ secrets\.[A-Z0-9_]+ \}\}$", line), line
    assert "restart" not in wf.replace("Nothing here restarts", "")


# -- ship ----------------------------------------------------------------------------

def _ship(root, store, now, **kw):
    lines = []
    report = ship.ship(ship.LocalDroplet(root, now), store, log=lines.append, **kw)
    return report, lines


def test_ship_uploads_verifies_and_is_idempotent(tmp_path):
    root = tmp_path / "droplet"
    _record(root, ("2026-09-20", "2026-09-21"), feeds=("BTC-USD", "ETH-USD"))
    store = ship.DirStore(tmp_path / "r2")
    report, _ = _ship(root, store, at(2026, 9, 25))
    assert report.ok and report.days_verified == 4 and report.files_uploaded == 4 and report.pruned == []
    man = M.loads(store.get(f"tape/v1/trades/{FEED}/2026-09-20/_manifest.json"))
    [f] = man["files"]
    assert M.sha256_bytes(store.get(f"tape/v1/trades/{FEED}/2026-09-20/{f['name']}")) == f["sha256"]
    local = M.read(L.day_dir(root, "trades", FEED, "2026-09-20") / L.MANIFEST_NAME)
    assert man == local

    again, _ = _ship(root, store, at(2026, 9, 25))
    assert again.ok and again.files_uploaded == 0 and again.days_verified == 4


def test_ship_merges_with_a_historical_export_of_the_same_day(tmp_path):
    root = _ready_root(tmp_path, ("2026-09-20",))
    store = ship.DirStore(tmp_path / "r2")
    hist = M.new_manifest("trades", FEED, "2026-09-20", [M.file_entry("hist-0001.parquet", 7, 1, 2, "e" * 64, 10)])
    store.put(f"tape/v1/trades/{FEED}/2026-09-20/_manifest.json", M.dumps(hist))
    report, _ = _ship(root, store, at(2026, 9, 25))
    assert report.ok
    names = [f["name"] for f in M.loads(store.get(f"tape/v1/trades/{FEED}/2026-09-20/_manifest.json"))["files"]]
    assert names[0] == "hist-0001.parquet" and L.COMPACT_RE.match(names[1])


def test_ship_never_overwrites_a_different_file_of_the_same_name(tmp_path):
    root = _ready_root(tmp_path, ("2026-09-20",))
    [day] = G.days(root, at(2026, 9, 25))["days"]
    name = day["files"][0]["name"]
    store = ship.DirStore(tmp_path / "r2")
    key = f"tape/v1/trades/{FEED}/2026-09-20"
    store.put(f"{key}/{name}", b"someone else's bytes")
    store.put(f"{key}/_manifest.json", M.dumps(M.new_manifest(
        "trades", FEED, "2026-09-20", [M.file_entry(name, 3, 1, 2, "f" * 64, 20)])))
    report, _ = _ship(root, store, at(2026, 10, 30))
    assert not report.ok and "refusing to overwrite" in report.errors[0]
    assert store.get(f"{key}/{name}") == b"someone else's bytes"
    assert report.pruned == [] and L.day_dir(root, "trades", FEED, "2026-09-20").is_dir()


def test_prune_happens_only_after_r2_rereads_true_and_only_past_14_days(tmp_path):
    root = tmp_path / "droplet"
    _record(root, ("2026-09-01", "2026-09-20"))
    store = ship.DirStore(tmp_path / "r2")
    report, lines = _ship(root, store, at(2026, 9, 25))
    assert report.ok and len(report.pruned) == 1 and "2026-09-01" in report.pruned[0]
    assert not L.day_dir(root, "trades", FEED, "2026-09-01").exists()
    assert L.day_dir(root, "trades", FEED, "2026-09-20").is_dir()
    assert any(line.startswith("PRUNED") for line in lines)


def test_no_prune_when_r2_holds_different_bytes(tmp_path):
    root = _ready_root(tmp_path, ("2026-09-01",))
    store = ship.DirStore(tmp_path / "r2")
    report, _ = _ship(root, store, at(2026, 9, 10))           # shipped, too young to prune
    assert report.ok and report.pruned == []
    [obj] = (tmp_path / "r2").rglob("live-c-*.parquet")
    obj.write_bytes(b"bit rot in the bucket")
    report, _ = _ship(root, store, at(2026, 9, 30))
    assert not report.ok and "do not match" in report.errors[0]
    assert L.day_dir(root, "trades", FEED, "2026-09-01").is_dir()


def test_a_mismatched_local_day_is_not_shipped(tmp_path):
    root = _ready_root(tmp_path, ("2026-09-20",))
    [path] = L.day_dir(root, "trades", FEED, "2026-09-20").glob("live-c-*.parquet")
    path.write_bytes(path.read_bytes() + b"x")
    store = ship.DirStore(tmp_path / "r2")
    report, _ = _ship(root, store, at(2026, 9, 25))
    assert not report.ok and "disagree" in report.errors[0]
    assert not (tmp_path / "r2").exists()


def test_dry_run_compacts_uploads_and_prunes_nothing(tmp_path):
    root = tmp_path / "droplet"
    _record(root, ("2026-09-01",))
    G.compact(root, at(2026, 9, 30))
    store = ship.DirStore(tmp_path / "r2")
    report, lines = _ship(root, store, at(2026, 9, 30), dry_run=True)
    assert report.ok and report.files_uploaded == 0 and report.pruned == []
    assert lines == [f"DRY trades/{FEED}/2026-09-01: would upload 1 of 1 file(s)"]
    assert not (tmp_path / "r2").exists()


def test_the_runner_module_needs_neither_pandas_nor_pyarrow():
    code = ("import sys; sys.modules['pandas']=None; sys.modules['pyarrow']=None; "
            "sys.modules['pandera']=None; import cornucopia.tape.ship")
    proc = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode()


def test_ship_through_the_budgeted_r2_door(tmp_path):
    """tools/tape_ship.py's bucket is tools/r2_budget.BudgetedR2 (D-194), the only
    code allowed to talk to R2: a full ship through it, against the door's own
    in-memory fake, uploads, re-reads, is idempotent, and writes the ledger."""
    from tests.tools.test_r2_budget import Clock as R2Clock, FakeS3
    from tools.r2_budget import BudgetedR2
    from tools.tape_ship import BudgetedStore

    root = tmp_path / "droplet"
    _record(root, ("2026-09-20",), feeds=("BTC-USD",))
    fake = FakeS3()
    store = BudgetedStore(BudgetedR2(fake, "tape", now=R2Clock()))
    report, _ = _ship(root, store, at(2026, 9, 25))
    assert report.ok and report.days_verified == 1 and report.files_uploaded == 1
    again, _ = _ship(root, store, at(2026, 9, 25))
    assert again.ok and again.files_uploaded == 0
    store.close()
    assert json.loads(fake.objects["_budget/2026-09.json"])["class_a"] >= 2
    assert any(k.startswith(f"tape/v1/trades/{FEED}/2026-09-20/") for k in fake.objects)


def test_tape_ship_refuses_to_start_without_the_r2_secrets(monkeypatch):
    from tools import tape_ship

    for v in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "k-not-printed")
    with pytest.raises(SystemExit) as exc:
        tape_ship.open_r2()
    assert "R2_SECRET_ACCESS_KEY" in str(exc.value) and "k-not-printed" not in str(exc.value)
