"""tape/v1 layout grammar and the manifest (D-191 §2, D-193)."""
from __future__ import annotations

import json

import pyarrow as pa
import pytest

from cornucopia.recorder import schemas as S
from cornucopia.tape import layout as L
from cornucopia.tape import manifest as M


@pytest.mark.parametrize("channel", sorted(S.SCHEMAS))
def test_arrow_schema_is_exactly_the_pandera_columns(channel):
    schema = L.arrow_schema(channel)
    assert schema.names == list(S.SCHEMAS[channel].columns)
    for col in (S.EVENT_TS, S.KNOWN_TS):
        assert schema.field(col).type == pa.timestamp("ns", tz="UTC")


@pytest.mark.parametrize("feed", ["KRAKEN.BTC-USD", "KALSHI.KXTEST-26AUG-T3.0", "kraken_futures.PI_XBTUSD"])
def test_good_feed_names(feed):
    assert L.check_feed(feed) == feed


@pytest.mark.parametrize("feed", ["../etc", "KRAKEN.BTC/USD", "KRAKEN", ".hidden", "KRAKEN.a..b",
                                  "KRAKEN.BTC USD", "KRA.KEN/x", "KRAKEN.BTC;rm"])
def test_unsafe_feed_names_are_refused(feed):
    with pytest.raises(L.LayoutError):
        L.check_feed(feed)


@pytest.mark.parametrize("date", ["2026-02-30", "2026-9-01", "20260901", "2026-09-01/.."])
def test_bad_dates_are_refused(date):
    with pytest.raises(L.LayoutError):
        L.check_date(date)


def test_part_names_are_distinct_from_the_historical_export():
    name = L.spool_part_name("20260901T23-abc123.arrows")
    assert name == "live-20260901T23-abc123.parquet"
    assert L.PART_RE.match(name) and L.LIVE_FILE_RE.match(name)
    assert not L.LIVE_FILE_RE.match("hist-0001.parquet")
    assert L.COMPACT_RE.match("live-c-0123456789ab.parquet")


def test_the_last_spool_hour_of_a_day_is_the_next_days_hour_zero():
    assert L.latest_hour_holding("2026-12-31") == "20270101T00"
    assert not L.day_is_past_all_spools("2026-09-01", L.hour_start("20260902T00"))
    assert L.day_is_past_all_spools("2026-09-01", L.hour_start("20260902T01"))


def test_ts_ns_reads_integers_and_iso_strings_to_the_nanosecond():
    assert M.ts_ns(1788307195002000123) == 1788307195002000123
    assert M.ts_ns("1970-01-01T00:00:01.000000007Z") == 1_000_000_007
    assert M.ts_ns("1970-01-01T01:00:00+01:00") == 0
    with pytest.raises(M.ManifestError):
        M.ts_ns("1970-01-01T00:00:00")


def _entry(name, sha="a" * 64, rows=3):
    return M.file_entry(name, rows, 1, 2, sha, 100)


def test_merge_is_a_union_and_never_replaces_a_file():
    remote = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-01", [_entry("hist-0001.parquet")])
    local = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-01", [_entry("live-c-0123456789ab.parquet", "b" * 64)])
    merged = M.merge(remote, local)
    assert [f["name"] for f in merged["files"]] == ["hist-0001.parquet", "live-c-0123456789ab.parquet"]
    assert M.merge(merged, local) == merged  # idempotent

    clash = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-01", [_entry("hist-0001.parquet", "c" * 64)])
    with pytest.raises(M.ManifestError, match="refusing to replace"):
        M.merge(remote, clash)


def test_merge_refuses_a_different_day():
    a = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-01", [])
    b = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-02", [])
    with pytest.raises(M.ManifestError):
        M.merge(a, b)


def test_manifest_shape_is_the_shared_contract(tmp_path):
    man = M.new_manifest("trades", "KRAKEN.BTC-USD", "2026-09-01", [_entry("live-c-0123456789ab.parquet")])
    M.write(tmp_path / "_manifest.json", man)
    raw = json.loads((tmp_path / "_manifest.json").read_text())
    assert set(raw) == {"schema", "channel", "feed", "date", "files"}
    assert raw["schema"] == "tape/v1"
    assert set(raw["files"][0]) == set(M.FILE_KEYS)
    assert M.read(tmp_path / "_manifest.json") == M.validate(man)


def test_day_digest_ignores_order_and_sees_every_hash():
    a, b = _entry("x.parquet", "1" * 64), _entry("y.parquet", "2" * 64)
    assert M.day_digest([a, b]) == M.day_digest([b, a])
    assert M.day_digest([a, b]) != M.day_digest([a, dict(b, sha256="3" * 64)])
    assert M.day_digest([a]) != M.day_digest([a, b])
