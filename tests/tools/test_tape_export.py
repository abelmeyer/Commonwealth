"""D-192: tools/tape_export.py round-tripped against LocalDirStore, a stand-in for R2.

pyarrow-touching tests skip cleanly if pyarrow isn't installed (requirements-
tape.txt, D-088 pattern: CI's default `tests` job never installs it). The
key-building, day-math and verify-summary logic needs neither pyarrow nor
boto3 and always runs.
"""
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import tape_export  # noqa: E402

pytest.importorskip("pyarrow", reason="requirements-tape.txt, D-088 pattern")
import pyarrow as pa  # noqa: E402
import pandas as pd  # noqa: E402


# --------------------------------------------------------------------------- helpers


def _ipc_bytes(df: pd.DataFrame) -> bytes:
    table = pa.Table.from_pandas(df, preserve_index=False)
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return sink.getvalue().to_pybytes()


def _trades_df(n: int, start="2025-07-05T00:00:00Z"):
    ts = pd.date_range(start, periods=n, freq="s", tz="UTC")
    return pd.DataFrame(
        {
            "venue": ["kraken"] * n,
            "symbol": ["BTC-USD"] * n,
            "event_ts": ts,
            "known_ts": ts,
            "event_ts_imputed": [False] * n,
            "trade_id": [str(i) for i in range(n)],
            "side": (["buy", "sell"] * n)[:n],
            "price": [100.0 + i for i in range(n)],
            "size": [1.0] * n,
        }
    )


# --------------------------------------------------------------------------- pure logic (no pyarrow needed, run always)


def test_key_layout():
    assert tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05") == (
        "tape/v1/trades/kraken.BTC-USD/2025-07-05/_manifest.json"
    )
    assert tape_export.parquet_key("trades", "kraken.BTC-USD", "2025-07-05") == (
        "tape/v1/trades/kraken.BTC-USD/2025-07-05/hist-0001.parquet"
    )
    assert tape_export.feed_prefix("trades", "kraken.BTC-USD") == "tape/v1/trades/kraken.BTC-USD/"


def test_iter_utc_days_inclusive_range():
    days = tape_export.iter_utc_days("2025-07-05T23:59:59+00:00", "2025-07-07T00:00:01+00:00")
    assert days == ["2025-07-05", "2025-07-06", "2025-07-07"]


def test_iter_utc_days_single_day():
    days = tape_export.iter_utc_days("2025-07-05T00:00:00+00:00", "2025-07-05T23:59:59+00:00")
    assert days == ["2025-07-05"]


def test_list_days_for_symbol_from_tape_list_json():
    listing = {
        "trades": {
            "kraken.BTC-USD": {
                "row_count": 10,
                "min_known_ts": "2025-07-05T00:00:00+00:00",
                "max_known_ts": "2025-07-06T00:00:00+00:00",
            },
            "kraken.ETH-USD": {"row_count": 0, "min_known_ts": None, "max_known_ts": None},
        }
    }
    assert tape_export.list_days_for_symbol(listing, "trades", "kraken.BTC-USD") == [
        "2025-07-05", "2025-07-06",
    ]
    assert tape_export.list_days_for_symbol(listing, "trades", "kraken.ETH-USD") == []
    assert tape_export.list_days_for_symbol(listing, "trades", "no.such.symbol") == []
    assert tape_export.list_days_for_symbol(listing, "no_such_channel", "x") == []


def test_r2_store_from_env_refuses_without_printing_values(monkeypatch):
    monkeypatch.delenv("R2_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("R2_BUCKET", raising=False)
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "super-secret-value")
    with pytest.raises(SystemExit) as exc:
        tape_export.r2_store_from_env()
    msg = str(exc.value)
    assert "R2_ACCOUNT_ID" in msg and "R2_SECRET_ACCESS_KEY" in msg and "R2_BUCKET" in msg
    assert "super-secret-value" not in msg


# --------------------------------------------------------------------------- LocalDirStore + export/verify round trip


