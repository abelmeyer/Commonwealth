"""D-191 §5 guards + de-duplicated health alerts (W14, Round 20).

No network, no store: a recording alerter stands in for Slack, disk usage is
injected, and the stale-feed check's store read is stubbed.
"""
from __future__ import annotations

import json
import os
from collections import namedtuple

import pandas as pd
import pytest

from cornucopia.qc import alert_state as A
from cornucopia.qc import guards as G

T0 = pd.Timestamp("2026-09-27T12:00:00Z")
Usage = namedtuple("Usage", "total used free")


class RecordingAlerter:
    def __init__(self, delivers: bool = True):
        self.sent = []
        self.delivers = delivers

    def send(self, title, message, severity="info"):
        self.sent.append((title, message, severity))
        return self.delivers


# -- the pure transition function ---------------------------------------------

@pytest.mark.parametrize("prev, active, sig, minutes_later, expected", [
    (None, False, "", 0, None),                                           # never seen, fine
    (None, True, "a", 0, A.ALERT),                                        # new
    ({"active": False}, True, "a", 0, A.ALERT),                           # re-occurs
    ({"active": True, "signature": "a", "last_sent": T0.isoformat()}, True, "a", 15, None),
    ({"active": True, "signature": "a", "last_sent": T0.isoformat()}, True, "a", 359, None),
    ({"active": True, "signature": "a", "last_sent": T0.isoformat()}, True, "a", 360, A.REMINDER),
    ({"active": True, "signature": "a", "last_sent": T0.isoformat()}, True, "b", 15, A.ALERT),  # changed
    ({"active": True, "signature": "a", "last_sent": T0.isoformat()}, False, "", 15, A.RECOVERY),
    ({"active": False, "signature": ""}, False, "", 15, None),
])
def test_decide_known_answers(prev, active, sig, minutes_later, expected):
    assert A.decide(prev, active, sig, T0 + pd.Timedelta(minutes=minutes_later)) == expected


def test_a_day_of_15_minute_passes_posts_alert_reminders_and_one_recovery(tmp_path):
    """The old behaviour posted 96 times in 24 h; now: 1 alert + 3 reminders + 1 recovery."""
    ledger = A.AlertLedger(tmp_path / "s.json")
    alerter = RecordingAlerter()
    for k in range(96):  # 24 h of a persisting condition
        ledger.notify(alerter, "x", active=True, signature="s", title="T", message="m",
                      now=T0 + pd.Timedelta(minutes=15 * k))
    ledger.notify(alerter, "x", active=False, signature="", title="T", message="",
                  now=T0 + pd.Timedelta(hours=24), recovery_message="ok")
    titles = [t for t, _, _ in alerter.sent]
    assert titles == ["T", "STILL: T", "STILL: T", "STILL: T", "RECOVERED: T"]
    assert alerter.sent[-1][2] == "info" and alerter.sent[0][2] == "warn"
    assert "since 2026-09-27T12:00:00+00:00" in alerter.sent[-1][1]


def test_state_survives_between_processes(tmp_path):
    path = tmp_path / "health" / "s.json"
    alerter = RecordingAlerter()
    A.AlertLedger(path).notify(alerter, "x", active=True, signature="s", title="T", message="m", now=T0)
    # a new process (the systemd oneshot) 15 minutes later: no repeat
    A.AlertLedger(path).notify(alerter, "x", active=True, signature="s", title="T", message="m",
                               now=T0 + pd.Timedelta(minutes=15))
    assert len(alerter.sent) == 1
    assert json.loads(path.read_text())["x"]["active"] is True


def test_undelivered_alert_is_retried_next_pass(tmp_path):
    ledger = A.AlertLedger(tmp_path / "s.json")
    down = RecordingAlerter(delivers=False)
    ledger.notify(down, "x", active=True, signature="s", title="T", message="m", now=T0)
    up = RecordingAlerter()
    ledger.notify(up, "x", active=True, signature="s", title="T", message="m",
                  now=T0 + pd.Timedelta(minutes=15))
    assert [t for t, _, _ in up.sent] == ["T"], "an unsent alert must not be recorded as sent"


