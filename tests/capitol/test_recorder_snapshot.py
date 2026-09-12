"""``recorder.json`` — the store read live, honest on every machine (D-149).

Driven entirely by :class:`tests.capitol.fakes.FakeArcticReader`: the real
store is a native library that is not installed here and must never be
opened by a test, which is also the first thing these tests check — a machine
without the store gets ``unavailable`` with a note, never a fabricated
"nothing is recording".
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from capitol.export import recorder_source
from capitol.export.local_sources import SourceUnavailable
from capitol.export.snapshots import ExportContext, build_recorder
from tests.capitol import _schema
from tests.capitol.fakes import FakeArcticReader

NOW = datetime(2026, 9, 12, 12, 0, 0, tzinfo=timezone.utc)

UNIVERSE = """venues:
  kraken:
    channels: [trades]
    paused_channels: [l2_book]
    symbols:
      - BTC-USD
      - ETH-USD
      - SOL-USD
"""


def _root(tmp_path, universe=UNIVERSE):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "d1_universe.yaml").write_text(universe, encoding="utf-8")
    return tmp_path


def _ago(**kwargs):
    return NOW - timedelta(**kwargs)


def _feeds(root, feeds):
    ctx = ExportContext(
        repo_root=root,
        offline=True,
        recorder_reader_factory=lambda _r: FakeArcticReader(feeds),
        now=NOW,
    )
    return build_recorder(ctx)


def test_no_store_on_this_machine_is_unavailable_never_silent(tmp_path):
    """The home node and CI have no ``data/arctic/``. Opening one would create
    it, so the directory is checked first and the answer is 'could not look'."""
    root = _root(tmp_path)
    snapshot = build_recorder(ExportContext(repo_root=root, offline=True, now=NOW))
    assert snapshot.status == "unavailable"
    assert "data/arctic/" in snapshot.note
    assert "NOT 'nothing is recording'" in snapshot.note
    assert snapshot.data == {"feeds": []}
    assert not (root / "data" / "arctic").exists()


def test_open_reader_refuses_to_create_a_store(tmp_path):
    with pytest.raises(SourceUnavailable):
        recorder_source.open_reader(tmp_path)
    assert not (tmp_path / "data").exists()


def test_a_store_with_no_feeds_is_empty(tmp_path):
    snapshot = _feeds(_root(tmp_path, "venues: {}\n"), {})
    assert snapshot.status == "empty"
    assert "never written" in snapshot.note


def test_states_follow_the_qc_tolerances_and_the_paused_channel_reads_off(tmp_path):
    root = _root(tmp_path)
    feeds = {
        ("KRAKEN", "trades", "BTC-USD"): _ago(seconds=30),        # within 900 s
        ("KRAKEN", "trades", "ETH-USD"): _ago(minutes=40),        # 900 s < age <= 9000 s
        ("KRAKEN", "trades", "SOL-USD"): _ago(days=2),            # beyond 10× tolerance
        ("KRAKEN", "book_l2", "BTC-USD"): _ago(days=30),          # paused → off, whatever the age
        ("kalshi", "kalshi_book", "KXFED-26SEP-T4.00"): _ago(seconds=90),
    }
    snapshot = _feeds(root, feeds)
    assert snapshot.status == "live"
    # expected feeds carry the universe's spelling (kraken); observed-only
    # feeds carry the store's (D-076: venue case is not identity)
    by = {(f["venue"].lower(), f["channel"], f["symbol"]): f for f in snapshot.data["feeds"]}
    assert by[("kraken", "trades", "BTC-USD")]["state"] == "live"
    assert by[("kraken", "trades", "ETH-USD")]["state"] == "late"
    assert by[("kraken", "trades", "SOL-USD")]["state"] == "silent"
    assert by[("kraken", "book_l2", "BTC-USD")]["state"] == "off"
    assert by[("kalshi", "kalshi_book", "KXFED-26SEP-T4.00")]["state"] == "live"
    assert by[("kraken", "trades", "BTC-USD")]["tolerance_seconds"] == 900.0
    assert by[("kalshi", "kalshi_book", "KXFED-26SEP-T4.00")]["tolerance_seconds"] == 600.0
    assert by[("kraken", "trades", "BTC-USD")]["age_seconds"] == 30.0
    assert by[("kraken", "trades", "BTC-USD")]["last_known_utc"] == "2026-09-12T11:59:30Z"
    assert len(snapshot.data["feeds"]) == 5
    assert snapshot.data["as_of"] == "2026-09-12T12:00:00Z"


def test_expected_feeds_come_first_and_a_missing_one_reads_never(tmp_path):
    """The universe says three trades feeds; the store holds two. The third is
    reported — ``never`` — because a silence the operator cannot see is the
    failure mode that matters. Venue case is not identity (D-076)."""
    root = _root(tmp_path)
    feeds = {
        ("KRAKEN", "trades", "BTC-USD"): _ago(seconds=10),
        ("KRAKEN", "trades", "ETH-USD"): _ago(seconds=10),
        ("kalshi", "kalshi_book", "KXGDP-26Q3-T2.0"): _ago(seconds=10),
    }
    snapshot = _feeds(root, feeds)
    rows = snapshot.data["feeds"]
    assert [(f["venue"], f["symbol"]) for f in rows[:3]] == [
        ("kraken", "BTC-USD"), ("kraken", "ETH-USD"), ("kraken", "SOL-USD")
    ]
    assert all(f["expected"] for f in rows[:3])
    sol = rows[2]
    assert sol["state"] == "never"
    assert "last_known_utc" not in sol and "age_seconds" not in sol
    assert rows[3]["venue"] == "kalshi" and rows[3]["expected"] is False
    # the store's KRAKEN rows were matched to the universe's kraken rows, not listed twice
    assert len(rows) == 4


def test_the_snapshot_validates_against_its_schema_in_every_state(tmp_path, schemas_dir):
    root = _root(tmp_path)
    provenance = {
        "generated_at_utc": "2026-09-12T12:00:00Z",
        "git_sha": "abc",
        "git_dirty": False,
    }
    schema = _schema.load_schema(schemas_dir, "recorder")
    for feeds in ({}, {("KRAKEN", "trades", "BTC-USD"): _ago(seconds=1)}):
        snapshot = _feeds(root, feeds)
        document = json.loads(json.dumps(snapshot.to_object(provenance)))
        _schema.assert_valid(document, schema, "recorder.json")
    unavailable = build_recorder(ExportContext(repo_root=root, offline=True, now=NOW))
    _schema.assert_valid(json.loads(json.dumps(unavailable.to_object(provenance))), schema, "recorder.json")


def test_a_store_that_blows_up_mid_read_is_unavailable_not_partial(tmp_path):
    class Exploding(FakeArcticReader):
        def last_known_ts(self, channel, venue, symbol):
            raise RuntimeError("lmdb: MDB_PANIC")

    root = _root(tmp_path)
    ctx = ExportContext(
        repo_root=root,
        offline=True,
        recorder_reader_factory=lambda _r: Exploding({("KRAKEN", "trades", "BTC-USD"): NOW}),
        now=NOW,
    )
    snapshot = build_recorder(ctx)
    assert snapshot.status == "unavailable"
    assert "RuntimeError" in snapshot.note
    assert snapshot.data == {"feeds": []}


def test_a_resolved_market_reads_final_not_silent(tmp_path):
    """A Kalshi market resolves once. Ageing that row would report hundreds of
    correctly-recorded outcomes as silent feeds a week later — the same false
    alarm the paused channel used to raise (D-151)."""
    root = _root(tmp_path)
    feeds = {
        ("kalshi", "kalshi_resolutions", "KXFED-26SEP-T4.00"): _ago(days=21),
        ("kalshi", "kalshi_book", "KXFED-26SEP-T4.25"): _ago(seconds=60),
    }
    snapshot = _feeds(root, feeds)
    by = {f["symbol"]: f for f in snapshot.data["feeds"] if f["channel"] != "trades"}
    assert by["KXFED-26SEP-T4.00"]["state"] == "final"
    assert by["KXFED-26SEP-T4.00"]["age_seconds"] > 0, "the age is still reported, just not judged"
    assert by["KXFED-26SEP-T4.25"]["state"] == "live"


def test_an_event_channel_with_no_row_still_reads_never(tmp_path):
    root = _root(tmp_path)
    snapshot = _feeds(root, {("kalshi", "kalshi_book", "KXFED-A"): _ago(seconds=5)})
    # the resolutions feed does not exist at all, so it is simply absent —
    # `never` is for an EXPECTED feed, and no Kalshi market is in the D1 universe
    assert all(f["channel"] != "kalshi_resolutions" for f in snapshot.data["feeds"])
