"""TapeWriter: the ArcticWriter contract, write-once, the crash window, disk use = data (D-193)."""
from __future__ import annotations

import os
import shutil

import pandas as pd
import pandera.errors
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from cornucopia.recorder import schemas as S
from cornucopia.tape import files as F
from cornucopia.tape import layout as L
from cornucopia.tape import manifest as M
from cornucopia.tape.reader import TapeReader
from cornucopia.tape.writer import TapeWriter
from tests.tape.util import Clock, at, kalshi_book, trades

FEED = "KRAKEN.BTC-USD"


def _day(root, date, channel="trades", feed=FEED):
    return L.day_dir(root, channel, feed, date)


def _parquets(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.parquet"))


def _spools(root):
    return sorted(p.name for p in (root / L.SPOOL_DIR).rglob("*.arrows"))


# -- the ArcticWriter contract ------------------------------------------------

def test_write_returns_rows_and_validates_like_arcticwriter(tmp_path):
    w = TapeWriter(tmp_path, now_fn=Clock(at(2026, 9, 1, 12)))
    assert w.write("trades", trades(at(2026, 9, 1, 12), n=4)) == 4
    assert w.write("trades", pd.DataFrame()) == 0
    assert w.write("trades", None) == 0
    with pytest.raises(KeyError):
        w.write("no_such_channel", trades(at(2026, 9, 1, 12)))
    bad = trades(at(2026, 9, 1, 12))
    bad["side"] = "sideways"
    with pytest.raises(pandera.errors.SchemaErrors):
        w.write("trades", bad)


def test_an_unsafe_symbol_is_refused_before_anything_is_written(tmp_path):
    w = TapeWriter(tmp_path, now_fn=Clock(at(2026, 9, 1, 12)))
    with pytest.raises(L.LayoutError):
        w.write("trades", trades(at(2026, 9, 1, 12), symbol="BTC/USD"))
    assert _spools(tmp_path) == []


def test_rows_are_readable_the_moment_write_returns(tmp_path):
    clock = Clock(at(2026, 9, 1, 12, 0, 5))
    w = TapeWriter(tmp_path, now_fn=clock)
    w.write("trades", trades(at(2026, 9, 1, 12, 0, 4), n=3))
    r = TapeReader(tmp_path)
    assert r.row_count("trades", "KRAKEN", "BTC-USD") == 3
    assert r.last_known_ts("trades", "kraken", "btc-usd") == pd.Timestamp("2026-09-01 12:00:04.002", tz="UTC")
    assert _parquets(tmp_path) == []  # nothing sealed yet: the hour is open


# -- sealing: hourly parts, the UTC day of known_ts ---------------------------

def test_the_hour_seals_into_one_part_per_feed_day(tmp_path):
    clock = Clock(at(2026, 9, 1, 23, 59, 50))
    w = TapeWriter(tmp_path, now_fn=clock)
    w.write("trades", trades(at(2026, 9, 1, 23, 59, 49)))
    w.write("trades", trades(at(2026, 9, 1, 23, 59, 49), symbol="ETH-USD"))
    clock.advance(seconds=15)  # now 00:00:05 — a batch known at 23:59:58 lands after midnight
    w.write("trades", trades(at(2026, 9, 1, 23, 59, 58), id_prefix="late"))
    w.write("trades", trades(at(2026, 9, 2, 0, 0, 4)))
    clock.advance(hours=1)
    assert w.roll() == 1

    day1 = M.read(_day(tmp_path, "2026-09-01") / L.MANIFEST_NAME)
    names = [f["name"] for f in day1["files"]]
    assert len(names) == 2 and all(L.PART_RE.match(n) for n in names)   # hours 23 and 00
    assert sum(f["rows"] for f in day1["files"]) == 6                     # the late batch included
    day2 = M.read(_day(tmp_path, "2026-09-02") / L.MANIFEST_NAME)
    assert sum(f["rows"] for f in day2["files"]) == 3
    for f in day1["files"] + day2["files"]:
        path = _day(tmp_path, "2026-09-01" if f in day1["files"] else "2026-09-02") / f["name"]
        assert M.sha256_file(path) == f["sha256"] and path.stat().st_size == f["bytes"]
    # every row of a day file has that UTC day's known_ts, and nothing else
    t = pq.read_table(_day(tmp_path, "2026-09-01") / names[1]).to_pandas()
    assert (t[S.KNOWN_TS].dt.strftime("%Y-%m-%d") == "2026-09-01").all()
    assert _spools(tmp_path) == []


def test_part_files_are_the_channel_columns_zstd_and_utc_ns(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock)
    w.write("kalshi_book", kalshi_book(at(2026, 9, 1, 10)))
    w.close()
    [path] = list(tmp_path.rglob("*.parquet"))
    meta = pq.ParquetFile(path)
    assert meta.schema_arrow.names == list(S.SCHEMAS["kalshi_book"].columns)
    assert meta.schema_arrow.field("known_ts").type == pa.timestamp("ns", tz="UTC")
    assert meta.metadata.row_group(0).column(0).compression == "ZSTD"
    back = S.validate("kalshi_book", pq.read_table(path).to_pandas())
    assert len(back) == 2


def test_disk_use_follows_the_data_not_the_number_of_writes(tmp_path):
    """The D-094 disease: 720 five-second writes in an hour must seal to ONE file."""
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock)
    for i in range(720):
        w.write("trades", trades(at(2026, 9, 1, 10) + pd.Timedelta(seconds=5 * i), n=2, id_prefix=f"b{i}"))
        clock.advance(seconds=5)
    clock.advance(hours=1)
    w.roll()
    assert _parquets(tmp_path) == [f"tape/v1/trades/{FEED}/2026-09-01/" +
                                   M.read(_day(tmp_path, "2026-09-01") / L.MANIFEST_NAME)["files"][0]["name"]]
    total = sum(p.stat().st_size for p in tmp_path.rglob("*") if p.is_file())
    assert total < 1440 * 40, total  # well under 40 B/row all-in, however many writes made it


