"""Stream a recorded window off the droplet as an Arrow IPC stream on stdout.

Why streaming rather than ``tools/extract_window.py``: that tool writes parquet
to the droplet's own disk and refuses to start under 400 MB free. The droplet
has ~260 MB. The clean slice still has to come off the box, so this writes to
STDOUT instead — the bytes go down the SSH pipe and never touch the local
filesystem, which removes the disk from the problem entirely.

Arrow IPC, not parquet, precisely because stdout is not seekable: the IPC
stream format is written and read front-to-back, while parquet places its
footer last and expects to seek.

READ-ONLY on the store: it opens libraries, reads row ranges, and writes to a
pipe. It never deletes, prunes, or modifies recorded data.

Memory: the droplet has 1 GB of RAM and D-071 was an OOM, so feeds are read in
bounded row-offset chunks and no window is ever materialised whole. Progress
goes to STDERR so it cannot corrupt the stream on stdout.
"""
from __future__ import annotations

import argparse
import sys

import pandas as pd
import pyarrow as pa
import arcticdb


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--uri", default="lmdb:///opt/commonwealth/data/arctic")
    p.add_argument("--channel", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--chunk-rows", type=int, default=250_000)
    args = p.parse_args()

    # Both bounds forced tz-aware UTC. The stored index is tz-naive on some
    # feeds and tz-aware on others (the D-081 trap), so the index is normalised
    # to UTC below and the bounds must meet it there or the comparison raises.
    start = pd.Timestamp(args.start, tz="UTC")
    end = pd.Timestamp(args.end, tz="UTC")
    arctic = arcticdb.Arctic(args.uri)
    if not arctic.has_library(args.channel):
        log("no such library: " + args.channel)
        return 2
    lib = arctic[args.channel]

    writer = None
    total = 0
    sink = pa.output_stream(sys.stdout.buffer)
    try:
        for arctic_symbol in sorted(lib.list_symbols()):
            # date_range on a tz-naive stored index is the D-081 trap: the
            # filter silently fails to bite and every chunk returns the whole
            # feed. Read by row offset, then filter in pandas, which carries no
            # timezone or index-sortedness assumption.
            n = lib.get_description(arctic_symbol).row_count
            kept_here = 0
            for lo in range(0, n, args.chunk_rows):
                hi = min(lo + args.chunk_rows, n)
                df = lib.read(arctic_symbol, row_range=(lo, hi)).data
                if df.empty:
                    continue
                idx = pd.to_datetime(df.index)
                if idx.tz is None:
                    idx = idx.tz_localize("UTC")
                else:
                    idx = idx.tz_convert("UTC")
                keep = (idx >= start) & (idx < end)
                if not keep.any():
                    continue
                out = df.loc[keep].copy()
                out.insert(0, "arctic_symbol", arctic_symbol)
                out.insert(1, "known_ts_index", idx[keep].tz_localize(None))
                table = pa.Table.from_pandas(out, preserve_index=False)
                if writer is None:
                    writer = pa.ipc.new_stream(sink, table.schema)
                writer.write_table(table)
                kept_here += len(out)
                total += len(out)
            log(f"  {arctic_symbol}: kept {kept_here:,} of {n:,}")
    finally:
        if writer is not None:
            writer.close()
    log(f"TOTAL {args.channel}: {total:,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
