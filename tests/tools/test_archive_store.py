"""Tests for tools/archive_store.py (SPEC §5 rolling-window archival).

Exercises a REAL ArcticDB (LMDB) store under ``tmp_path`` — never a real
recorded store — because the whole point of this tool is what happens to
actual ArcticDB library/symbol/version-store mechanics (date_range reads,
delete_data_in_range, get_description), which a hand-rolled in-memory fake
cannot faithfully stand in for. ``arcticdb``/``pyarrow`` are not part of
requirements-dev.txt (D-031: CI installs only the pure-Python core), so this
whole module skips cleanly wherever they are absent and runs for real on any
node that has them installed (e.g. a recording node, or a dev machine that
opted in).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
pytest.importorskip("arcticdb")

import arcticdb  # noqa: E402

from cornucopia.recorder import schemas as S  # noqa: E402
from cornucopia.recorder.storage import ArcticWriter  # noqa: E402
from tools import archive_store as A  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

VENUE = "SYNTH"
SYMBOL = "BTC-USDT-PERP"
ARCTIC_SYMBOL = f"{VENUE}.{SYMBOL}"


def _arctic_uri(tmp_path: Path) -> str:
    return f"lmdb://{tmp_path / 'arctic'}"


def _seed_trades(arctic_uri: str, *, periods: int, start: str, freq: str = "1min", seed: int = 1) -> pd.DataFrame:
    """Write synthetic trades (one row per known_ts — no boundary sharing) and
    return the exact frame written, indexed on known_ts, for comparison."""
    df = M.generate_trades(periods=periods, start=start, freq=freq, venue=VENUE, symbol=SYMBOL, seed=seed)
    writer = ArcticWriter(arctic_uri)
    writer.write(S.CHANNEL_TRADES, df)
    return df.set_index(S.KNOWN_TS, drop=False).sort_index()


def _read_live(arctic_uri: str, channel: str = S.CHANNEL_TRADES) -> pd.DataFrame:
    live = A.LiveStore(arctic_uri)
    desc = live.description(channel, ARCTIC_SYMBOL)
    if desc is None:
        return pd.DataFrame()
    lo, hi, _ = desc
    return live.read_range(channel, ARCTIC_SYMBOL, lo, hi)


def _manifest_path(archive_dir: Path, channel: str = S.CHANNEL_TRADES) -> Path:
    return A._feed_dir(archive_dir, channel, VENUE, SYMBOL) / A.MANIFEST_FILENAME


def _run(argv: list[str]) -> int:
    return A.main(argv)


# --- dry run -------------------------------------------------------------


def test_dry_run_writes_nothing_and_leaves_live_store_untouched(tmp_path, capsys):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=100, start="2026-01-01T00:00:00Z")

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)])

    assert rc == 0
    assert not archive_dir.exists() or not any(archive_dir.rglob("*.parquet"))
    out = capsys.readouterr().out
    assert "would archive" in out
    assert str(len(indexed)) in out
    # live store unchanged
    live_after = _read_live(arctic_uri)
    assert len(live_after) == len(indexed)


def test_dry_run_reports_nothing_when_all_data_is_after_cutoff(tmp_path, capsys):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=10, start="2026-06-01T00:00:00Z")

    rc = _run(["--cutoff", "2026-01-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)])

    assert rc == 0
    assert "Nothing to archive" in capsys.readouterr().out


# --- archiving -------------------------------------------------------------


def test_archive_writes_shards_and_manifest_without_touching_live_store(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=200, start="2026-01-01T00:00:00Z")

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])
    assert rc == 0

    manifest = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    assert manifest is not None
    assert sum(s.row_count for s in manifest.shards) == len(indexed)
    for shard in manifest.shards:
        path = _manifest_path(archive_dir).parent / shard.file
        assert path.is_file()
        assert A._sha256_file(path) == shard.sha256

    # nothing pruned yet: live store must still have every row
    live_after = _read_live(arctic_uri)
    assert len(live_after) == len(indexed)


def test_archive_only_covers_rows_at_or_before_cutoff(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=50, start="2026-01-01T00:00:00Z", freq="1D")
    cutoff = pd.Timestamp("2026-01-20", tz="UTC")

    _run(["--cutoff", "2026-01-20", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    manifest = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    for shard in manifest.shards:
        assert pd.Timestamp(shard.end_ts) <= cutoff
    live_after = _read_live(arctic_uri)
    assert (live_after.index > cutoff).any()  # future rows never removed (no --prune)


def test_archive_is_idempotent_when_rerun_with_same_cutoff(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=100, start="2026-01-01T00:00:00Z")

    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])
    manifest1 = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    shards1 = [s.file for s in manifest1.shards]

    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])
    manifest2 = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    shards2 = [s.file for s in manifest2.shards]

    assert shards1 == shards2  # no duplicate shards from re-running


def test_archive_resumes_incrementally_as_cutoff_advances(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=60, start="2026-01-01T00:00:00Z", freq="1D")

    _run(["--cutoff", "2026-01-20", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive", "--chunk-days", "5"])
    manifest_mid = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    rows_mid = sum(s.row_count for s in manifest_mid.shards)
    expected_mid = int((indexed.index <= pd.Timestamp("2026-01-20", tz="UTC")).sum())
    assert rows_mid == expected_mid

    # advancing the cutoff must only archive the newly-eligible rows, not
    # rewrite what is already there.
    old_shard_files = {s.file: s.sha256 for s in manifest_mid.shards}
    _run(["--cutoff", "2026-02-15", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive", "--chunk-days", "5"])
    manifest_final = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    for fname, checksum in old_shard_files.items():
        matching = [s for s in manifest_final.shards if s.file == fname]
        assert len(matching) == 1
        assert matching[0].sha256 == checksum  # untouched

    rows_final = sum(s.row_count for s in manifest_final.shards)
    expected_final = int((indexed.index <= pd.Timestamp("2026-02-15", tz="UTC")).sum())
    assert rows_final == expected_final
    assert rows_final > rows_mid


def test_archive_survives_a_leftover_tmp_file_from_an_interrupted_run(tmp_path):
    """A crash mid-shard-write leaves only a *.tmp file (atomic rename never
    happened); the next run must ignore it and proceed cleanly."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=50, start="2026-01-01T00:00:00Z")

    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    feed_dir.mkdir(parents=True)
    stray = feed_dir / "20260101T000000.000000000Z_20260101T000000.000000000Z.parquet.tmp"
    stray.write_bytes(b"not a real parquet file, simulates a crash mid-write")

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    assert rc == 0
    manifest = A._load_manifest(feed_dir)
    assert manifest is not None
    assert len(manifest.shards) >= 1
    assert stray.exists()  # left alone; never referenced by the manifest
    assert all(s.file != stray.name for s in manifest.shards)


