"""Closing a day (the one rewrite) and reading the tape back (D-193)."""
from __future__ import annotations

import json

import pandas as pd
import pyarrow.parquet as pq
import pytest

from cornucopia.recorder import schemas as S
from cornucopia.tape import compact as C
from cornucopia.tape import layout as L
from cornucopia.tape import manifest as M
from cornucopia.tape.reader import TapeReader
from cornucopia.tape.writer import TapeWriter
from tests.tape.util import Clock, at, trades

FEED = "KRAKEN.BTC-USD"
DAY = "2026-09-01"


def _three_hours(root):
    """Hours 10, 11, 12 of DAY, one part each; returns the clock at 13:00."""
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(root, now_fn=clock, nonce="w")
    for h in (10, 11, 12):
        w.write("trades", trades(at(2026, 9, 1, h, 30), n=4, id_prefix=f"h{h}"))
        clock.advance(hours=1)
    w.roll()
    return clock, w


def _dir(root):
    return L.day_dir(root, "trades", FEED, DAY)


def test_a_day_is_not_closed_until_its_last_spool_hour_has_ended_and_sealed(tmp_path):
    clock = Clock(at(2026, 9, 1, 23, 59, 59))
    w = TapeWriter(tmp_path, now_fn=clock)
    w.write("trades", trades(at(2026, 9, 1, 23, 59, 59)))
    assert not C.is_closed(tmp_path, "trades", DAY, at(2026, 9, 2, 0, 30))      # hour 00 still open
    assert not C.is_closed(tmp_path, "trades", DAY, at(2026, 9, 2, 1, 5))       # spool not sealed yet
    clock.advance(hours=2)
    w.roll()
    assert C.is_closed(tmp_path, "trades", DAY, at(2026, 9, 2, 1, 5))
    assert not C.is_closed(tmp_path, "trades", "2026-09-02", at(2026, 9, 2, 1, 5))


def test_compaction_folds_the_parts_into_one_verified_file(tmp_path):
    _three_hours(tmp_path)
    before = TapeReader(tmp_path).read_window("trades", "KRAKEN", "BTC-USD",
                                              pd.Timestamp(DAY, tz="UTC"), pd.Timestamp("2026-09-02", tz="UTC"))
    assert len(M.read(_dir(tmp_path) / L.MANIFEST_NAME)["files"]) == 3

    out = C.compact_closed(tmp_path, at(2026, 9, 2, 2))
    assert len(out) == 1 and "compacted 3 part(s)" in out[0]
    man = M.read(_dir(tmp_path) / L.MANIFEST_NAME)
    [f] = man["files"]
    assert L.COMPACT_RE.match(f["name"]) and f["rows"] == 12
    assert f["sha256"].startswith(f["name"][7:19])
    assert sorted(p.name for p in _dir(tmp_path).iterdir()) == sorted([f["name"], L.MANIFEST_NAME])
    after = TapeReader(tmp_path).read_window("trades", "KRAKEN", "BTC-USD",
                                             pd.Timestamp(DAY, tz="UTC"), pd.Timestamp("2026-09-02", tz="UTC"))
    pd.testing.assert_frame_equal(before.reset_index(drop=True), after.reset_index(drop=True))
    assert after[S.KNOWN_TS].is_monotonic_increasing

    assert C.compact_closed(tmp_path, at(2026, 9, 2, 2)) == []   # a compacted day is never redone


def test_an_open_day_is_never_compacted(tmp_path):
    _three_hours(tmp_path)
    assert C.compact_closed(tmp_path, at(2026, 9, 1, 23)) == []
    assert len(M.read(_dir(tmp_path) / L.MANIFEST_NAME)["files"]) == 3


def test_a_corrupt_part_is_refused_and_nothing_is_lost(tmp_path):
    _three_hours(tmp_path)
    victim = _dir(tmp_path) / "live-20260901T11-w.parquet"
    data = bytearray(victim.read_bytes())
    data[100] ^= 0xFF
    victim.write_bytes(bytes(data))
    with pytest.raises(C.CompactionError, match="does not match"):
        C.compact_day(tmp_path, "trades", FEED, DAY)
    names = sorted(p.name for p in _dir(tmp_path).iterdir())
    assert names == sorted([L.MANIFEST_NAME, "live-20260901T10-w.parquet", "live-20260901T11-w.parquet",
                            "live-20260901T12-w.parquet"])


def test_a_crash_before_the_manifest_switch_keeps_the_parts(tmp_path):
    _three_hours(tmp_path)
    d = _dir(tmp_path)
    man_before = M.read(d / L.MANIFEST_NAME)
    (d / L.COMPACTING_MARKER).write_text(json.dumps(
        {"parts": [{"name": f["name"], "sha256": f["sha256"]} for f in man_before["files"]]}))
    (d / "live-c-000000000000.parquet").write_bytes(b"half made")
    (d / ".live-compact.tmp-1").write_bytes(b"torn")

    assert C.compact_day(tmp_path, "trades", FEED, DAY).startswith("compacted 3")
    [f] = M.read(d / L.MANIFEST_NAME)["files"]
    assert f["rows"] == 12
    assert sorted(p.name for p in d.iterdir()) == sorted([f["name"], L.MANIFEST_NAME])


