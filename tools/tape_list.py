"""Enumerate the droplet's ArcticDB store for the tape export (D-192).

Prints ONE JSON object to stdout: ``{library: {symbol: {row_count,
min_known_ts, max_known_ts}}}`` for every library except ``book_l2``, which
the operator is deleting unread (D-191) and this tool never opens — it is
skipped by name before anything else happens, not merely left out of the
result.

READ-ONLY: it lists libraries and symbols and reads a description plus the
first and last row of each symbol. It never writes, prunes, or deletes
anything in the store.

Why a library can still disappear mid-listing: ArcticDB's own config
(``_arctic_cfg``) can keep naming a library after its on-disk directory is
removed (exactly what happens here once the operator deletes ``book_l2``'s
directory — the config entry can outlive it). ``arctic.list_libraries()``
enumerates the config, not the filesystem, so opening a stale entry is
reported as an error for that one library rather than crashing the run; the
export workflow (``tools/tape_export.py``) then simply has nothing to do for
it.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Dict, Optional

# The channel this tool must never open, at all, regardless of what
# ``list_libraries()`` reports (D-191, operator 2026-09-27: "delete" unread).
SKIP_LIBRARY = "book_l2"


class ArcticLike:
    """The subset of an ``arcticdb.Arctic`` handle this tool needs (for tests)."""

    def list_libraries(self):  # pragma: no cover - protocol
        ...

    def __getitem__(self, name: str):  # pragma: no cover - protocol
        ...


def _default_arctic(uri: str) -> ArcticLike:
    import arcticdb  # lazy: heavy native dep, only needed against a real store

    return arcticdb.Arctic(uri)


def _feed_stats(lib, symbol: str) -> Dict[str, Any]:
    desc = lib.get_description(symbol)
    row_count = int(desc.row_count)
    if row_count == 0:
        return {"row_count": 0, "min_known_ts": None, "max_known_ts": None}
    import pandas as pd

    first = lib.read(symbol, row_range=(0, 1)).data
    last = lib.read(symbol, row_range=(row_count - 1, row_count)).data
    # known_ts is both the store's index and a retained column (storage.py
    # writes ``set_index(KNOWN_TS, drop=False)``), and the store is written
    # in known_ts order with ``validate_index=True`` — so row 0 is the
    # earliest and the last row is the latest without needing a sort here.
    min_ts = pd.Timestamp(first["known_ts"].iloc[0])
    max_ts = pd.Timestamp(last["known_ts"].iloc[0])
    return {
        "row_count": row_count,
        "min_known_ts": min_ts.isoformat(),
        "max_known_ts": max_ts.isoformat(),
    }


def build_listing(
    arctic: ArcticLike, *, skip: str = SKIP_LIBRARY
) -> Dict[str, Dict[str, Any]]:
    """Return the per-library, per-symbol listing. Pure function of ``arctic``, for tests."""
    result: Dict[str, Dict[str, Any]] = {}
    for lib_name in sorted(arctic.list_libraries()):
        if lib_name == skip:
            continue
        try:
            lib = arctic[lib_name]
            symbols = sorted(lib.list_symbols())
        except Exception as exc:  # noqa: BLE001 - a stale _arctic_cfg entry must not crash the run
            result[lib_name] = {"_error": str(exc)}
            continue
        feeds: Dict[str, Any] = {}
        for sym in symbols:
            try:
                feeds[sym] = _feed_stats(lib, sym)
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not blind the rest
                feeds[sym] = {"_error": str(exc)}
        result[lib_name] = feeds
    return result


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--uri", default="lmdb:///opt/commonwealth/data/arctic")
    return p.parse_args(argv)


def main(
    argv=None, *, arctic_factory: Optional[Callable[[str], ArcticLike]] = None
) -> int:
    args = parse_args(argv)
    factory = arctic_factory or _default_arctic
    arctic = factory(args.uri)
    listing = build_listing(arctic)
    json.dump(listing, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