# -- write-once ----------------------------------------------------------------

def test_a_closed_file_can_never_be_replaced(tmp_path):
    table = pa.Table.from_pandas(S.validate("trades", trades(at(2026, 9, 1))), schema=L.arrow_schema("trades"),
                                 preserve_index=False)
    final = tmp_path / "live-20260901T00-a.parquet"
    F.publish_parquet(table, final)
    before = M.sha256_file(final)
    F.publish_parquet(table, final)  # identical bytes: adopted, not rewritten
    other = pa.Table.from_pandas(S.validate("trades", trades(at(2026, 9, 1), n=5)),
                                 schema=L.arrow_schema("trades"), preserve_index=False)
    with pytest.raises(F.WriteOnceError):
        F.publish_parquet(other, final)
    assert M.sha256_file(final) == before
    assert [p.name for p in tmp_path.iterdir()] == [final.name]  # no temp left behind


# -- the crash window ------------------------------------------------------------

def test_a_crash_loses_at_most_the_torn_final_batch(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock, nonce="dead")
    for i in range(10):
        w.write("trades", trades(at(2026, 9, 1, 10, 0, i), n=2, id_prefix=f"b{i}"))
    [spool] = list((tmp_path / L.SPOOL_DIR / "trades").iterdir())
    for s in list(w._open.values()):   # the process dies: its fd closes, flock released
        s.fh.close()
    w._open.clear()
    with open(spool, "r+b") as fh:     # and the last batch was torn mid-write
        fh.truncate(spool.stat().st_size - 7)

    TapeWriter(tmp_path, now_fn=clock)  # the next writer on this root recovers it
    man = M.read(_day(tmp_path, "2026-09-01") / L.MANIFEST_NAME)
    assert [f["rows"] for f in man["files"]] == [18]    # 9 of 10 batches: only the torn one lost
    assert man["files"][0]["name"] == "live-20260901T10-dead.parquet"
    assert _spools(tmp_path) == []


def test_resealing_after_a_crash_mid_seal_neither_loses_nor_duplicates(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock, nonce="n1")
    w.write("trades", trades(at(2026, 9, 1, 10)))
    w.write("trades", trades(at(2026, 9, 1, 10), symbol="ETH-USD"))
    [spool] = list((tmp_path / L.SPOOL_DIR / "trades").iterdir())
    saved = spool.read_bytes()
    clock.advance(hours=1)
    w.roll()
    # Simulate the crash: the spool survived, and one feed's manifest never recorded its part.
    spool.write_bytes(saved)
    eth = _day(tmp_path, "2026-09-01", feed="KRAKEN.ETH-USD") / L.MANIFEST_NAME
    eth.unlink()

    TapeWriter(tmp_path, now_fn=clock)
    for feed in (FEED, "KRAKEN.ETH-USD"):
        man = M.read(_day(tmp_path, "2026-09-01", feed=feed) / L.MANIFEST_NAME)
        assert [(f["name"], f["rows"]) for f in man["files"]] == [("live-20260901T10-n1.parquet", 3)]
    assert len(_parquets(tmp_path)) == 2 and _spools(tmp_path) == []