def test_archive_preserves_rows_that_share_an_identical_known_ts_across_shard_boundaries(tmp_path):
    """Book snapshots put many rows at the exact same known_ts. Chunking must
    never drop or duplicate rows at a shard boundary that falls mid-snapshot."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    book_df = M.generate_book(periods=40, start="2026-01-01T00:00:00Z", freq="1h", venue=VENUE, symbol=SYMBOL, depth_levels=3, seed=3)
    ArcticWriter(arctic_uri).write(S.CHANNEL_BOOK, book_df)
    indexed = book_df.set_index(S.KNOWN_TS, drop=False).sort_index()

    # small chunk size forces multiple shard boundaries to fall inside the
    # timeline, including possibly mid-snapshot (many rows share known_ts).
    rc = _run(
        [
            "--cutoff", "2026-06-01",
            "--arctic-uri", arctic_uri,
            "--archive-dir", str(archive_dir),
            "--channel", S.CHANNEL_BOOK,
            "--archive",
            "--chunk-days", "0.2",
        ]
    )
    assert rc == 0

    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_BOOK, VENUE, SYMBOL)
    manifest = A._load_manifest(feed_dir)
    assert len(manifest.shards) > 1  # actually exercised multiple chunks

    total_rows = sum(s.row_count for s in manifest.shards)
    assert total_rows == len(indexed)

    frames = [pd.read_parquet(feed_dir / s.file) for s in manifest.shards]
    combined = pd.concat(frames, ignore_index=True).sort_values([S.KNOWN_TS, S.SIDE, S.PRICE]).reset_index(drop=True)
    expected = indexed.reset_index(drop=True).sort_values([S.KNOWN_TS, S.SIDE, S.PRICE]).reset_index(drop=True)
    pd.testing.assert_frame_equal(combined, expected, check_like=True)


def test_channel_filter_restricts_which_libraries_are_touched(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=20, start="2026-01-01T00:00:00Z")
    funding_df = M.generate_funding(periods=20, start="2026-01-01T00:00:00Z", venue=VENUE, symbol=SYMBOL, seed=2)
    ArcticWriter(arctic_uri).write(S.CHANNEL_FUNDING, funding_df)

    _run(
        [
            "--cutoff", "2026-06-01",
            "--arctic-uri", arctic_uri,
            "--archive-dir", str(archive_dir),
            "--channel", S.CHANNEL_TRADES,
            "--archive",
        ]
    )

    assert (archive_dir / S.CHANNEL_TRADES).exists()
    assert not (archive_dir / S.CHANNEL_FUNDING).exists()


# --- verify ----------------------------------------------------------------


def test_verify_passes_on_a_freshly_written_archive(tmp_path, capsys):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=50, start="2026-01-01T00:00:00Z")
    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--verify"])

    assert rc == 0
    assert "FAIL" not in capsys.readouterr().out


def test_verify_detects_checksum_corruption(tmp_path, capsys):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=50, start="2026-01-01T00:00:00Z")
    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    manifest = A._load_manifest(feed_dir)
    corrupted_path = feed_dir / manifest.shards[0].file
    original = corrupted_path.read_bytes()
    corrupted_path.write_bytes(original[:-20] + b"\x00" * 20)

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--verify"])

    assert rc == 1
    assert "FAIL" in capsys.readouterr().out


def test_verify_detects_missing_shard_file(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=50, start="2026-01-01T00:00:00Z")
    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    manifest = A._load_manifest(feed_dir)
    (feed_dir / manifest.shards[0].file).unlink()

    results = A.verify_feed_shards(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    shard, ok, reason = results[0]
    assert ok is False
    assert "missing" in reason


# --- prune: the safety-critical half ---------------------------------------


def test_prune_refuses_when_nothing_is_archived_yet(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=30, start="2026-01-01T00:00:00Z")

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--prune"])

    assert rc == 1  # refused, surfaced as a failure exit code
    live_after = _read_live(arctic_uri)
    assert len(live_after) == len(indexed)


def test_prune_deletes_exactly_the_verified_archived_prefix(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=60, start="2026-01-01T00:00:00Z", freq="1D")
    cutoff = pd.Timestamp("2026-01-30", tz="UTC")

    rc = _run(
        ["--cutoff", "2026-01-30", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive", "--prune"]
    )
    assert rc == 0

    manifest = A._load_manifest(A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL))
    assert all(s.pruned for s in manifest.shards)
    assert all(s.pruned_at for s in manifest.shards)

    live_after = _read_live(arctic_uri)
    expected_remaining = indexed[indexed.index > cutoff]
    assert len(live_after) == len(expected_remaining)
    assert (live_after.index > cutoff).all()


def test_prune_cannot_remove_anything_when_the_only_shard_is_corrupted(tmp_path):
    """The load-bearing guarantee: a corrupted archive must leave the live
    store byte-for-byte untouched, even though --prune was requested."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=40, start="2026-01-01T00:00:00Z")

    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])
    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    manifest = A._load_manifest(feed_dir)
    assert len(manifest.shards) == 1  # single shard: the whole archive is "the only shard"

    corrupted_path = feed_dir / manifest.shards[0].file
    original = corrupted_path.read_bytes()
    corrupted_path.write_bytes(original[:-8] + b"\xff" * 8)

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--prune"])

    assert rc == 1
    live_after = _read_live(arctic_uri)
    assert len(live_after) == len(indexed)
    pd.testing.assert_index_equal(live_after.index.sort_values(), indexed.index.sort_values())

    manifest_after = A._load_manifest(feed_dir)
    assert manifest_after.shards[0].pruned is False
    assert manifest_after.shards[0].pruned_at is None


