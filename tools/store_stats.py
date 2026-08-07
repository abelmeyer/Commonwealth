#!/usr/bin/env python3
"""Measure what the recorded store actually costs per row (D-080).

The disk-full incident (D-078) raised a question no one had measured: is the
store's size inherent to the data, or are we storing it inefficiently? The
answer decides whether the fix is "spend money on storage" or "fix the
encoding", and those differ by roughly an order of magnitude.

The suspicion worth testing: every row of `book_l2` carries `venue`
("KRAKEN"), `symbol` ("BTC-USD") and `side` ("bid"/"ask") as full strings.
Those three columns have 1, 3 and 2 distinct values respectively across the
entire store, so dictionary/categorical encoding would make them nearly free.
The numeric payload of a book row is 6 fields = ~34 bytes; if observed
bytes/row is far above that, the overhead is addressable at the source.

READ-ONLY. Opens the store, reads metadata and a small sample, writes nothing.
Safe to run on a full disk — it is the diagnostic you want precisely when
there is no room to spare.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.qc.config import QCConfig  # noqa: E402

SAMPLE_ROWS = 2000


def _dir_bytes(path: Path) -> int:
    try:
        out = subprocess.run(["du", "-sb", str(path)], capture_output=True, text=True)
        return int(out.stdout.split()[0])
    except Exception:  # noqa: BLE001 - best effort; size is context, not a result
        return 0


def main() -> int:
    import arcticdb

    config = QCConfig()
    uri = config.arctic_uri
    root = Path(uri.replace("lmdb://", ""))
    arctic = arcticdb.Arctic(uri)

    print(f"store: {uri}\n")
    grand_rows = 0
    grand_bytes = 0

    for channel in sorted(arctic.list_libraries()):
        lib = arctic[channel]
        chan_bytes = _dir_bytes(root / channel)
        symbols = lib.list_symbols()
        rows = 0
        for sym in symbols:
            try:
                rows += int(lib.get_description(sym).row_count)
            except Exception:  # noqa: BLE001 - one bad symbol must not stop the audit
                pass
        grand_rows += rows
        grand_bytes += chan_bytes
        per_row = (chan_bytes / rows) if rows else 0
        print(f"{channel:<16} {len(symbols):>5} symbols  {rows:>12,} rows  "
              f"{chan_bytes / 1e9:>7.2f} GB  {per_row:>7.1f} B/row")

    print(f"\n{'TOTAL':<16} {'':>5}          {grand_rows:>12,} rows  "
          f"{grand_bytes / 1e9:>7.2f} GB  "
          f"{(grand_bytes / grand_rows if grand_rows else 0):>7.1f} B/row")

    # The reference point that makes the number interpretable.
    print("\nA book row's numeric payload is 6 fields (2 timestamps, price, size,")
    print("2 bools) = ~34 bytes. Well-encoded columnar storage of that, with the")
    print("three low-cardinality string columns dictionary-encoded, should land")
    print("in the 15-40 B/row range. Materially above that is addressable")
    print("overhead, not inherent data volume.\n")

    # Show the actual per-column cost drivers on a real sample.
    if "book_l2" in arctic.list_libraries():
        lib = arctic["book_l2"]
        syms = lib.list_symbols()
        if syms:
            df = lib.tail(syms[0], SAMPLE_ROWS).data
            print(f"sample of {len(df):,} book rows from {syms[0]}:")
            for col in df.columns:
                s = df[col]
                nunique = s.nunique(dropna=False)
                print(f"  {col:<18} dtype={str(s.dtype):<16} distinct={nunique}")
            print("\ndistinct==1 or a handful over thousands of rows means the column")
            print("is pure repetition and costs far more than the information it carries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
