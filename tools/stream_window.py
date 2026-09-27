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

Memory: the droplet has 1 GB (D-192: 2 GB on the current box) of RAM and D-071
was an OOM, so feeds are read in bounded row-offset chunks and no window is
ever materialised whole. Progress goes to STDERR so it cannot corrupt the
stream on stdout.

Two modes, mutually exclusive:

* ``--start``/``--end`` — the original whole-channel window: every symbol in
  the library, rows whose index falls in ``[start, end)``, with two extra
  convenience columns (``arctic_symbol``, ``known_ts_index``) inserted ahead
  of the schema columns.
* ``--symbol``/``--date`` (D-192, the historical tape export) — ONE symbol,
  ONE UTC calendar day, output as exactly the channel's recorded schema
  columns (no extra columns), which is what ``tools/tape_export.py`` writes
  straight to Parquet. ``symbol`` must be an exact, existing entry in
  ``lib.list_symbols()`` — checked here by plain string-set membership, never
  by interpolating it into a shell or a query string, so the dots and dashes
  Kalshi symbols contain (``kalshi.KXHIGHNY-25JUL05-B69.5``) need no escaping.
"""
from __future__ import annotations

import argparse
import sys


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--uri", default="lmdb:///opt/commonwealth/data/arctic")
    p.add_argument("--channel", required=True)
    p.add_argument("--chunk-rows", type=int, default=250_000)
    p.add_argument("--start", help="whole-channel window mode: ISO start, paired with --end")
    p.add_argument("--end", help="whole-channel window mode: ISO end, paired with --start")
    p.add_argument("--symbol", help="one-feed-one-day mode: exact arctic symbol, paired with --date")
    p.add_argument("--date", help="one-feed-one-day mode: UTC day YYYY-MM-DD, paired with --symbol")
    args = p.parse_args(argv)

    have_window = args.start is not None or args.end is not None
    have_day = args.symbol is not None or args.date is not None
    if have_window and have_day:
        p.error("pass --start/--end OR --symbol/--date, not both")
    if have_window and (args.start is None or args.end is None):
        p.error("--start and --end must be given together")
    if have_day and (args.symbol is None or args.date is None):
        p.error("--symbol and --date must be given together")
    if not have_window and not have_day:
        p.error("pass either --start/--end or --symbol/--date")
    return args


def _open_library(uri: str, channel: str):
    import arcticdb  # lazy: heavy native dep, only present on a node with requirements.txt

    arctic = arcticdb.Arctic(uri)
    if not arctic.has_library(channel):
        return None
    return arctic[channel]


def _stream_window(lib, channel: str, start: str, end: str, chunk_rows: int) -> int:
    import pandas as pd
    import pyarrow as pa

    # Both bounds forced tz-aware UTC. The stored index is tz-naive on some
    # feeds and tz-aware on others (the D-081 trap), so the index is normalised
    # to UTC below and the bounds must meet it there or the comparison raises.
    start_ts = pd.Timestamp(start, tz="UTC")
    end_ts = pd.Timestamp(end, tz="UTC")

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
            for lo in range(0, n, chunk_rows):
                hi = min(lo + chunk_rows, n)
                df = lib.read(arctic_symbol, row_range=(lo, hi)).data
                if df.empty:
                    continue
                idx = pd.to_datetime(df.index)
                if idx.tz is None:
                    idx = idx.tz_localize("UTC")
                else:
                    idx = idx.tz_convert("UTC")
                keep = (idx >= start_ts) & (idx < end_ts)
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
    log(f"TOTAL {channel}: {total:,} rows")
    return 0


def _stream_one_symbol_day(lib, symbol: str, date: str, chunk_rows: int) -> int:
    # Exact match against the library's real symbols — a plain Python set
    # membership test. Nothing about `symbol` is ever passed to a shell or
    # interpolated into a query string, so its dots/dashes need no escaping
    # and a value that isn't a real symbol is refused here, not guessed at.
    if symbol not in set(lib.list_symbols()):
        log(f"no such symbol: {symbol!r}")
        return 2

    # Imported only after the refusal above, so refusing needs neither.
    import pandas as pd
    import pyarrow as pa

    day_start = pd.Timestamp(date, tz="UTC")
    day_end = day_start + pd.Timedelta(days=1)
    n = lib.get_description(symbol).row_count

    writer = None
    total = 0
    sink = pa.output_stream(sys.stdout.buffer)
    try:
        for lo in range(0, n, chunk_rows):
            hi = min(lo + chunk_rows, n)
            df = lib.read(symbol, row_range=(lo, hi)).data
            if df.empty:
                continue
            idx = pd.to_datetime(df.index)
            if idx.tz is None:
                idx = idx.tz_localize("UTC")
            else:
                idx = idx.tz_convert("UTC")
            keep = (idx >= day_start) & (idx < day_end)
            if keep.any():
                # Pure schema columns, no convenience columns — this is what
                # tools/tape_export.py writes straight to Parquet (D-192 §2:
                # "columns must be exactly the channel's schema").
                out = df.loc[keep].reset_index(drop=True)
                table = pa.Table.from_pandas(out, preserve_index=False)
                if writer is None:
                    writer = pa.ipc.new_stream(sink, table.schema)
                writer.write_table(table)
                total += len(out)
            # The store is chronological (validate_index=True on every
            # append), so once a chunk reaches the day's end, no later chunk
            # can still be inside it — safe to stop the scan there.
            if idx.max() >= day_end:
                break
    finally:
        if writer is not None:
            writer.close()
    log(f"TOTAL {symbol} {date}: {total:,} rows")
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    lib = _open_library(args.uri, args.channel)
    if lib is None:
        log("no such library: " + args.channel)
        return 2
    if args.symbol is not None:
        return _stream_one_symbol_day(lib, args.symbol, args.date, args.chunk_rows)
    return _stream_window(lib, args.channel, args.start, args.end, args.chunk_rows)


if __name__ == "__main__":
    raise SystemExit(main())
