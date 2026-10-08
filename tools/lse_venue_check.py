#!/usr/bin/env python3
"""C23 — is LSE's crypto tape Kraken's price history? (docs/lse-site-map-2026-09-07.md,
"New — C23, crypto venue attribution and 1-second regime backfill"; D-134, D-191, D-209.)

LSE's crypto catalog carries no venue field (D-134: ``source: ""``), so a print
in ``districts.d1.lse_source``'s research cache is not attributed to any
exchange. This tool answers the one question that decides whether it is
usable as a stand-in for Kraken anyway: **does LSE's BTC/USD (etc.) 1-second
tape actually track prices our own recorder measured on Kraken, over the same
days?**

It reads two inputs, both local, both already on disk -- no network, no ssh,
no ``mcp__`` tool, per this branch's charter:

* LSE's cached 1-second candles, from ``districts.d1.cache.ResearchCache``
  (``data/research-cache/lse/`` by default) -- exactly what
  ``districts.d1.lse_source.fetch_bars_1s`` writes.
* Our own recorded Kraken trades, as one or more local Parquet files already
  validated against the recorder's ``trades`` schema (``cornucopia.recorder.
  schemas.TRADES_SCHEMA``, re-exported as ``districts.d1.schemas.
  CHANNEL_D1_TRADES``) -- e.g. a day's worth exported by whatever this
  project's tape-export path produces, or the recorder's own local write-once
  files (D-191 §4). This tool does not care how they got onto disk; it only
  reads them.

**The decision rule this tool exists to evaluate** (docs/lse-site-map-2026-09-07.md,
C23): *LSE's tape is usable as a Kraken price stand-in for a day/symbol iff,
at the best-fit timestamp offset, at least :data:`MIN_COVERAGE` of LSE
candles have a Kraken trade within :data:`MATCH_TOLERANCE` and the median
absolute price deviation at that offset is below :data:`MATCH_THRESHOLD_BPS`
basis points.* Below that bar the tape stays unattributed and is reported
``NO_MATCH``; too little overlapping data to judge either way is
``INCONCLUSIVE`` — never silently treated as a pass. Per the site map's own
words, **nothing downstream treats LSE data as Kraken-equivalent until this
tool reports MATCH** on the days in question; this tool only reports, it
never writes that attribution into the cache itself.

Usage (once both inputs exist locally)::

    python -m tools.lse_venue_check --symbol BTC-USD --date 2026-09-15 \\
        --kraken-parquet data/tape/trades/kraken.BTC-USD/2026-09-15/*.parquet
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

from districts.d1 import schemas as S
from districts.d1.cache import DEFAULT_CACHE_ROOT, ResearchCache

#: The decision rule's two numbers, named so the decision file and this
#: module can never drift apart (docs/decisions-inbox/w20.md states them
#: verbatim, quoting these constants rather than re-typing the figures).
MATCH_THRESHOLD_BPS = 5.0
MIN_COVERAGE = 0.5
#: Below this many LSE candles, a verdict either way is a guess, not a check.
MIN_LSE_ROWS = 100
#: How far a Kraken trade may lag an LSE candle's close and still count as
#: "the same instant" once an offset has already been applied -- covers REST
#: fetch jitter on both sides, not clock drift (the offset search covers that).
MATCH_TOLERANCE = pd.Timedelta(seconds=2)
#: Search window for a constant timestamp offset between the two tapes
#: (seconds); wide enough to catch a mislabeled bucket edge (LSE start vs.
#: close, +-1s) or a modest clock skew, narrow enough that a fit outside it
#: is more likely a real mismatch than an alignment bug.
DEFAULT_OFFSETS_SECONDS = tuple(range(-5, 6))

VERDICT_MATCH = "MATCH"
VERDICT_NO_MATCH = "NO_MATCH"
VERDICT_INCONCLUSIVE = "INCONCLUSIVE"


def load_lse_bars(cache: ResearchCache, venue: str, symbol: str, date: pd.Timestamp) -> pd.DataFrame:
    """One UTC day of LSE 1-second bars for ``symbol``, from the research cache."""
    frame = cache.read(S.CHANNEL_D1_LSE_BARS_1S, venue, symbol)
    if frame.empty:
        return frame
    day_start = date.normalize()
    day_end = day_start + pd.Timedelta(days=1)
    mask = (frame[S.EVENT_TS] >= day_start) & (frame[S.EVENT_TS] < day_end)
    return frame.loc[mask].sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


def load_kraken_trades(paths: "Sequence[Path]") -> pd.DataFrame:
    """Our own recorded Kraken trades, from one or more local Parquet files.

    Re-validated against the recorder's ``trades`` schema before use (defence
    in depth, the same posture ``cornucopia.loaders.pit.PITLoader.load``
    takes on every read) -- a file that is not actually recorder-shaped trade
    data fails loudly here rather than silently producing a meaningless
    comparison.
    """
    if not paths:
        return pd.DataFrame(columns=list(S.SCHEMAS[S.CHANNEL_D1_TRADES].columns))
    frames = [pd.read_parquet(p) for p in paths]
    combined = pd.concat(frames, ignore_index=True)
    validated = S.validate(S.CHANNEL_D1_TRADES, combined)
    return validated.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


def _deviation_at_offset(
    lse_bars: pd.DataFrame, kraken_trades: pd.DataFrame, offset_seconds: int
) -> "Dict[str, Any]":
    """Median/max absolute deviation and coverage between LSE closes and the
    nearest preceding Kraken trade, after shifting LSE timestamps by
    ``offset_seconds`` (a candidate correction for a labeling or clock skew
    between the two tapes).
    """
    shifted = lse_bars[[S.EVENT_TS, S.CLOSE]].copy()
    shifted["_shifted_ts"] = shifted[S.EVENT_TS] + pd.Timedelta(seconds=offset_seconds)
    shifted = shifted.sort_values("_shifted_ts", kind="stable")
    kraken_sorted = kraken_trades[[S.EVENT_TS, "price"]].sort_values(S.EVENT_TS, kind="stable")

    merged = pd.merge_asof(
        shifted,
        kraken_sorted,
        left_on="_shifted_ts",
        right_on=S.EVENT_TS,
        direction="backward",
        tolerance=MATCH_TOLERANCE,
        suffixes=("_lse", "_kraken"),
    )
    matched = merged.dropna(subset=["price"])
    n_lse = len(lse_bars)
    n_matched = len(matched)
    coverage = (n_matched / n_lse) if n_lse else 0.0
    if matched.empty:
        return {
            "offset_seconds": offset_seconds,
            "n_matched": 0,
            "coverage": coverage,
            "median_abs_dev_bps": None,
            "max_abs_dev_bps": None,
        }
    delta_bps = ((matched[S.CLOSE] - matched["price"]) / matched["price"]).abs() * 1e4
    return {
        "offset_seconds": offset_seconds,
        "n_matched": n_matched,
        "coverage": coverage,
        "median_abs_dev_bps": float(delta_bps.median()),
        "max_abs_dev_bps": float(delta_bps.max()),
    }


def compare_lse_to_kraken(
    lse_bars: pd.DataFrame,
    kraken_trades: pd.DataFrame,
    *,
    offsets_seconds: "Sequence[int]" = DEFAULT_OFFSETS_SECONDS,
    match_threshold_bps: float = MATCH_THRESHOLD_BPS,
    min_coverage: float = MIN_COVERAGE,
    min_lse_rows: int = MIN_LSE_ROWS,
) -> "Dict[str, Any]":
    """C23's own comparison: every candidate offset's stats, the best fit,
    and the verdict the decision rule (module docstring) resolves to.

    Never raises on thin or empty data -- an ``INCONCLUSIVE`` verdict with
    the reason is the honest report; the loud failure modes (a schema
    breach in ``kraken_trades``) already happened in :func:`load_kraken_trades`.
    """
    n_lse = len(lse_bars)
    if n_lse < min_lse_rows or kraken_trades.empty:
        # Short-circuited before any merge_asof: an empty Kraken side has no
        # timestamp dtype to merge against, and there is nothing an
        # offset-by-offset breakdown would add to "there is no data".
        return {
            "verdict": VERDICT_INCONCLUSIVE,
            "reason": (
                f"only {n_lse} LSE row(s) (need >= {min_lse_rows}) and "
                f"{len(kraken_trades)} Kraken trade(s) -- too little data to judge"
            ),
            "n_lse_rows": n_lse,
            "n_kraken_rows": len(kraken_trades),
            "per_offset": [],
            "best_offset": None,
        }

    per_offset = [_deviation_at_offset(lse_bars, kraken_trades, off) for off in offsets_seconds]

    covered = [o for o in per_offset if o["coverage"] >= min_coverage and o["median_abs_dev_bps"] is not None]
    if not covered:
        best_by_coverage = max(per_offset, key=lambda o: o["coverage"])
        return {
            "verdict": VERDICT_INCONCLUSIVE,
            "reason": (
                f"no offset in {list(offsets_seconds)} reached {min_coverage:.0%} coverage "
                f"(best: offset={best_by_coverage['offset_seconds']}s "
                f"coverage={best_by_coverage['coverage']:.1%}) -- too little overlap to judge"
            ),
            "n_lse_rows": n_lse,
            "n_kraken_rows": len(kraken_trades),
            "per_offset": per_offset,
            "best_offset": best_by_coverage["offset_seconds"],
        }

    best = min(covered, key=lambda o: o["median_abs_dev_bps"])
    verdict = VERDICT_MATCH if best["median_abs_dev_bps"] < match_threshold_bps else VERDICT_NO_MATCH
    reason = (
        f"offset={best['offset_seconds']}s coverage={best['coverage']:.1%} "
        f"median|delta|={best['median_abs_dev_bps']:.2f}bps "
        f"max|delta|={best['max_abs_dev_bps']:.2f}bps vs threshold {match_threshold_bps:.1f}bps"
    )
    return {
        "verdict": verdict,
        "reason": reason,
        "n_lse_rows": n_lse,
        "n_kraken_rows": len(kraken_trades),
        "per_offset": per_offset,
        "best_offset": best["offset_seconds"],
        "median_abs_dev_bps": best["median_abs_dev_bps"],
        "max_abs_dev_bps": best["max_abs_dev_bps"],
        "coverage": best["coverage"],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", required=True, help="e.g. BTC-USD")
    parser.add_argument("--date", required=True, help="UTC date, e.g. 2026-09-15")
    parser.add_argument("--venue", default="lse", help="the ResearchCache venue tag LSE bars were written under")
    parser.add_argument("--lse-cache-root", default=str(DEFAULT_CACHE_ROOT))
    parser.add_argument(
        "--kraken-parquet", nargs="+", required=True,
        help="one or more Parquet file paths (globs expanded) of our own recorded Kraken trades for the same day",
    )
    parser.add_argument("--match-threshold-bps", type=float, default=MATCH_THRESHOLD_BPS)
    parser.add_argument("--min-coverage", type=float, default=MIN_COVERAGE)
    return parser


def main(argv: "Optional[Sequence[str]]" = None) -> int:
    args = _parser().parse_args(argv)
    date = pd.Timestamp(args.date, tz="UTC") if pd.Timestamp(args.date).tzinfo is None else pd.Timestamp(args.date)

    paths: "List[Path]" = []
    for pattern in args.kraken_parquet:
        matches = sorted(Path(p) for p in glob.glob(pattern))
        paths.extend(matches if matches else [Path(pattern)])
    missing = [p for p in paths if not p.is_file()]
    if missing:
        print(f"refusing: Kraken parquet path(s) not found: {missing}", file=sys.stderr)
        return 2

    cache = ResearchCache(source=args.venue, root=Path(args.lse_cache_root))
    lse_bars = load_lse_bars(cache, args.venue, args.symbol, date)
    kraken_trades = load_kraken_trades(paths)

    result = compare_lse_to_kraken(
        lse_bars, kraken_trades,
        match_threshold_bps=args.match_threshold_bps, min_coverage=args.min_coverage,
    )
    print(f"C23 venue check: {args.symbol} {date.date()} -- {result['verdict']}")
    print(f"  {result['reason']}")
    print(f"  LSE rows: {result['n_lse_rows']}  Kraken trades: {result['n_kraken_rows']}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