def test_prune_stops_at_the_first_corrupted_shard_and_keeps_the_rest_live(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=100, start="2026-01-01T00:00:00Z", freq="1h")

    # force (at least) two shards.
    _run(
        [
            "--cutoff", "2026-06-01",
            "--arctic-uri", arctic_uri,
            "--archive-dir", str(archive_dir),
            "--archive",
            "--chunk-days", "1",
        ]
    )
    feed_dir = A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, SYMBOL)
    manifest = A._load_manifest(feed_dir)
    assert len(manifest.shards) >= 2

    second_shard = sorted(manifest.shards, key=lambda s: s.start_ts)[1]
    corrupted_path = feed_dir / second_shard.file
    original = corrupted_path.read_bytes()
    corrupted_path.write_bytes(original[:-8] + b"\xff" * 8)

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--prune"])
    assert rc == 1

    manifest_after = A._load_manifest(feed_dir)
    ordered = sorted(manifest_after.shards, key=lambda s: s.start_ts)
    assert ordered[0].pruned is True  # first shard: verified clean, safe to prune
    assert ordered[1].pruned is False  # corrupted: refused
    for later in ordered[2:]:
        assert later.pruned is False  # never even attempted past the failure

    # every row belonging to the corrupted shard (and anything after it) must
    # still be live — the live store's remaining data starts no later than
    # the corrupted shard's own start.
    live_after = _read_live(arctic_uri)
    assert live_after.index.min() <= pd.Timestamp(second_shard.start_ts)


