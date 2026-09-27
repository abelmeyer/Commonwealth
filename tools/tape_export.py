"""Ship one recorded feed-day to R2 as verified Parquet, or verify the whole tape (D-192).

The layout (D-191 §2, binding on every track in Round 20):

    tape/v1/<channel>/<symbol>/<YYYY-MM-DD>/hist-NNNN.parquet   (zstd, row groups <= 250k)
    tape/v1/<channel>/<symbol>/<YYYY-MM-DD>/_manifest.json

``<symbol>`` is already ``<venue>.<symbol>`` (the ArcticDB symbol,
``cornucopia/recorder/storage.py``). The manifest is
``{"schema": "tape/v1", "channel", "feed", "date", "files": [{"name", "rows",
"min_known_ts", "max_known_ts", "sha256", "bytes"}]}``.

This module never touches ArcticDB and never opens an SSH connection: the
``.github/workflows/tape-export.yml`` workflow gets bytes onto the runner by
piping the droplet gate's ``tape-stream <channel> <symbol> <date>`` (D-180/
D-192, ``ops/actions-gate.sh``) through ``ssh``, and this script reads that
Arrow IPC stream from stdin. Nothing here requires ``arcticdb``, so this
module — unlike the droplet-side tools — never needs the heavy native
dependency, and its own dependencies (``pyarrow``, ``boto3``) are imported
lazily so the module is importable, and its non-R2, non-Parquet logic
testable, without either installed (mirrors D-088: ``arch`` in
``gamemaker/family_wise.py``).

Four CLI modes:

* ``check``   — does a verified manifest already exist for this feed-day?
  Exit 0/print DONE if so, exit 1/print PENDING if not. The workflow calls
  this BEFORE paying for an ssh + tape-stream round trip, which is what
  makes a re-dispatch after a timeout resume rather than restart.
* ``export``  — read one feed-day's Arrow IPC from stdin, write it to local
  Parquet, upload, RE-DOWNLOAD AND VERIFY hash + row count, then write the
  manifest last (so the manifest's mere existence is the "verified" fact
  ``check`` and ``verify`` both trust). A day with zero rows still gets a
  manifest (``files: []``) so it is not re-streamed on every re-dispatch.
* ``days``    — given the ``tape-list`` JSON (stdin or ``--tape-list-file``)
  and a ``--channel``/``--symbol``, print one UTC calendar day per line
  spanning that feed's recorded range — what the workflow loops over.
* ``verify``  — given the same JSON, sum every feed's manifests already in
  R2 and compare the total to ``tape-list``'s row count. Prints one line per
  feed, then ``VERIFIED ALL <n> feeds <rows> rows`` if everything matches —
  the line the operator's store-delete block is issued against — or the
  list of mismatches.

The object store is an ``ObjectStore`` (get/put/exists/list by key) so the
export/verify logic is exercised in tests against ``LocalDirStore``, a
plain-directory stand-in, with no R2 credentials and no network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

ROW_GROUP_SIZE = 250_000
SCHEMA_VERSION = "tape/v1"
DEFAULT_PART = "hist-0001"


# --------------------------------------------------------------------------- keys


def feed_prefix(channel: str, symbol: str) -> str:
    return f"{SCHEMA_VERSION}/{channel}/{symbol}/"


def day_prefix(channel: str, symbol: str, date: str) -> str:
    return f"{feed_prefix(channel, symbol)}{date}/"


def manifest_key(channel: str, symbol: str, date: str) -> str:
    return f"{day_prefix(channel, symbol, date)}_manifest.json"


def parquet_key(channel: str, symbol: str, date: str, part: str = DEFAULT_PART) -> str:
    return f"{day_prefix(channel, symbol, date)}{part}.parquet"


# --------------------------------------------------------------------------- object store


class ObjectStore(Protocol):
    def exists(self, key: str) -> bool: ...
    def put_bytes(self, key: str, data: bytes) -> None: ...
    def get_bytes(self, key: str) -> Optional[bytes]: ...
    def list_keys(self, prefix: str) -> List[str]: ...


class LocalDirStore:
    """A plain directory standing in for R2 — used by tests and ``--local-root``.

    Every key is a relative path under ``root``; this is the whole contract
    an ``ObjectStore`` needs, so tests exercise the real export/verify logic
    with no network and no credentials.
    """

    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / key

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def put_bytes(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get_bytes(self, key: str) -> Optional[bytes]:
        p = self._path(key)
        return p.read_bytes() if p.is_file() else None

    def list_keys(self, prefix: str) -> List[str]:
        out = []
        for p in self.root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(self.root).as_posix()
            if rel.startswith(prefix):
                out.append(rel)
        return sorted(out)


class R2Store:
    """Cloudflare R2 via its S3-compatible API (D-191 §1). ``boto3`` is lazy."""

    def __init__(self, *, account_id: str, access_key: str, secret_key: str, bucket: str) -> None:
        import boto3  # lazy: only needed to actually reach R2

        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
        )

    def _is_missing(self, exc) -> bool:
        code = exc.response.get("Error", {}).get("Code", "")
        return code in ("404", "NoSuchKey", "NotFound")

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as exc:
            if self._is_missing(exc):
                return False
            raise

    def put_bytes(self, key: str, data: bytes) -> None:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data)

    def get_bytes(self, key: str) -> Optional[bytes]:
        from botocore.exceptions import ClientError

        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            return resp["Body"].read()
        except ClientError as exc:
            if self._is_missing(exc):
                return None
            raise

    def list_keys(self, prefix: str) -> List[str]:
        keys: List[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            for obj in page.get("Contents", None) or []:
                keys.append(obj["Key"])
        return keys


def r2_store_from_env() -> "R2Store":
    """Build the R2 client from the four repo secrets. Never logs a value, only names."""
    import os

    values = {
        "R2_ACCOUNT_ID": os.environ.get("R2_ACCOUNT_ID", ""),
        "R2_ACCESS_KEY_ID": os.environ.get("R2_ACCESS_KEY_ID", ""),
        "R2_SECRET_ACCESS_KEY": os.environ.get("R2_SECRET_ACCESS_KEY", ""),
        "R2_BUCKET": os.environ.get("R2_BUCKET", ""),
    }
    missing = [name for name, v in values.items() if not v]
    if missing:
        raise SystemExit(f"missing R2 secret(s): {', '.join(missing)} — set them as repository secrets")
    return R2Store(
        account_id=values["R2_ACCOUNT_ID"],
        access_key=values["R2_ACCESS_KEY_ID"],
        secret_key=values["R2_SECRET_ACCESS_KEY"],
        bucket=values["R2_BUCKET"],
    )


# --------------------------------------------------------------------------- day math (pure stdlib)


def _date_only(ts_iso: str):
    return datetime.fromisoformat(ts_iso).date()


def iter_utc_days(min_known_ts_iso: str, max_known_ts_iso: str) -> List[str]:
    """Every UTC calendar day from ``min`` to ``max`` inclusive, as ``YYYY-MM-DD``."""
    d0 = _date_only(min_known_ts_iso)
    d1 = _date_only(max_known_ts_iso)
    days = []
    d = d0
    while d <= d1:
        days.append(d.isoformat())
        d += timedelta(days=1)
    return days


def list_days_for_symbol(tape_listing: Dict[str, Any], channel: str, symbol: str) -> List[str]:
    """The calendar days a symbol needs exported, read straight from ``tape-list``'s JSON."""
    feeds = tape_listing.get(channel)
    if not isinstance(feeds, dict):
        return []
    info = feeds.get(symbol)
    if not isinstance(info, dict) or "_error" in info:
        return []
    if not info.get("row_count"):
        return []
    min_iso, max_iso = info.get("min_known_ts"), info.get("max_known_ts")
    if not min_iso or not max_iso:
        return []
    return iter_utc_days(min_iso, max_iso)


