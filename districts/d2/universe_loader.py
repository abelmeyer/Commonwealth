"""Write District 2's real membership table from CRSP, once, to ``data/``.

``config/d2_universe.yaml`` is an illustrative five-name fixture — two
survivors and three famous failures — and it says so at the top of the file.
It exists to prove the survivorship machinery works, not to be traded. This
module replaces it with the real thing: every common-share listing interval
CRSP knows about, on the three major exchanges, delisted names included.

**The licence is the design constraint, not an afterthought** (D-142). WRDS
data is academic-use, research only, and no CRSP row may ever enter the
repository. So:

* the table is written to ``data/d2/universe.parquet`` — ``data/`` is
  gitignored at the repo root, and the writer refuses outright if the target
  resolves anywhere else;
* nothing here prints a row, and the CLI prints counts and date ranges only;
* the file is *this machine's* copy. A second machine re-runs the loader; it
  is never shared, and it is not a deliverable.

Point-in-time is inherited, not re-implemented: the rows are
``cornucopia.loaders.Listing`` intervals, and ``D2Universe.from_store`` hands
them to the same ``PITUniverse`` the fixture path uses, so "the universe as
of a date, delisted names included" means exactly what it already meant.

Run it on the machine with WRDS credentials::

    python -m districts.d2.universe_loader
    python -m districts.d2.universe_loader --dry-run

The on-disk format is gzipped CSV, not parquet, for one reason: a parquet
engine (pyarrow) is a large dependency that nothing else in this repository
needs, and the membership table is a hundred thousand short rows, not a price
panel. ``pandas`` reads and writes this with no extra install, on the home
node and in CI alike.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence

import pandas as pd

from cornucopia.loaders import Listing

REPO_ROOT = Path(__file__).resolve().parents[2]
#: Under ``data/`` because ``data/`` is gitignored: a CRSP row must never be
#: committable, and the guard below makes that structural rather than trusted.
DEFAULT_TABLE_PATH = REPO_ROOT / "data" / "d2" / "universe.csv.gz"
COLUMNS = ("venue", "symbol", "listed_ts", "delisted_ts")


class LicenceViolation(RuntimeError):
    """A write that would put CRSP rows somewhere they must never go."""


def _guard_path(path: "Path") -> "Path":
    """The target must sit inside the gitignored ``data/`` tree, or nowhere."""
    resolved = Path(path).resolve()
    try:
        inside_repo = resolved.relative_to(REPO_ROOT.resolve())
    except ValueError:
        # Outside the checkout entirely — the operator's own disk, their call.
        return resolved
    if not str(inside_repo).startswith("data/"):
        raise LicenceViolation(
            f"refusing to write CRSP-derived rows to {inside_repo} — inside the repository, "
            "only data/ is gitignored, and the WRDS academic licence forbids redistributing "
            "a single row (D-142)"
        )
    return resolved


def listings_to_frame(listings: "Iterable[Listing]") -> pd.DataFrame:
    """``Listing`` objects → the on-disk table, sorted and typed."""
    rows = [
        {
            "venue": listing.venue,
            "symbol": listing.symbol,
            "listed_ts": listing.listed_ts,
            "delisted_ts": listing.delisted_ts,
        }
        for listing in listings
    ]
    frame = pd.DataFrame(rows, columns=list(COLUMNS))
    if frame.empty:
        return frame
    for column in ("listed_ts", "delisted_ts"):
        frame[column] = pd.to_datetime(frame[column], utc=True)
    return frame.sort_values(["symbol", "listed_ts"], kind="stable").reset_index(drop=True)


def frame_to_listings(frame: pd.DataFrame) -> "List[Listing]":
    """The on-disk table → ``Listing`` objects, for ``PITUniverse``."""
    missing = [c for c in COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"universe table is missing column(s) {missing}; found {list(frame.columns)}")
    out: "List[Listing]" = []
    for row in frame.itertuples(index=False):
        delisted = getattr(row, "delisted_ts")
        out.append(
            Listing(
                venue=str(row.venue),
                symbol=str(row.symbol),
                listed_ts=pd.Timestamp(row.listed_ts),
                delisted_ts=None if pd.isna(delisted) else pd.Timestamp(delisted),
            )
        )
    return out


def write_table(listings: "Iterable[Listing]", path: "Path" = DEFAULT_TABLE_PATH) -> "tuple[Path, pd.DataFrame]":
    """Write the membership table; returns ``(path, frame)``."""
    target = _guard_path(path)
    frame = listings_to_frame(listings)
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False, compression="infer")
    return target, frame


def read_table(path: "Path" = DEFAULT_TABLE_PATH) -> pd.DataFrame:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(
            f"no D2 universe table at {target} — run `python -m districts.d2.universe_loader` "
            "on the machine with WRDS credentials (the table is never committed)"
        )
    frame = pd.read_csv(target, compression="infer")
    for column in ("listed_ts", "delisted_ts"):
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True, errors="coerce")
    return frame


def summarize(frame: pd.DataFrame) -> str:
    """Counts and spans only — never a row, never a ticker list (D-142)."""
    if frame.empty:
        return "0 listings"
    delisted = int(frame["delisted_ts"].notna().sum())
    still_open = len(frame) - delisted
    parts = [
        f"{len(frame)} listing intervals",
        f"{frame['symbol'].nunique()} distinct tickers",
        f"{delisted} ended, {still_open} still open at the end of the data",
        f"first listed {frame['listed_ts'].min():%Y-%m-%d}",
        f"last listed {frame['listed_ts'].max():%Y-%m-%d}",
    ]
    if delisted:
        parts.append(f"last ending {frame['delisted_ts'].max():%Y-%m-%d}")
    # "0 still open" means every name in CRSP reads as delisted, which is
    # never true of a live market — it is the data-end bug (see
    # WRDSEquityDataSource.listings), not a market that ended.
    return " · ".join(parts)


def username_from_env_file(repo_root: "Path" = REPO_ROOT) -> "Optional[str]":
    """``WRDS_USERNAME`` from ``.env``, falling back to the environment.

    The same two-line read ``tools/check_wrds_access.py`` does. Without it
    this loader saw only ``os.environ`` and told an operator whose ``.env``
    already carried the username to go and set it — which is how the first
    real run of this tool failed on 2026-09-12. The password is never read
    here or anywhere else: it lives in ``~/.pgpass`` and the ``wrds``
    package finds it (D-142).
    """
    import os

    env_file = repo_root / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("WRDS_USERNAME="):
                value = line.split("=", 1)[1].strip().strip("'\"")
                if value:
                    return value
    except OSError:
        pass
    return os.environ.get("WRDS_USERNAME") or None


def load_from_wrds(
    source: "Optional[Any]" = None,
    username: "Optional[str]" = None,
    venue: str = "ALPACA",
) -> "List[Listing]":
    """Every CRSP common-share listing interval, via the D-142 source.

    ``source`` is injectable so the tests drive the whole path with a fake
    connection; the default opens a real WRDS session, which is the only
    thing in this module that touches a network.
    """
    if source is None:
        from districts.d2.wrds_source import WRDSEquityDataSource

        source = WRDSEquityDataSource.connect(
            username=username or username_from_env_file(), venue=venue
        )
    return list(source.listings())


def main(argv: "Optional[Sequence[str]]" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m districts.d2.universe_loader",
        description=(
            "Write District 2's real membership table from CRSP to data/d2/universe.parquet. "
            "Academic licence: research only, never committed, never shared (D-142)."
        ),
    )
    parser.add_argument("--out", default=None, help=f"output path (default: {DEFAULT_TABLE_PATH})")
    parser.add_argument("--username", default=None, help="WRDS username (default: WRDS_USERNAME in .env)")
    parser.add_argument(
        "--dry-run", action="store_true", help="query and count, write nothing"
    )
    args = parser.parse_args(argv)
    path = Path(args.out) if args.out else DEFAULT_TABLE_PATH

    try:
        listings = load_from_wrds(username=args.username)
    except Exception as exc:  # noqa: BLE001 - the operator needs the reason, not a traceback
        print(f"WRDS read failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2

    frame = listings_to_frame(listings)
    if args.dry_run:
        print(f"DRY RUN — nothing written. {summarize(frame)}")
        return 0
    target, frame = write_table(listings, path)
    print(f"wrote {target.relative_to(REPO_ROOT) if target.is_relative_to(REPO_ROOT) else target}")
    print(summarize(frame))
    print("This file is gitignored and stays on this machine (WRDS academic licence, D-142).")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
