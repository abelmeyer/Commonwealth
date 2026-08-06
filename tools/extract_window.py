#!/usr/bin/env python3
"""Extract a time window from the recorded store into portable parquet (D-081).

Built for one decision: the recording droplet is out of disk, and the ~19 GB
already on it is a mix of genuinely irreplaceable market data and stretches
degraded by the D-078 crash loop. Before anything is freed, the part worth
keeping has to come OFF the box — and the part worth keeping is a *clean
slice*, not the bulk.

Why a slice is enough: every piece of outstanding "nothing has touched real
data" work — pointing the PIT loaders at a real store, running
`costs.calibrate` to replace guessed spread/σ/ADV, validating the fill
simulator — needs a few hours of honest data, not a full day. A 1-3h window
from a known-clean stretch serves all of it.

Two constraints this tool is built around, both learned the hard way:

* **Memory** — the node has 1 GB of RAM and D-071 was an OOM. Reads are
  chunked; a window is never materialised whole.
* **Disk** — the node is nearly full, so writing the extract must not be what
  finally fills it. Output is compressed parquet (this data is highly
  repetitive and should shrink several-fold), the tool refuses to start
  without headroom, and it reports the achieved compression ratio — which is
  itself the number that tells us what archival will cost (D-080).

READ-ONLY with respect to the store: it reads and writes a new file. It never
deletes, prunes, or modifies recorded data. Freeing space is a separate,
deliberate act.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from cornucopia.qc.arctic_reader import ArcticReader  # noqa: E402
from cornucopia.qc.config import QCConfig  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402

CHUNK = pd.Timedelta(minutes=15)
MIN_FREE_BYTES = 400 * 1024 * 1024  # refuse to run with less than this spare


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start", required=True, help="window start, UTC ISO (e.g. 2026-08-06T03:00:00Z)")
    p.add_argument("--hours", type=float, default=1.0, help="window length in hours (default 1)")
    p.add_argument("--out", default="data/extract", help="output directory")
    p.add_argument("--channels", default=f"{S.CHANNEL_BOOK},{S.CHANNEL_TRADES}",
                   help="comma-separated channels")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    config = QCConfig()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    free = shutil.disk_usage(out_dir).free
    if free < MIN_FREE_BYTES:
        print(f"REFUSING: only {free / 1e6:.0f} MB free. Free space before extracting —")
        print("filling the disk with the rescue copy is the failure this guards against.")
        return 2

    start = pd.Timestamp(args.start)
    if start.tzinfo is None:
        start = start.tz_localize("UTC")
    end = start + pd.Timedelta(hours=args.hours)
    reader = ArcticReader(config.arctic_uri)

    print(f"window {start} -> {end}  ({args.hours}h)")
    print(f"free space: {free / 1e9:.2f} GB\n")

    total_rows = 0
    total_bytes = 0
    for channel in [c.strip() for c in args.channels.split(",") if c.strip()]:
        for venue, symbol in reader.list_feeds(channel):
            # One parquet file PER CHUNK, written and released immediately.
            # Accumulating the window in a list and concatenating at the end
            # would put the whole extract in RAM — on a 1 GB node that is the
            # D-071 OOM again, and this tool exists to rescue data, not to
            # kill the recorder while doing it.
            feed_dir = out_dir / f"{channel}__{venue}__{symbol}".replace("/", "-")
            rows = 0
            size = 0
            cursor = start
            part = 0
            while cursor < end:
                stop = min(cursor + CHUNK, end)
                df = reader.read_window(channel, venue, symbol, cursor, stop)
                if df is not None and not df.empty:
                    feed_dir.mkdir(parents=True, exist_ok=True)
                    path = feed_dir / f"part-{part:05d}.parquet"
                    df.to_parquet(path, compression="zstd")
                    rows += len(df)
                    size += path.stat().st_size
                    part += 1
                    del df
                    if shutil.disk_usage(out_dir).free < MIN_FREE_BYTES:
                        print(f"\nSTOPPING: free space fell below {MIN_FREE_BYTES / 1e6:.0f} MB "
                              f"mid-extract. Parts written so far are complete and readable.")
                        return 3
                cursor = stop
            if not rows:
                continue
            total_rows += rows
            total_bytes += size
            print(f"  {channel:<10} {venue:<8} {symbol:<10} {rows:>10,} rows  "
                  f"{size / 1e6:>8.1f} MB  {size / rows if rows else 0:>6.1f} B/row")

    print(f"\nextracted {total_rows:,} rows -> {total_bytes / 1e6:.1f} MB in {out_dir}")
    if total_rows:
        print(f"parquet+zstd cost: {total_bytes / total_rows:.1f} B/row")
        print("Compare against the store's B/row from tools/store_stats.py — the ratio")
        print("is what compressed archival would actually save (D-080).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