# --------------------------------------------------------------------------- parquet (lazy pyarrow)


def _sha256_and_size(path: Path) -> Tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def _parquet_row_count(data: bytes) -> int:
    import pyarrow as pa
    import pyarrow.parquet as pq

    return pq.ParquetFile(pa.BufferReader(data)).metadata.num_rows


def _write_local_parquet(ipc_bytes: bytes, out_path: Path) -> Dict[str, Any]:
    """Arrow IPC bytes -> a local zstd Parquet file, row groups <= ROW_GROUP_SIZE.

    Returns ``{"rows", "min_known_ts", "max_known_ts"}``. An empty
    ``ipc_bytes`` (the day genuinely has no rows for this symbol — a gap, not
    an error: ``tools/stream_window.py`` writes nothing to stdout when no
    chunk matches) is a valid zero-row result and writes no file.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    if not ipc_bytes:
        return {"rows": 0, "min_known_ts": None, "max_known_ts": None}

    reader = pa.ipc.open_stream(pa.BufferReader(ipc_bytes))
    writer = None
    rows = 0
    min_ts = None
    max_ts = None
    try:
        for batch in reader:
            if batch.num_rows == 0:
                continue
            if writer is None:
                writer = pq.ParquetWriter(str(out_path), batch.schema, compression="zstd")
            writer.write_table(pa.Table.from_batches([batch]), row_group_size=ROW_GROUP_SIZE)
            rows += batch.num_rows
            col = batch.column(batch.schema.get_field_index("known_ts"))
            b_min, b_max = col[0].as_py(), col[len(col) - 1].as_py()
            if min_ts is None or b_min < min_ts:
                min_ts = b_min
            if max_ts is None or b_max > max_ts:
                max_ts = b_max
    finally:
        if writer is not None:
            writer.close()

    if rows == 0:
        return {"rows": 0, "min_known_ts": None, "max_known_ts": None}
    return {"rows": rows, "min_known_ts": min_ts.isoformat(), "max_known_ts": max_ts.isoformat()}


# --------------------------------------------------------------------------- export / verify


def export_feed_day(
    store: ObjectStore,
    ipc_bytes: bytes,
    *,
    channel: str,
    symbol: str,
    date: str,
    part: str = DEFAULT_PART,
    tmp_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Write, upload, re-download-and-verify, then mark one feed-day done.

    Idempotent: a feed-day whose manifest already exists is untouched and
    reported ``{"skipped": True}`` — the resumability a re-dispatched
    workflow run after a timeout depends on.

    The manifest is written LAST, only after the re-download confirms the R2
    copy's hash and row count match what was written locally. Its mere
    existence is therefore trustworthy evidence of a verified day, which is
    exactly what ``check`` and ``verify`` (and, transitively, the operator's
    delete block) rely on.
    """
    mkey = manifest_key(channel, symbol, date)
    if store.exists(mkey):
        return {"skipped": True, "channel": channel, "symbol": symbol, "date": date}

    with tempfile.TemporaryDirectory(dir=tmp_dir) as td:
        local_path = Path(td) / f"{part}.parquet"
        stats = _write_local_parquet(ipc_bytes, local_path)

        files: List[Dict[str, Any]] = []
        if stats["rows"] > 0:
            sha, size = _sha256_and_size(local_path)
            pkey = parquet_key(channel, symbol, date, part)
            store.put_bytes(pkey, local_path.read_bytes())

            roundtrip = store.get_bytes(pkey)
            if roundtrip is None:
                raise RuntimeError(f"verification failed: {pkey} missing immediately after upload")
            rt_sha = hashlib.sha256(roundtrip).hexdigest()
            if rt_sha != sha or len(roundtrip) != size:
                raise RuntimeError(
                    f"verification failed for {pkey}: wrote sha256={sha} bytes={size}, "
                    f"read back sha256={rt_sha} bytes={len(roundtrip)}"
                )
            rt_rows = _parquet_row_count(roundtrip)
            if rt_rows != stats["rows"]:
                raise RuntimeError(
                    f"verification failed for {pkey}: wrote {stats['rows']} rows, "
                    f"read back {rt_rows}"
                )
            files.append(
                {
                    "name": f"{part}.parquet",
                    "rows": stats["rows"],
                    "min_known_ts": stats["min_known_ts"],
                    "max_known_ts": stats["max_known_ts"],
                    "sha256": sha,
                    "bytes": size,
                }
            )

        manifest = {"schema": SCHEMA_VERSION, "channel": channel, "feed": symbol, "date": date, "files": files}
        store.put_bytes(mkey, json.dumps(manifest, sort_keys=True).encode("utf-8"))
        return {
            "skipped": False,
            "channel": channel,
            "symbol": symbol,
            "date": date,
            "rows": stats["rows"],
            "files": len(files),
        }