def test_prune_never_deletes_data_at_or_after_cutoff(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    indexed = _seed_trades(arctic_uri, periods=60, start="2026-01-01T00:00:00Z", freq="1D")
    cutoff = pd.Timestamp("2026-01-15", tz="UTC")

    _run(
        ["--cutoff", "2026-01-15", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive", "--prune"]
    )

    live_after = _read_live(arctic_uri)
    expected_remaining = indexed[indexed.index > cutoff]
    assert len(live_after) == len(expected_remaining)


def test_prune_is_idempotent_on_a_second_run(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=40, start="2026-01-01T00:00:00Z")

    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive", "--prune"])
    live_once = _read_live(arctic_uri)

    rc = _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--prune"])

    assert rc == 1  # "all shards already pruned" refusal, not an error, but surfaced
    live_twice = _read_live(arctic_uri)
    assert len(live_twice) == len(live_once)


# --- manifest integrity ------------------------------------------------


def test_manifest_json_round_trips_and_records_columns(tmp_path):
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=20, start="2026-01-01T00:00:00Z")
    _run(["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir), "--archive"])

    path = _manifest_path(archive_dir)
    raw = json.loads(path.read_text())
    assert raw["channel"] == S.CHANNEL_TRADES
    assert raw["venue"] == VENUE
    assert raw["symbol"] == SYMBOL
    assert set(raw["columns"]) >= {S.VENUE, S.SYMBOL, S.EVENT_TS, S.KNOWN_TS, S.EVENT_TS_IMPUTED}
    assert len(raw["shards"]) >= 1
    assert all("sha256" in s and len(s["sha256"]) == 64 for s in raw["shards"])


# --- coverage: the archive must describe the store, not merely be intact ----
#
# Added during integrator review of this PR. Every test above establishes that
# a *damaged* archive stops the prune. None establishes what happens when the
# archive is undamaged but incomplete — which is the case that silently
# destroys data, because delete_through() deletes from the beginning of time
# rather than from the first shard's start.


def test_prune_refuses_when_the_archive_does_not_cover_the_oldest_live_rows(tmp_path):
    """An archive whose earliest record is gone still verifies perfectly. It
    must not authorise deleting the rows it no longer describes.

    Reachable in ordinary operation: shipping shards to object storage and
    dropping their local records is exactly the housekeeping this tool's own
    rolling-window purpose invites."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=60 * 24 * 21, start="2026-01-01T00:00:00Z")

    argv = ["--cutoff", "2026-01-22", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)]
    _run(argv + ["--archive"])

    path = _manifest_path(archive_dir)
    manifest = json.loads(path.read_text())
    assert len(manifest["shards"]) >= 3, "need multiple shards to drop the earliest one"
    dropped = manifest["shards"].pop(0)
    (path.parent / dropped["file"]).unlink()
    path.write_text(json.dumps(manifest, indent=2))
    still_archived = sum(s["row_count"] for s in manifest["shards"])

    before = len(_read_live(arctic_uri))
    rc = _run(argv + ["--prune"])
    after = len(_read_live(arctic_uri))

    assert rc == 1, "an uncoverable prune must surface as a failure, not a silent no-op"
    assert after == before, (
        f"prune deleted {before - after} rows; the archive holds only {still_archived} "
        f"and describes none of the earliest ones"
    )


def test_prune_refuses_when_a_manifest_gap_still_holds_live_rows(tmp_path):
    """A gap between shards is normal — the archiver leaves one wherever a
    window had no data. A gap that still contains live rows is not: it means
    the manifest is not describing this store."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=60 * 24 * 21, start="2026-01-01T00:00:00Z")

    argv = ["--cutoff", "2026-01-22", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)]
    _run(argv + ["--archive"])

    path = _manifest_path(archive_dir)
    manifest = json.loads(path.read_text())
    assert len(manifest["shards"]) >= 3
    dropped = manifest["shards"].pop(1)  # a MIDDLE shard, so the prefix still starts correctly
    (path.parent / dropped["file"]).unlink()
    path.write_text(json.dumps(manifest, indent=2))

    before = len(_read_live(arctic_uri))
    rc = _run(argv + ["--prune"])
    after = len(_read_live(arctic_uri))

    assert rc == 1
    assert after == before, f"prune deleted {before - after} rows across an uncovered gap"


def test_coverage_check_does_not_block_an_honest_multi_run_prune(tmp_path):
    """The guard must refuse only the uncovered case. A feed archived and
    pruned across several runs — where each run's prefix legitimately starts
    after the previously deleted region — must still prune."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"
    _seed_trades(arctic_uri, periods=60 * 24 * 21, start="2026-01-01T00:00:00Z")

    base = ["--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)]
    _run(["--cutoff", "2026-01-08"] + base + ["--archive", "--prune"])
    after_first = len(_read_live(arctic_uri))

    _run(["--cutoff", "2026-01-15"] + base + ["--archive", "--prune"])
    after_second = len(_read_live(arctic_uri))

    assert after_first > 0, "first prune should leave the post-cutoff data live"
    assert after_second < after_first, (
        "second prune deleted nothing — the coverage guard is refusing an honest "
        "incremental prune, not just an uncovered one"
    )


def test_prune_refuses_to_use_another_feeds_manifest(tmp_path):
    """Two feeds whose names differ only by a character `_feed_dir` sanitises
    share one manifest directory, and their time ranges coincide, so neither
    verification nor coverage separates them. Identity has to."""
    arctic_uri = _arctic_uri(tmp_path)
    archive_dir = tmp_path / "archive"

    for sym, seed in (("BTC/USD", 1), ("BTC_USD", 2)):
        df = M.generate_trades(periods=200, start="2026-01-01T00:00:00Z", freq="1min",
                               venue=VENUE, symbol=sym, seed=seed)
        ArcticWriter(arctic_uri).write(S.CHANNEL_TRADES, df)

    assert (A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, "BTC/USD")
            == A._feed_dir(archive_dir, S.CHANNEL_TRADES, VENUE, "BTC_USD")), \
        "feed directories no longer collide — this test's premise is stale"

    argv = ["--cutoff", "2026-06-01", "--arctic-uri", arctic_uri, "--archive-dir", str(archive_dir)]
    _run(argv + ["--archive"])

    live = A.LiveStore(arctic_uri)
    victim = f"{VENUE}.BTC_USD"
    report = A.prune_feed(live, archive_dir, S.CHANNEL_TRADES, VENUE, "BTC_USD", victim,
                          A._parse_cutoff("2026-06-01"))

    assert report["pruned_through"] is None, "pruned a feed against another feed's archive"
    assert report["rows_deleted"] == 0
    assert "belongs to" in (report["refused_reason"] or "")
