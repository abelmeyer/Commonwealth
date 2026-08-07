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

Usage:
    python tools/rebuild_store.py --channel trades              # copy + verify
    python tools/rebuild_store.py --channel book_l2 --chunk-hours 1
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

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
    p.add_argument("--chunk-hours", type=float, default=1.0,
                   help="read window size; the memory bound on a 1 GB node")
    return p.parse_args()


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
    writer = ArcticWriter(args.dest)  # prunes previous versions (D-094)
    src_bytes = _dir_bytes(Path(args.source.replace("lmdb://", "")) / args.channel)
    chunk = pd.Timedelta(hours=args.chunk_hours)

    print(f"channel {args.channel}: {src_bytes / 1e9:.2f} GB on disk, {free / 1e9:.2f} GB free\n")
    grand_in = grand_out = 0

    for sym in sorted(lib.list_symbols()):
        desc = lib.get_description(sym)
        if not desc.row_count:
            continue
        lo, hi = desc.date_range
        lo, hi = pd.Timestamp(lo), pd.Timestamp(hi)
        if lo.tzinfo is None:
            lo, hi = lo.tz_localize("UTC"), hi.tz_localize("UTC")
        expected = int(desc.row_count)

        written = 0
        cursor = lo
        while cursor <= hi:
            stop = min(cursor + chunk, hi)
            df = lib.read(sym, date_range=(cursor, stop)).data
            if df is not None and not df.empty:
                # date_range is inclusive at both ends; drop the rows the previous
                # chunk already carried rather than nudging the bound, which would
                # silently lose any other row sharing that exact known_ts.
                if cursor > lo:
                    df = df[df.index > cursor]
                if not df.empty:
                    flat = df.reset_index(drop=True)
                    for col in (S.EVENT_TS, S.KNOWN_TS):
                        if col in flat.columns and flat[col].dt.tz is None:
                            flat[col] = flat[col].dt.tz_localize("UTC")
                    written += writer.write(args.channel, flat)
                del df
            if stop == hi:
                break
            cursor = stop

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
