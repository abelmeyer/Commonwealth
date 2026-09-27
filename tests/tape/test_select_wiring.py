"""One switch selects the store for every writer and reader on a node (D-193)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from cornucopia.tape import select
from cornucopia.tape.reader import TapeReader
from cornucopia.tape.writer import TapeWriter
from tests.tape.util import Clock, at, trades

REPO = Path(__file__).resolve().parents[2]


def test_the_default_backend_is_the_tape_under_data(monkeypatch, tmp_path):
    monkeypatch.delenv("RECORDER_STORE_BACKEND", raising=False)
    monkeypatch.delenv("RECORDER_TAPE_ROOT", raising=False)
    from cornucopia.recorder.config import RecorderConfig

    cfg = RecorderConfig(_env_file=None)
    assert cfg.store_backend == "tape"
    assert cfg.tape_root == REPO / "data" / "tape"


def test_build_writer_and_reader_follow_the_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("RECORDER_STORE_BACKEND", "tape")
    monkeypatch.setenv("RECORDER_TAPE_ROOT", str(tmp_path))
    w = select.build_writer("lmdb:///unused")
    assert isinstance(w, TapeWriter) and w.root == tmp_path and w._ticker is None
    w.close()
    assert isinstance(select.build_reader("lmdb:///unused"), TapeReader)
    assert select.describe("lmdb:///unused") == f"tape {tmp_path}"

    monkeypatch.setenv("RECORDER_STORE_BACKEND", "arctic")
    import cornucopia.recorder.storage as storage

    made = []
    monkeypatch.setattr(storage, "ArcticWriter", lambda uri, schemas=None: made.append(uri) or "arctic")
    assert select.build_writer("lmdb:///old") == "arctic" and made == ["lmdb:///old"]


def test_an_unknown_backend_is_a_config_error(monkeypatch):
    monkeypatch.setenv("RECORDER_STORE_BACKEND", "sqlite")
    with pytest.raises(Exception):
        select.backend()


def test_the_poller_constructs_its_writer_through_the_selector():
    """cornucopia/kalshi/poller.py: the writer construction is the only line W13 changes."""
    src = (REPO / "cornucopia" / "kalshi" / "poller.py").read_text()
    assert "build_writer(self.config.arctic_uri, runtime=True)" in src
    assert "ArcticWriter(" not in src
    backfill = (REPO / "cornucopia" / "kalshi" / "backfill.py").read_text()
    assert "ArcticWriter(args.arctic_uri, schemas=BACKFILL_SCHEMAS)" in backfill  # stays on ArcticDB


def test_the_recorder_writes_through_the_selector_and_seals_on_shutdown():
    src = (REPO / "cornucopia" / "recorder" / "feed.py").read_text()
    assert "build_writer(self.config.arctic_uri, runtime=True)" in src
    assert "close()" in src


def test_qc_reads_the_tape(monkeypatch, tmp_path):
    """QC's nightly audit and recorder health over a real tape root."""
    monkeypatch.setenv("RECORDER_STORE_BACKEND", "tape")
    monkeypatch.setenv("RECORDER_TAPE_ROOT", str(tmp_path / "tape"))
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path / "tape", now_fn=clock)
    for i in range(60):
        w.write("trades", trades(at(2026, 9, 1, 10) + pd.Timedelta(minutes=i), n=2, id_prefix=f"m{i}"))
        clock.advance(minutes=1)
    universe = tmp_path / "d1.yaml"
    universe.write_text("venues:\n  kraken:\n    channels: [trades]\n    symbols: [BTC-USD]\n")

    from cornucopia.qc import flows
    from cornucopia.qc.config import QCConfig

    monkeypatch.setattr(flows.SlackAlerter, "send", lambda self, *a, **kw: True)
    # W14's guards (D-187) keep alert state on disk: keep it inside tmp_path.
    monkeypatch.setenv("QC_ALERT_STATE_PATH", str(tmp_path / "health" / "alert_state.json"))
    monkeypatch.setenv("QC_REPORT_DIR", str(tmp_path / "qc"))
    cfg = QCConfig(_env_file=None, d1_universe_path=universe, report_dir=tmp_path / "qc", window_hours=1)
    now = pd.Timestamp("2026-09-01 11:00", tz="UTC")
    report = flows.run_once(cfg, now=now)
    [feed] = [f for f in report.feeds if f.channel == "trades"]
    assert feed.rows == 120 and feed.schema_ok and not report.missing
    assert flows.check_health(cfg, now=now) == []
    assert flows.check_health(cfg, now=now + pd.Timedelta(hours=2))   # silent two hours: stale


def test_the_capitol_recorder_snapshot_reads_the_tape(monkeypatch, tmp_path):
    monkeypatch.setenv("RECORDER_STORE_BACKEND", "tape")
    from capitol.export import recorder_source

    root = tmp_path / "repo"
    w = TapeWriter(root / "data" / "tape", now_fn=Clock(at(2026, 9, 1, 10)))
    w.write("trades", trades(at(2026, 9, 1, 10)))
    reader = recorder_source.open_reader(root)
    assert isinstance(reader, TapeReader)
    assert reader.last_known_ts("trades", "kraken", "BTC-USD") is not None
    assert not (tmp_path / "elsewhere" / "data").exists()
    with pytest.raises(recorder_source.SourceUnavailable, match="data/tape/"):
        recorder_source.open_reader(tmp_path / "elsewhere")
    assert not (tmp_path / "elsewhere").exists()


def test_the_funnel_store_defaults_to_the_tape_and_opens_nothing_early(monkeypatch, tmp_path):
    monkeypatch.setenv("RECORDER_STORE_BACKEND", "tape")
    monkeypatch.setenv("RECORDER_TAPE_ROOT", str(tmp_path / "tape"))
    from funnel.assembly import build_store
    from funnel.data import DataUnavailable

    store = build_store()
    assert store.uri == f"tape://{tmp_path / 'tape'}"
    with pytest.raises(DataUnavailable, match="no recorded tape"):
        store.list_feeds("trades")
    assert not (tmp_path / "tape").exists()
    TapeWriter(tmp_path / "tape", now_fn=Clock(at(2026, 9, 1))).write("trades", trades(at(2026, 9, 1)))
    assert build_store().list_feeds("trades") == [("KRAKEN", "BTC-USD")]
    assert build_store("lmdb:///x").uri == "lmdb:///x"   # --arctic-uri still selects ArcticDB