def test_corrupt_state_file_means_alert_again_not_crash(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json")
    alerter = RecordingAlerter()
    A.AlertLedger(path).notify(alerter, "x", active=True, signature="s", title="T", message="m", now=T0)
    assert len(alerter.sent) == 1


def test_unwritable_state_never_raises(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    ledger = A.AlertLedger(blocker / "s.json")  # parent is a file: every write fails
    alerter = RecordingAlerter()
    assert ledger.notify(alerter, "x", active=True, signature="s", title="T", message="m", now=T0) == A.ALERT


# -- the guards ------------------------------------------------------------------

def guard_config(tmp_path, **kw):
    return G.GuardConfig(report_dir=tmp_path / "qc", alert_state_path=tmp_path / "state.json", **kw)


def write_report(tmp_path, name, written: pd.Timestamp):
    d = tmp_path / "qc"
    d.mkdir(exist_ok=True)
    p = d / name
    p.write_text("# QC")
    os.utime(p, (written.timestamp(), written.timestamp()))
    return p


@pytest.mark.parametrize("free, active", [(19.9, True), (20.0, False), (50.0, False), (0.0, True)])
def test_disk_threshold_known_answers(tmp_path, free, active):
    cfg = guard_config(tmp_path)
    f = G.disk_finding(cfg, usage=lambda p: Usage(100 * 2**30, (100 - free) * 2**30, free * 2**30))
    assert f.active is active


def test_disk_guard_reads_the_configured_path(tmp_path):
    seen = []
    cfg = guard_config(tmp_path)
    G.disk_finding(cfg, usage=lambda p: seen.append(p) or Usage(1, 0, 1))
    assert seen == ["/"]


@pytest.mark.parametrize("hours_old, active", [(3, False), (25.9, False), (26.1, True), (240, True)])
def test_qc_report_age_known_answers(tmp_path, hours_old, active):
    write_report(tmp_path, "2026-09-16.md", T0 - pd.Timedelta(hours=hours_old))
    assert G.qc_report_finding(guard_config(tmp_path), T0).active is active


def test_newest_report_by_write_time_wins_and_json_is_ignored(tmp_path):
    write_report(tmp_path, "2026-09-16.md", T0 - pd.Timedelta(days=11))
    write_report(tmp_path, "2026-09-27.md", T0 - pd.Timedelta(hours=8))
    write_report(tmp_path, "2026-09-28.json", T0)
    f = G.qc_report_finding(guard_config(tmp_path), T0)
    assert not f.active and "2026-09-27.md" in f.recovery_message


def test_no_report_at_all_is_active(tmp_path):
    assert G.qc_report_finding(guard_config(tmp_path), T0).active


def test_the_11_day_failure_posts_twice_then_reminds(tmp_path):
    """2026-09-16..27 replayed: full disk + no QC report. Each posts once, not every pass."""
    write_report(tmp_path, "2026-09-16.md", pd.Timestamp("2026-09-16T03:35:00Z"))
    cfg = guard_config(tmp_path)
    ledger = cfg.ledger()
    alerter = RecordingAlerter()
    full = lambda p: Usage(48 * 2**30, 48 * 2**30, 50 * 2**20)
    for k in range(8):  # two hours of passes
        G.run_guards(alerter, T0 + pd.Timedelta(minutes=15 * k), cfg, ledger, usage=full)
    assert sorted(t for t, _, _ in alerter.sent) == ["Droplet disk low", "Nightly QC report missing"]
    G.run_guards(alerter, T0 + pd.Timedelta(hours=6), cfg, ledger, usage=full)
    assert [t for t, _, _ in alerter.sent[2:]] == ["STILL: Droplet disk low", "STILL: Nightly QC report missing"]


def test_a_guard_that_cannot_evaluate_alerts_instead_of_raising(tmp_path):
    def broken(p):
        raise OSError("statvfs failed")

    alerter = RecordingAlerter()
    write_report(tmp_path, "x.md", T0)
    findings = G.run_guards(alerter, T0, guard_config(tmp_path), usage=broken)
    assert findings[0].active and "statvfs" in findings[0].message
    assert alerter.sent[0][0] == "Health guard disk_free failed"


def test_guards_import_no_storage_backend():
    """Independent of ArcticDB and of the coming Parquet tape (D-191/D-193)."""
    import ast
    import inspect

    for mod in (G, A):
        tree = ast.parse(inspect.getsource(mod))
        names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                 for a in n.names}
        mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not any("arctic" in x or "parquet" in x or "pyarrow" in x or "tape" in x
                       for x in names | mods), (mod.__name__, names | mods)


# -- wired into the recorder-health pass -------------------------------------------

def test_check_health_dedupes_the_stale_feed_alert_and_runs_guards_first(tmp_path, monkeypatch):
    from cornucopia.qc import flows
    from cornucopia.qc.config import QCConfig
    from cornucopia.qc.report import StaleFeed

    order = []
    stale_now = [[StaleFeed("kraken", "trades", "BTC/USD", 1200.0, 900.0)]]
    alerter = RecordingAlerter()

    monkeypatch.setattr(flows, "SlackAlerter", lambda url: alerter)
    monkeypatch.setattr(flows, "_expected", lambda config: [("kraken", "trades", "BTC/USD")])

    def reader(uri):
        order.append("store")
        return object()

    monkeypatch.setattr(flows, "build_reader", reader)
    monkeypatch.setattr(flows, "recorder_health", lambda *a: stale_now[0])
    real_run_guards = G.run_guards
    monkeypatch.setattr(flows.G, "run_guards",
                        lambda *a, **k: order.append("guards") or real_run_guards(
                            *a, usage=lambda p: Usage(100, 50, 50), **k))
    write_report(tmp_path, "today.md", T0)
    cfg = guard_config(tmp_path)
    ledger = cfg.ledger()

    for k in range(4):  # an hour of passes, age grows each time
        stale_now[0] = [StaleFeed("kraken", "trades", "BTC/USD", 1200.0 + 900 * k, 900.0)]
        flows.check_health(QCConfig(), now=T0 + pd.Timedelta(minutes=15 * k),
                           guard_config=cfg, ledger=ledger)
    assert order[:2] == ["guards", "store"]
    assert [t for t, _, _ in alerter.sent] == ["Recorder health"], alerter.sent

    stale_now[0] = []
    flows.check_health(QCConfig(), now=T0 + pd.Timedelta(hours=1), guard_config=cfg, ledger=ledger)
    assert alerter.sent[-1][0] == "RECOVERED: Recorder health"


def test_a_broken_store_cannot_hide_a_full_disk(tmp_path, monkeypatch):
    from cornucopia.qc import flows
    from cornucopia.qc.config import QCConfig

    alerter = RecordingAlerter()
    monkeypatch.setattr(flows, "SlackAlerter", lambda url: alerter)
    monkeypatch.setattr(flows, "_expected", lambda config: [])

    def dead_store(uri):
        raise OSError("mdb_txn_commit: No space left on device")

    monkeypatch.setattr(flows, "build_reader", dead_store)
    real_run_guards = G.run_guards
    monkeypatch.setattr(flows.G, "run_guards", lambda *a, **k: real_run_guards(
        *a, usage=lambda p: Usage(100, 100, 0), **k))
    cfg = guard_config(tmp_path)
    with pytest.raises(OSError):
        flows.check_health(QCConfig(), now=T0, guard_config=cfg)
    assert "Droplet disk low" in [t for t, _, _ in alerter.sent]
