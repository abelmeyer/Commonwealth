#!/usr/bin/env python3
"""Rewrite an ArcticDB store to reclaim retained-version bloat (D-094).

`prune_previous_versions=True` in `cornucopia/recorder/storage.py` stops the
store from growing with the write count from now on. It cannot shrink what is
already on disk: **LMDB never returns pages to the filesystem**, so a store that
grew to 20.91 GB holding ~300 MB of market data stays 20.91 GB no matter what is
pruned or compacted inside it. (Measured: `defragment_symbol_data` made it 9.4%
*larger*.) The only way back is to write the data out to a fresh store.

This tool does the safe half only. It reads the source store in bounded chunks
and writes each feed into a new store through the ordinary `ArcticWriter`, then
verifies the copy. **It never deletes, prunes or modifies the source.** Freeing
the old store is a separate, deliberate operator act, taken only after this tool
reports a verified copy.

Order matters when the disk is nearly full. Rewriting a channel needs room for
its *output*, so do the cheap channel first and delete its source to fund the
expensive one:

    1. rebuild `trades`   (51k rows -> ~2 MB)   then free the old 2.6 GB
    2. rebuild `book_l2`  (8.8M rows -> ~420 MB) then free the old 18 GB

Chunking is by ROW OFFSET, not time window. The first version sliced with
`date_range` and died on the droplet's `book_l2` with "Can't append dataframe
with start index ... to existing sequence ending at ...": the stored index there
is tz-naive while the query bounds were made tz-aware, so the range filter did
not bite and every chunk returned the whole feed. Row offsets carry no timezone,
no index-sortedness assumption, and no dependence on the ArcticDB version.

Usage:
    python tools/rebuild_store.py --channel book_l2 --check     # read-only
    python tools/rebuild_store.py --channel trades              # copy + verify
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder import schemas as S  # noqa: E402
from cornucopia.recorder.storage import ArcticWriter  # noqa: E402

DEFAULT_SOURCE = "lmdb:///opt/commonwealth/data/arctic"
DEFAULT_DEST = "lmdb:///opt/commonwealth/data/arctic_rebuilt"
# Below this, a rewrite risks being the thing that finally fills the disk —
# which is the failure this whole exercise exists to undo.
MIN_FREE_BYTES = 150 * 1024 * 1024


def _dir_bytes(path: Path) -> int:
    try:
        out = subprocess.run(["du", "-sb", str(path)], capture_output=True, text=True)
        return int(out.stdout.split()[0])
    except Exception:  # noqa: BLE001 - size is context, not a result
        return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", default=DEFAULT_SOURCE)
    p.add_argument("--dest", default=DEFAULT_DEST)
    p.add_argument("--channel", required=True, choices=sorted(S.SCHEMAS))
    p.add_argument("--rows-per-chunk", type=int, default=250_000,
                   help="rows read at a time; the memory bound on a 1 GB node")
    p.add_argument("--chunk-hours", type=float, default=1.0,
                   help="deprecated, ignored — chunking is by row offset (see --rows-per-chunk)")
    p.add_argument("--check", action="store_true",
                   help="READ-ONLY: report row counts and whether each feed's known_ts "
                        "is chronologically ordered. Writes nothing, copies nothing.")
    return p.parse_args()


def _check(lib, rows_per_chunk: int) -> int:
    """Report, per feed, whether the source is actually in chronological order.

    An append-only store is *supposed* to be ordered, and the recorder writes
    with ``validate_index=True``, so this should be vacuous. It is worth
    measuring anyway: the store survived a crash loop and several restarts
    (D-076/D-077/D-078), and a rebuild that assumes order it does not have is
    how a corrupt copy gets reported as a success.
    """
    ok = True
    for sym in sorted(lib.list_symbols()):
        desc = lib.get_description(sym)
        total = int(desc.row_count)
        if not total:
            print(f"  {sym:<24} empty")
            continue
        inversions = 0
        first_bad = None
        last_ts = None
        for start in range(0, total, rows_per_chunk):
            stop = min(start + rows_per_chunk, total)
            s = lib.read(sym, row_range=(start, stop)).data[S.KNOWN_TS]
            vals = s.to_numpy(dtype="datetime64[ns]")
            bad = int((np.diff(vals) < 0).sum())
            if last_ts is not None and vals[0] < last_ts:
                bad += 1
            if bad and first_bad is None:
                first_bad = start
            inversions += bad
            last_ts = vals[-1]
        verdict = "ORDERED" if not inversions else f"OUT OF ORDER ({inversions:,} inversions, first near row {first_bad:,})"
        print(f"  {sym:<24} {total:>12,} rows  {verdict}")
        ok = ok and not inversions
    print("\nREAD-ONLY: nothing was copied or modified.")
    if not ok:
        print("At least one feed is not chronologically ordered — an append-based")
        print("rebuild cannot preserve it as-is. Say so before choosing a strategy.")
    return 0 if ok else 5


def main() -> int:
    import arcticdb

    args = parse_args()
    src = arcticdb.Arctic(args.source)
    if not src.has_library(args.channel):
        print(f"source has no library {args.channel!r}")
        return 2

    dest_root = Path(args.dest.replace("lmdb://", ""))
    dest_root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest_root).free
    if free < MIN_FREE_BYTES:
        print(f"REFUSING: only {free / 1e6:.0f} MB free. Rebuild the cheap channel first "
              f"and free its source before rewriting a large one.")
        return 2

    lib = src[args.channel]
    src_bytes = _dir_bytes(Path(args.source.replace("lmdb://", "")) / args.channel)
    print(f"channel {args.channel}: {src_bytes / 1e9:.2f} GB on disk, {free / 1e9:.2f} GB free\n")

    if args.check:
        return _check(lib, args.rows_per_chunk)

    writer = ArcticWriter(args.dest)  # prunes previous versions (D-094)

    # A previous run that died partway leaves rows in the destination. Appending
    # onto them would either duplicate data or fail deep inside ArcticDB with an
    # ordering error, so refuse up front and say exactly what to remove. Silent
    # resumption is not safe here: this tool's whole purpose is producing a copy
    # trustworthy enough to delete the original.
    dest_lib = arcticdb.Arctic(args.dest)[args.channel]
    occupied = [s for s in dest_lib.list_symbols()
                if int(dest_lib.get_description(s).row_count)]
    if occupied:
        print(f"REFUSING: destination already holds {len(occupied)} feed(s) for "
              f"{args.channel!r} — probably a partial earlier run.")
        print(f"  Remove it and start clean:  rm -rf {dest_root / args.channel}")
        print("  (The SOURCE is untouched; only the partial copy needs clearing.)")
        return 6

    grand_in = grand_out = 0

    for sym in sorted(lib.list_symbols()):
        desc = lib.get_description(sym)
        if not desc.row_count:
            continue
        expected = int(desc.row_count)

        # Chunk by ROW OFFSET, not by time window. The first version of this
        # tool sliced with `date_range` and died on book_l2 with "Can't append
        # dataframe with start index ... to existing sequence ending at ...".
        # Row offsets are exact, monotonic by construction, and carry no
        # assumption that the source's index is sorted — which, after the D-078
        # crash loop, is precisely the assumption that was not safe to make.
        written = 0
        last_ts = None
        for start in range(0, expected, args.rows_per_chunk):
            stop = min(start + args.rows_per_chunk, expected)
            df = lib.read(sym, row_range=(start, stop)).data
            if df is None or df.empty:
                continue
            flat = df.reset_index(drop=True)
            for col in (S.EVENT_TS, S.KNOWN_TS):
                if col in flat.columns and getattr(flat[col].dt, "tz", None) is None:
                    flat[col] = flat[col].dt.tz_localize("UTC")

            # Appending requires non-decreasing known_ts. Sort within the chunk,
            # then refuse loudly if this chunk starts before the previous one
            # ended: that means the SOURCE is out of order, and silently
            # dropping or reordering rows to get past it would corrupt the copy
            # while reporting success.
            flat = flat.sort_values(S.KNOWN_TS, kind="stable")
            first, this_last = flat[S.KNOWN_TS].iloc[0], flat[S.KNOWN_TS].iloc[-1]
            if last_ts is not None and first < last_ts:
                print(f"\n  OUT OF ORDER in {sym} at source rows {start}-{stop}: this "
                      f"chunk starts {first}, previous ended {last_ts}.")
                print("  The source itself is not chronologically ordered. Re-run with")
                print("  --check for the full picture; the copy is NOT trustworthy until")
                print("  this is understood. Source untouched.")
                return 4
            written += writer.write(args.channel, flat)
            last_ts = this_last
            del df, flat

        grand_in += expected
        grand_out += written
        flag = "OK " if written == expected else "MISMATCH"
        print(f"  {flag} {sym:<24} {expected:>12,} -> {written:>12,}")
        if written != expected:
            print("\nABORTING: row count changed. The source is untouched; investigate "
                  "before freeing anything.")
            return 3

    dest_bytes = _dir_bytes(dest_root / args.channel)
    print(f"\n{grand_in:,} rows copied, verified by count.")
    print(f"{src_bytes / 1e9:.2f} GB -> {dest_bytes / 1e9:.3f} GB "
          f"({dest_bytes / src_bytes * 100:.1f}% of original)" if src_bytes else "")
    print(f"\nSource untouched at {args.source}. Verify the numbers above, then free")
    print("the old library yourself — this tool will not delete recorded data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