def _sum_manifest_rows(store: ObjectStore, channel: str, symbol: str) -> int:
    total = 0
    for key in store.list_keys(feed_prefix(channel, symbol)):
        if not key.endswith("_manifest.json"):
            continue
        raw = store.get_bytes(key)
        if not raw:
            continue
        manifest = json.loads(raw)
        for f in manifest.get("files", []):
            total += int(f.get("rows", 0))
    return total


def verify_all(store: ObjectStore, tape_listing: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Compare every feed's R2 row total to ``tape-list``. See module docstring."""
    lines: List[str] = []
    all_ok = True
    total_rows = 0
    n_feeds = 0
    for channel in sorted(tape_listing):
        if channel == "book_l2":  # never exported, never expected in R2 (D-191)
            continue
        feeds = tape_listing[channel]
        if not isinstance(feeds, dict) or "_error" in feeds:
            continue
        for symbol in sorted(feeds):
            info = feeds[symbol]
            if not isinstance(info, dict) or "_error" in info:
                continue
            expected = int(info.get("row_count") or 0)
            if expected == 0:
                continue  # nothing was ever going to be exported for an empty feed
            n_feeds += 1
            r2_rows = _sum_manifest_rows(store, channel, symbol)
            total_rows += r2_rows
            if r2_rows == expected:
                lines.append(f"OK {channel} {symbol} rows={r2_rows}")
            else:
                all_ok = False
                lines.append(f"MISMATCH {channel} {symbol} tape-list={expected} r2={r2_rows}")
    if all_ok:
        lines.append(f"VERIFIED ALL {n_feeds} feeds {total_rows} rows")
    else:
        n_bad = sum(1 for l in lines if l.startswith("MISMATCH"))
        lines.append(f"MISMATCHES: {n_bad} of {n_feeds} feeds")
    return all_ok, lines


# --------------------------------------------------------------------------- CLI


def _load_listing(tape_list_file: Optional[str]) -> Dict[str, Any]:
    if tape_list_file:
        return json.loads(Path(tape_list_file).read_text())
    return json.loads(sys.stdin.buffer.read().decode("utf-8"))


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", required=True, choices=["check", "export", "days", "verify"])
    p.add_argument("--channel")
    p.add_argument("--symbol")
    p.add_argument("--date")
    p.add_argument("--part", default=DEFAULT_PART)
    p.add_argument("--tape-list-file", help="verify/days: read tape-list JSON from a file, not stdin")
    p.add_argument("--local-root", help="use a local directory in place of R2 (tests / dry runs only)")
    args = p.parse_args(argv)
    if args.mode in ("check", "export") and not (args.channel and args.symbol and args.date):
        p.error(f"--mode {args.mode} needs --channel --symbol --date")
    if args.mode == "days" and not (args.channel and args.symbol):
        p.error("--mode days needs --channel --symbol")
    return args


def _make_store(args) -> ObjectStore:
    return LocalDirStore(args.local_root) if args.local_root else r2_store_from_env()


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.mode == "days":
        # Pure date-range arithmetic over the tape-list JSON — needs no
        # object store at all, so it must not require R2 credentials.
        listing = _load_listing(args.tape_list_file)
        for day in list_days_for_symbol(listing, args.channel, args.symbol):
            print(day)
        return 0

    if args.mode == "check":
        store = _make_store(args)
        done = store.exists(manifest_key(args.channel, args.symbol, args.date))
        print("DONE" if done else "PENDING")
        return 0 if done else 1

    if args.mode == "export":
        store = _make_store(args)
        ipc_bytes = sys.stdin.buffer.read()
        result = export_feed_day(store, ipc_bytes, channel=args.channel, symbol=args.symbol,
                                  date=args.date, part=args.part)
        print(json.dumps(result, sort_keys=True))
        return 0

    # verify
    store = _make_store(args)
    listing = _load_listing(args.tape_list_file)
    ok, lines = verify_all(store, listing)
    for line in lines:
        print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