def test_a_live_writers_spool_is_never_sealed_out_from_under_it(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    poller = TapeWriter(tmp_path, now_fn=clock, nonce="poller")
    poller.write("kalshi_book", kalshi_book(at(2026, 9, 1, 10)))
    recorder = TapeWriter(tmp_path, now_fn=clock, nonce="recorder")   # starts, runs recovery
    assert recorder.recover() == 0
    assert _spools(tmp_path) == ["20260901T10-poller.arrows"]
    poller.write("kalshi_book", kalshi_book(at(2026, 9, 1, 10, 1)))
    poller.close()
    man = M.read(_day(tmp_path, "2026-09-01", "kalshi_book", "KALSHI.KXTEST-26AUG-T3.0") / L.MANIFEST_NAME)
    assert sum(f["rows"] for f in man["files"]) == 4


def test_an_idle_channel_rolls_without_a_new_write(tmp_path):
    clock = Clock(at(2026, 9, 1, 10, 30))
    w = TapeWriter(tmp_path, now_fn=clock)
    w.write("kalshi_resolutions", pd.DataFrame({
        "venue": ["KALSHI"], "symbol": ["KXTEST-26AUG-T3.0"],
        "event_ts": [pd.Timestamp("2026-09-01 10:00", tz="UTC")],
        "known_ts": [pd.Timestamp("2026-09-01 10:30", tz="UTC")],
        "event_ts_imputed": [False], "result": ["yes"], "settlement_price": [100.0],
    }))
    assert w.roll() == 0
    clock.advance(hours=1)
    assert w.roll() == 1   # what the runtime ticker calls every minute
    assert _spools(tmp_path) == []


def test_close_seals_and_refuses_further_writes(tmp_path):
    w = TapeWriter(tmp_path, now_fn=Clock(at(2026, 9, 1, 10)))
    w.write("trades", trades(at(2026, 9, 1, 10)))
    w.close()
    w.close()
    assert len(_parquets(tmp_path)) == 1 and _spools(tmp_path) == []
    with pytest.raises(RuntimeError):
        w.write("trades", trades(at(2026, 9, 1, 10)))


def test_the_runtime_ticker_starts_and_stops(tmp_path):
    w = TapeWriter(tmp_path, autoroll_seconds=3600)
    assert w._ticker is not None and w._ticker.daemon
    w.close()
    w._ticker.join(timeout=5)
    assert not w._ticker.is_alive()


def test_spool_bytes_on_disk_survive_a_copy_of_the_root(tmp_path):
    """Durable on return: a byte-copy of the root taken right after write() holds the rows."""
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path / "a", now_fn=clock)
    w.write("trades", trades(at(2026, 9, 1, 10), n=5))
    shutil.copytree(tmp_path / "a", tmp_path / "b")
    assert TapeReader(tmp_path / "b").row_count("trades", "KRAKEN", "BTC-USD") == 5
    assert os.path.exists(tmp_path / "a" / L.SPOOL_DIR)


def test_many_interleaved_feeds_each_get_exactly_their_rows_in_order(tmp_path):
    clock = Clock(at(2026, 9, 1, 10))
    w = TapeWriter(tmp_path, now_fn=clock)
    tickers = [f"KXT-{i:02d}" for i in range(20)]
    for cycle in range(5):
        batch = pd.concat([kalshi_book(at(2026, 9, 1, 10, cycle), ticker=t) for t in reversed(tickers)])
        w.write("kalshi_book", batch)
    clock.advance(hours=1)
    w.roll()
    r = TapeReader(tmp_path)
    assert len(r.list_feeds("kalshi_book")) == 20
    for t in tickers:
        [f] = M.read(_day(tmp_path, "2026-09-01", "kalshi_book", f"KALSHI.{t}") / L.MANIFEST_NAME)["files"]
        df = pq.read_table(_day(tmp_path, "2026-09-01", "kalshi_book", f"KALSHI.{t}") / f["name"]).to_pandas()
        assert f["rows"] == 10 and set(df["symbol"]) == {t}
        assert df["known_ts"].is_monotonic_increasing
        assert list(df["side"]) == ["yes", "no"] * 5   # ties on known_ts keep their written order