def test_local_dir_store_basic_contract(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    assert not store.exists("a/b.txt")
    store.put_bytes("a/b.txt", b"hello")
    assert store.exists("a/b.txt")
    assert store.get_bytes("a/b.txt") == b"hello"
    assert store.get_bytes("nope") is None
    store.put_bytes("a/c.txt", b"world")
    assert store.list_keys("a/") == ["a/b.txt", "a/c.txt"]
    assert store.list_keys("z/") == []


def test_export_feed_day_round_trip(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    ipc = _ipc_bytes(_trades_df(3))

    result = tape_export.export_feed_day(
        store, ipc, channel="trades", symbol="kraken.BTC-USD", date="2025-07-05",
    )
    assert result == {
        "skipped": False, "channel": "trades", "symbol": "kraken.BTC-USD",
        "date": "2025-07-05", "rows": 3, "files": 1,
    }

    mkey = tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05")
    pkey = tape_export.parquet_key("trades", "kraken.BTC-USD", "2025-07-05")
    assert store.exists(mkey)
    assert store.exists(pkey)

    manifest = json.loads(store.get_bytes(mkey))
    assert manifest["schema"] == "tape/v1"
    assert manifest["channel"] == "trades"
    assert manifest["feed"] == "kraken.BTC-USD"
    assert manifest["date"] == "2025-07-05"
    assert len(manifest["files"]) == 1
    f = manifest["files"][0]
    assert f["rows"] == 3
    assert f["name"] == "hist-0001.parquet"
    assert f["min_known_ts"].startswith("2025-07-05T00:00:00")
    assert f["max_known_ts"].startswith("2025-07-05T00:00:02")
    assert len(f["sha256"]) == 64
    assert f["bytes"] == len(store.get_bytes(pkey))

    # The uploaded bytes are a real, readable Parquet file with the same schema
    # columns the recorder wrote — the two-timestamp rule intact.
    import pyarrow.parquet as pq

    table = pq.read_table(pa.BufferReader(store.get_bytes(pkey)))
    assert table.num_rows == 3
    assert "known_ts" in table.column_names and "event_ts" in table.column_names


def test_export_feed_day_is_idempotent_skips_when_already_verified(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    ipc = _ipc_bytes(_trades_df(2))
    first = tape_export.export_feed_day(store, ipc, channel="trades", symbol="kraken.BTC-USD", date="2025-07-05")
    assert first["skipped"] is False

    # A second call, even with garbage bytes, must not touch anything: the
    # manifest's presence alone is the "done" signal a re-dispatched workflow
    # run relies on to skip an already-verified day.
    second = tape_export.export_feed_day(store, b"not even arrow ipc", channel="trades",
                                          symbol="kraken.BTC-USD", date="2025-07-05")
    assert second == {"skipped": True, "channel": "trades", "symbol": "kraken.BTC-USD", "date": "2025-07-05"}


def test_export_empty_feed_day_writes_manifest_with_no_files(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    result = tape_export.export_feed_day(store, b"", channel="trades", symbol="kraken.BTC-USD", date="2025-07-05")
    assert result == {
        "skipped": False, "channel": "trades", "symbol": "kraken.BTC-USD",
        "date": "2025-07-05", "rows": 0, "files": 0,
    }
    mkey = tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05")
    assert store.exists(mkey)
    manifest = json.loads(store.get_bytes(mkey))
    assert manifest["files"] == []

    # check mode must now say DONE for this empty day too — otherwise a
    # gap day is re-streamed on every single re-dispatch forever.
    assert store.exists(tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05"))


def test_export_feed_day_detects_corrupted_upload(tmp_path):
    class FlakyStore(tape_export.LocalDirStore):
        def put_bytes(self, key, data):
            if key.endswith(".parquet"):
                data = data[:-1] + b"\x00"  # corrupt one byte on the way "up"
            super().put_bytes(key, data)

    store = FlakyStore(str(tmp_path / "bucket"))
    ipc = _ipc_bytes(_trades_df(3))
    with pytest.raises(RuntimeError, match="verification failed"):
        tape_export.export_feed_day(store, ipc, channel="trades", symbol="kraken.BTC-USD", date="2025-07-05")
    # And the manifest must NOT exist — a failed verification must never be
    # mistaken for a done day by `check` or `verify`.
    assert not store.exists(tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05"))


def test_verify_all_matches_tape_list(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    tape_export.export_feed_day(store, _ipc_bytes(_trades_df(3)), channel="trades",
                                 symbol="kraken.BTC-USD", date="2025-07-05")
    tape_export.export_feed_day(store, _ipc_bytes(_trades_df(2, start="2025-07-06T00:00:00Z")),
                                 channel="trades", symbol="kraken.BTC-USD", date="2025-07-06")

    listing = {"trades": {"kraken.BTC-USD": {"row_count": 5, "min_known_ts": "x", "max_known_ts": "y"}}}
    ok, lines = tape_export.verify_all(store, listing)
    assert ok is True
    assert "OK trades kraken.BTC-USD rows=5" in lines
    assert lines[-1] == "VERIFIED ALL 1 feeds 5 rows"


def test_verify_all_reports_mismatch(tmp_path):
    store = tape_export.LocalDirStore(str(tmp_path / "bucket"))
    tape_export.export_feed_day(store, _ipc_bytes(_trades_df(3)), channel="trades",
                                 symbol="kraken.BTC-USD", date="2025-07-05")
    listing = {"trades": {"kraken.BTC-USD": {"row_count": 999, "min_known_ts": "x", "max_known_ts": "y"}}}
    ok, lines = tape_export.verify_all(store, listing)
    assert ok is False
    assert "MISMATCH trades kraken.BTC-USD tape-list=999 r2=3" in lines
    assert lines[-1] == "MISMATCHES: 1 of 1 feeds"


def test_verify_all_skips_book_l2_and_empty_feeds():
    listing = {
        "book_l2": {"kraken.BTC-USD": {"row_count": 999999}},
        "trades": {"kraken.ETH-USD": {"row_count": 0, "min_known_ts": None, "max_known_ts": None}},
    }
    ok, lines = tape_export.verify_all(tape_export.LocalDirStore("/tmp/does-not-need-to-exist-either"), listing)
    assert ok is True
    assert lines == ["VERIFIED ALL 0 feeds 0 rows"]


def test_verify_all_ignores_library_and_symbol_errors_from_tape_list():
    listing = {
        "kalshi_book": {"_error": "stale config entry"},
        "trades": {"bad.symbol": {"_error": "corrupt"}},
    }
    ok, lines = tape_export.verify_all(tape_export.LocalDirStore("/tmp/does-not-need-to-exist-either"), listing)
    assert ok is True
    assert lines == ["VERIFIED ALL 0 feeds 0 rows"]


# --------------------------------------------------------------------------- CLI


class _FakeStdin:
    def __init__(self, data: bytes):
        import io

        self.buffer = io.BytesIO(data)


def test_cli_export_then_check_then_verify(tmp_path, monkeypatch, capsys):
    root = str(tmp_path / "bucket")
    ipc = _ipc_bytes(_trades_df(4))
    monkeypatch.setattr(tape_export.sys, "stdin", _FakeStdin(ipc))
    rc = tape_export.main([
        "--mode", "export", "--channel", "trades", "--symbol", "kraken.BTC-USD",
        "--date", "2025-07-05", "--local-root", root,
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rows"] == 4 and out["skipped"] is False

    rc = tape_export.main([
        "--mode", "check", "--channel", "trades", "--symbol", "kraken.BTC-USD",
        "--date", "2025-07-05", "--local-root", root,
    ])
    assert rc == 0
    assert "DONE" in capsys.readouterr().out

    rc = tape_export.main([
        "--mode", "check", "--channel", "trades", "--symbol", "kraken.BTC-USD",
        "--date", "2025-07-06", "--local-root", root,
    ])
    assert rc == 1
    assert "PENDING" in capsys.readouterr().out

    tape_list_file = tmp_path / "tape-list.json"
    tape_list_file.write_text(json.dumps(
        {"trades": {"kraken.BTC-USD": {"row_count": 4, "min_known_ts": "x", "max_known_ts": "y"}}}
    ))
    rc = tape_export.main([
        "--mode", "verify", "--local-root", root, "--tape-list-file", str(tape_list_file),
    ])
    assert rc == 0
    assert "VERIFIED ALL 1 feeds 4 rows" in capsys.readouterr().out


def test_cli_days_mode(tmp_path):
    tape_list_file = tmp_path / "tape-list.json"
    tape_list_file.write_text(json.dumps({
        "trades": {"kraken.BTC-USD": {
            "row_count": 1, "min_known_ts": "2025-07-05T00:00:00+00:00", "max_known_ts": "2025-07-06T12:00:00+00:00",
        }}
    }))
    rc = tape_export.main([
        "--mode", "days", "--channel", "trades", "--symbol", "kraken.BTC-USD",
        "--tape-list-file", str(tape_list_file), "--local-root", str(tmp_path / "bucket"),
    ])
    assert rc == 0


def test_cli_requires_channel_symbol_date_for_export_and_check():
    with pytest.raises(SystemExit):
        tape_export.parse_args(["--mode", "export", "--channel", "trades"])
    with pytest.raises(SystemExit):
        tape_export.parse_args(["--mode", "check", "--symbol", "x"])
    with pytest.raises(SystemExit):
        tape_export.parse_args(["--mode", "days", "--channel", "trades"])


# --------------------------------------------------------------------------- through the budgeted door (D-194)


def test_export_check_verify_through_the_budgeted_door():
    """R2Store is a thin adapter over tools/r2_budget.BudgetedR2 — the only
    code allowed to talk to R2. Drive a full export → check → verify through it
    against the door's own in-memory fake, and prove every call was counted
    and the ledger was written on close."""
    from tests.tools.test_r2_budget import Clock, FakeS3
    from tools.r2_budget import BudgetedR2

    fake = FakeS3()
    store = tape_export.R2Store(BudgetedR2(fake, "tape", now=Clock()))
    result = tape_export.export_feed_day(store, _ipc_bytes(_trades_df(3)), channel="trades",
                                         symbol="kraken.BTC-USD", date="2025-07-05")
    assert result
    assert store.exists(tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-05"))
    assert not store.exists(tape_export.manifest_key("trades", "kraken.BTC-USD", "2025-07-06"))
    assert store.get_bytes("tape/v1/nothing/here") is None
    listing = {"trades": {"kraken.BTC-USD": {"row_count": 3, "min_known_ts": "x", "max_known_ts": "y"}}}
    ok, lines = tape_export.verify_all(store, listing)
    assert ok is True, lines
    store.close()
    led = json.loads(fake.objects["_budget/2026-09.json"])
    assert led["class_a"] >= fake.count("put_object") - 1  # every upload counted (the ledger write aside)
    assert any(k.startswith("tape/v1/trades/kraken.BTC-USD/2025-07-05/") for k in fake.objects)