def test_a_crash_after_the_manifest_switch_finishes_the_cleanup(tmp_path):
    _three_hours(tmp_path)
    d = _dir(tmp_path)
    parts = {p.name: p.read_bytes() for p in d.glob("live-*.parquet")}
    marker = {"parts": [{"name": n, "sha256": M.sha256_bytes(b)} for n, b in parts.items()]}
    C.compact_day(tmp_path, "trades", FEED, DAY)
    for name, data in parts.items():        # the unlinks never happened
        (d / name).write_bytes(data)
    (d / L.COMPACTING_MARKER).write_text(json.dumps(marker))

    assert C.compact_day(tmp_path, "trades", FEED, DAY) == "already-compacted"
    assert len(list(d.glob("live-*.parquet"))) == 1
    assert not (d / L.COMPACTING_MARKER).exists()


# -- the reader ------------------------------------------------------------------

def test_read_window_is_inclusive_on_known_ts_and_never_later(tmp_path):
    _three_hours(tmp_path)
    r = TapeReader(tmp_path)
    start = pd.Timestamp("2026-09-01 11:30:00.001", tz="UTC")
    end = pd.Timestamp("2026-09-01 12:30:00.001", tz="UTC")
    df = r.read_window("trades", "KRAKEN", "BTC-USD", start, end)
    assert df[S.KNOWN_TS].min() == start and df[S.KNOWN_TS].max() == end
    assert len(df) == 3 + 2
    assert df.index.name == S.KNOWN_TS and S.KNOWN_TS in df.columns
    S.validate("trades", df.reset_index(drop=True))


def test_absent_feed_is_none_and_empty_window_is_empty(tmp_path):
    _three_hours(tmp_path)
    r = TapeReader(tmp_path)
    assert r.read_window("trades", "KRAKEN", "DOGE-USD", pd.Timestamp(DAY, tz="UTC"),
                         pd.Timestamp("2026-09-02", tz="UTC")) is None
    empty = r.read_window("trades", "KRAKEN", "BTC-USD", pd.Timestamp("2026-08-01", tz="UTC"),
                          pd.Timestamp("2026-08-02", tz="UTC"))
    assert empty is not None and empty.empty
    assert r.read_window("book_l2", "KRAKEN", "BTC-USD", pd.Timestamp(DAY, tz="UTC"),
                         pd.Timestamp("2026-09-02", tz="UTC")) is None
    with pytest.raises(ValueError):
        r.read_window("trades", "KRAKEN", "BTC-USD", pd.Timestamp(DAY), pd.Timestamp("2026-09-02"))


def test_feeds_resolve_case_insensitively_and_edges_come_from_manifests(tmp_path):
    _three_hours(tmp_path)
    r = TapeReader(tmp_path)
    assert r.list_feeds("trades") == [("KRAKEN", "BTC-USD")]
    assert r.row_count("trades", "kraken", "btc-usd") == 12
    assert r.first_known_ts("trades", "kraken", "BTC-USD") == pd.Timestamp("2026-09-01 10:30", tz="UTC")
    assert r.last_known_ts("trades", "KRAKEN", "BTC-USD") == pd.Timestamp("2026-09-01 12:30:00.003", tz="UTC")


def test_the_instant_between_part_written_and_spool_deleted_counts_nothing_twice(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock, nonce="x")
    w.write("trades", trades(at(2026, 9, 1, 10), n=5))
    [spool] = list((tmp_path / L.SPOOL_DIR / "trades").iterdir())
    saved = spool.read_bytes()
    clock.advance(hours=1)
    w.roll()
    spool.write_bytes(saved)   # the spool, still on disk, whose part the manifest already lists
    r = TapeReader(tmp_path)
    assert r.row_count("trades", "KRAKEN", "BTC-USD") == 5
    df = r.read_window("trades", "KRAKEN", "BTC-USD", pd.Timestamp(DAY, tz="UTC"),
                       pd.Timestamp("2026-09-02", tz="UTC"))
    assert len(df) == 5


def test_unlisted_files_are_invisible(tmp_path):
    _three_hours(tmp_path)
    src = _dir(tmp_path) / "live-20260901T10-w.parquet"
    (_dir(tmp_path) / "live-20260901T13-orphan.parquet").write_bytes(src.read_bytes())
    assert TapeReader(tmp_path).row_count("trades", "KRAKEN", "BTC-USD") == 12
    assert pq.read_table(src).num_rows == 4
