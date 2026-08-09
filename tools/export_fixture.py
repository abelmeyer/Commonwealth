#!/usr/bin/env python3
"""Export a real-data fixture from the recorded store into the repo (D-096).

Nothing in this repo has ever touched real recorded data: every cost parameter
is a documented guess, `costs.calibrate` has never run, and the fill simulator
is validated only against synthetic paths. The blocker was always logistics —
sessions cannot reach the VPS, and the store was 20 GB. After the D-094 rebuild
the *entire* trades channel is ~2 MB, which is smaller than some docs in this
repo. So the store comes to the code: this tool writes compressed parquet
fixtures small enough to commit, and the VPS pushes them on a branch.

RULES §1 check (done before this tool existed, recorded here): the locked
holdout is per-tribute, crystallized at each tribute's REGISTRATION timestamp.
No tribute is registered as of this export, so no recorded byte is anyone's
holdout. The moment tributes exist, their forward holdout is data recorded
AFTER their registration — which a static committed fixture can never contain.

Exports:
  * trades  — every row, all symbols (the whole channel is tiny).
  * book_l2 — a window (default 3h) ending at the recording's end, per symbol.

READ-ONLY on the store. Refuses to write more than MAX_TOTAL_MB so a mistake
cannot turn the git repo into a data warehouse — bulk data still belongs in
object storage (D-080), fixtures belong here.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder import schemas as S  # noqa: E402

DEFAULT_SOURCE = "lmdb:///opt/commonwealth/data/arctic"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "fixtures" / "real"
MAX_TOTAL_MB = 40.0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", default=DEFAULT_SOURCE)
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--book-hours", type=float, default=3.0,
                   help="book_l2 window length, taken from the END of each feed")
    return p.parse_args()


def main() -> int:
    import arcticdb

    args = parse_args()
    arctic = arcticdb.Arctic(args.source)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    total = 0
    manifest_lines = ["# Real-data fixture manifest (D-096)", ""]

    for channel, window_h in ((S.CHANNEL_TRADES, None), (S.CHANNEL_BOOK, args.book_hours)):
        if not arctic.has_library(channel):
            print(f"  (no {channel} library, skipped)")
            continue
        lib = arctic[channel]
        for sym in sorted(lib.list_symbols()):
            desc = lib.get_description(sym)
            rows = int(desc.row_count)
            if not rows:
                continue
            if window_h is None:
                df = lib.read(sym).data
            else:
                # Row-offset the tail rather than date_range (see rebuild_store.py:
                # tz-naive stored indices make date_range unreliable across
                # arcticdb versions). Estimate rows/hour from the full span.
                lo, hi = (pd.Timestamp(t) for t in desc.date_range)
                span_h = max((hi - lo).total_seconds() / 3600.0, 0.001)
                take = min(rows, max(1000, int(rows * window_h / span_h)))
                df = lib.read(sym, row_range=(rows - take, rows)).data

            df = df.reset_index(drop=True)
            for col in (S.EVENT_TS, S.KNOWN_TS):
                if col in df.columns and getattr(df[col].dt, "tz", None) is None:
                    df[col] = df[col].dt.tz_localize("UTC")

            fname = f"{channel}__{sym.replace('/', '-')}.parquet"
            path = out / fname
            df.to_parquet(path, compression="zstd", index=False)
            mb = path.stat().st_size / 1e6
            total += path.stat().st_size
            t0, t1 = df[S.KNOWN_TS].min(), df[S.KNOWN_TS].max()
            print(f"  {fname:<44} {len(df):>10,} rows  {mb:>6.2f} MB  {t0} -> {t1}")
            manifest_lines.append(f"- `{fname}` — {len(df):,} rows, {t0} → {t1}")

            if total > MAX_TOTAL_MB * 1e6:
                print(f"\nABORTING: fixtures exceed {MAX_TOTAL_MB} MB — this repo is not "
                      "a data warehouse (D-080). Shrink --book-hours.")
                return 2

    manifest_lines += ["", f"Exported by tools/export_fixture.py; total {total / 1e6:.1f} MB.",
                       "No tribute was registered at export time, so none of this is holdout (RULES §1)."]
    (out / "MANIFEST.md").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(f"\ntotal {total / 1e6:.1f} MB in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
