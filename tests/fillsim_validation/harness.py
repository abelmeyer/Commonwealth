"""Measurement harness for the Phase 2 fill-simulator acceptance (SPEC §6).

The experiment
--------------
Every row in ``fixtures/real/trades__*.parquet`` is a fill that really
happened: some taker sent a marketable order and the venue told us the price
and size it got. That makes each recorded trade a ready-made counterfactual
for the simulator — we do not have to invent a hypothetical order, we replay
the one the market already ran.

For each recorded marketable order we:

1. reconstruct the book knowable **strictly before** the order was known to us
   (``costs.book.book_state`` at ``known_ts - 1ns``; see ``DECISION_OFFSET``),
2. ask ``costs.taker.simulate_taker_fill`` for the same side and the same
   size,
3. compare the simulator's VWAP and filled size against what the venue
   actually delivered.

The unit is the SWEEP, not the print
------------------------------------
A venue prints one trade row per *maker order consumed*, so a single
marketable order that eats three resting orders prints three rows. Scoring
each row separately would compare the 2nd and 3rd prints — which by
construction executed at worse prices — against a fresh top of book, and the
simulator would look optimistic for a reason that is pure bookkeeping.

Rows are therefore grouped into sweeps on ``(event_ts, side)``: the venue
stamps every fill of one aggressing order with that order's exchange
timestamp. On ``fixtures/real/`` this is exact — ``known_ts`` is identical
within every such group (max spread 0.0000 s), so the grouping never merges
messages that arrived at different times. Two genuinely distinct aggressors
sharing an ``event_ts`` would be merged into one larger order; that merge is
conservative for this test (it asks the simulator for MORE size than any one
order needed, which can only expose depth shortfalls, not hide them).

Sign convention — positive means DANGEROUS
------------------------------------------
``optimism_bps`` is signed so that **positive = the simulator did better than
reality**, which is the direction that flatters every backtest:

    optimism_bps = side_sign * (actual_vwap - sim_vwap) / actual_vwap * 1e4

with ``side_sign`` +1 for a taker buy and −1 for a taker sell. A buy simulated
cheaper than it really traded, or a sell simulated dearer, both come out
positive. Negative means the simulator was pessimistic — the safe direction.

The denominator is the **actual** VWAP, not the reconstructed mid. That is
deliberate: the mid is a *model output* here (it comes from the same
reconstruction under test) and on this fixture it is frequently crossed, so
normalising by it would let a corrupt book quietly rescale the very error we
are trying to measure. The realised trade price is an observed fact and
cannot.

``fill_shortfall`` is ``unfilled_size / requested_size``. The venue filled the
whole sweep by construction, so any shortfall means the reconstructed book
showed LESS displayed depth than actually existed — the conservative
direction, but also a warning that the price comparison for that sweep is
computed over the best slice of the order only (``simulate_taker_fill``
documents exactly this: slippage on a partial fill is a lower bound).

Book health is reported, never repaired
---------------------------------------
``book_state`` can return a *crossed* book (best bid above best ask) from a
recorded delta stream whose level removals are incomplete. Where that happens
the simulator is being asked to walk a ladder that never existed, and the
resulting comparison measures the data pipeline rather than the fill model.
The harness classifies each sweep as clean (two-sided and uncrossed) or not,
and reports both populations SEPARATELY. It never drops the crossed
population silently and it never "fixes" a book — repairing the
reconstruction would be editing the subject under test.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import book_state
from costs.taker import simulate_taker_fill

#: Reconstruct at ``known_ts - 1ns``: the simulator may see everything that
#: arrived before the order, and nothing that arrived with or after it. Using
#: ``known_ts`` itself would admit book updates stamped in the same nanosecond
#: as the print — on a real feed those can be the venue reporting the very
#: consumption we are trying to predict, which is lookahead. The strict-prior
#: choice is the conservative one; ``test_book_health`` measures how much the
#: headline depends on it (answer: almost nothing).
DECISION_OFFSET = pd.Timedelta("1ns")

#: Two recorded rows more than this far apart are separated by a recorder
#: outage, not by a quiet market. ``fixtures/real/`` contains a ~50.6 h gap
#: (D-099, the store swap) plus two ~48 min gaps; reconstructing across one
#: would carry a two-day-stale book into a live comparison. 120 s sits an
#: order of magnitude above the largest organic inter-update gap on this
#: fixture and two orders below the smallest genuine outage.
SEGMENT_MAX_GAP = pd.Timedelta("120s")

#: How stale the freshest book update may be at the moment of decision. This,
#: not where the frame happens to end, is the real requirement: a sweep is
#: scoreable when the book we hand the simulator was recently true. On
#: ``fixtures/real/`` the organic trade-to-last-book-update gap is ~0.05 s at
#: the median and under 8 s at its worst, so this bound discards nothing
#: organic — it exists to stop a pre-outage book being walked by a
#: post-outage order.
MAX_BOOK_STALENESS = pd.Timedelta("120s")

#: A symbol is VALIDATABLE only if a majority of its recorded orders can be
#: scored against a coherent book. Below that the "measurement" is a handful
#: of survivors of an unmodelled selection, and reporting a median over them
#: would be exactly the averaging-away the charter forbids.
MIN_CLEAN_FRACTION = 0.50
#: ...and only if there are enough of them for a median to mean anything.
MIN_CLEAN_SWEEPS = 100

VERDICT_VALIDATED = "VALIDATED"
VERDICT_NOT_VALIDATABLE = "NOT VALIDATABLE"

BUY = "buy"
SELL = "sell"


class FillLike:
    """Structural type returned by a simulator: see ``costs.taker.TakerFill``.

    Declared for documentation only — the harness duck-types, which is what
    lets ``test_harness_selftest`` swap in a deliberately biased stand-in and
    prove this module can actually detect bias.
    """

    vwap: Optional[float]
    filled_size: float
    unfilled_size: float
    levels_walked: int
    slippage_bps: Optional[float]


Simulator = Callable[..., FillLike]


def coverage_segments(
    book_df: pd.DataFrame, *, max_gap: pd.Timedelta = SEGMENT_MAX_GAP
) -> List[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Maximal spans of ``book_df`` with no recording gap wider than ``max_gap``."""
    if book_df.empty:
        return []
    ts = pd.Series(sorted(book_df[S.KNOWN_TS].unique()))
    groups = (ts.diff() > max_gap).cumsum()
    return [(g.iloc[0], g.iloc[-1]) for _, g in ts.groupby(groups)]


def build_sweeps(trades_df: pd.DataFrame) -> pd.DataFrame:
    """Collapse recorded prints into the marketable orders that caused them.

    Returns one row per ``(event_ts, side)`` with the order's total size, its
    realised VWAP, the number of prints it generated and the number of
    distinct prices it touched (``n_prices > 1`` means the order genuinely
    walked the book — the only rows that test the multi-level walk).
    """
    if trades_df.empty:
        return pd.DataFrame(
            columns=["event_ts", "side", "known_ts", "qty", "notional",
                     "actual_vwap", "n_prints", "n_prices"]
        )
    work = trades_df.copy()
    work["_notional"] = work[S.PRICE] * work[S.SIZE]
    grouped = work.groupby([S.EVENT_TS, S.SIDE], as_index=False).agg(
        known_ts=(S.KNOWN_TS, "min"),
        qty=(S.SIZE, "sum"),
        notional=("_notional", "sum"),
        n_prints=(S.PRICE, "size"),
        n_prices=(S.PRICE, "nunique"),
    )
    grouped["actual_vwap"] = grouped["notional"] / grouped["qty"]
    return grouped.sort_values("known_ts", kind="stable").reset_index(drop=True)


def side_sign(side: str) -> float:
    """+1 for a taker buy, −1 for a taker sell (see module docstring)."""
    if side == BUY:
        return 1.0
    if side == SELL:
        return -1.0
    raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")


def measure(
    book_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    *,
    simulate: Optional[Simulator] = None,
    decision_offset: pd.Timedelta = DECISION_OFFSET,
    max_gap: pd.Timedelta = SEGMENT_MAX_GAP,
    max_staleness: pd.Timedelta = MAX_BOOK_STALENESS,
) -> pd.DataFrame:
    """Score every recorded marketable order the book can speak to.

    A sweep is scored when the freshest book update at or before its decision
    time is within ``max_staleness`` and sits in the same gap-free coverage
    segment. Sweeps that fail that test are ABSENT — there is no book to
    compare them against, and inventing one by reaching across a recorder
    outage is precisely the flattery this track exists to detect. Sweeps whose
    reconstruction is merely one-sided or crossed are PRESENT and flagged,
    never dropped.

    ``simulate`` defaults to the real ``costs.taker.simulate_taker_fill``. It
    is injectable ONLY so the self-test can plant a known bias and confirm
    this harness reports it; nothing here ever writes to the model.
    """
    sim = simulate_taker_fill if simulate is None else simulate
    book_df = book_df.sort_values(S.KNOWN_TS, kind="stable")

    rows: List[dict] = []
    for start, end in coverage_segments(book_df, max_gap=max_gap):
        # Slicing to the segment is equivalent to passing the whole frame:
        # book_state restarts at the latest visible snapshot, and every
        # segment on this fixture either opens with one or opens the frame.
        # It is done for speed only, and the equivalence is asserted in
        # test_book_health.py rather than assumed here.
        seg_book = book_df[(book_df[S.KNOWN_TS] >= start) & (book_df[S.KNOWN_TS] <= end)]
        # Kept as a tz-aware pandas Series: .to_numpy() on a tz-aware column
        # yields naive/object values and would compare wrong.
        seg_ticks = seg_book[S.KNOWN_TS].reset_index(drop=True)
        seg_trades = trades_df[
            (trades_df[S.KNOWN_TS] > start) & (trades_df[S.KNOWN_TS] <= end + max_staleness)
        ]
        for sweep in build_sweeps(seg_trades).itertuples(index=False):
            decision_ts = sweep.known_ts - decision_offset
            # How old is the freshest thing the simulator can see?
            prior = int(seg_ticks.searchsorted(decision_ts, side="right")) - 1
            if prior < 0:
                continue
            staleness = decision_ts - seg_ticks.iloc[prior]
            if staleness > max_staleness:
                continue
            state = book_state(seg_book, decision_ts, validate=False)
            fill = sim(
                seg_book,
                side=sweep.side,
                size=sweep.qty,
                decision_ts=decision_ts,
                validate=False,
            )
            sign = side_sign(sweep.side)
            best_bid, best_ask = state.best_bid, state.best_ask
            two_sided = best_bid is not None and best_ask is not None
            optimism = (
                sign * (sweep.actual_vwap - fill.vwap) / sweep.actual_vwap * 1e4
                if fill.vwap is not None
                else np.nan
            )
            rows.append(
                {
                    "known_ts": sweep.known_ts,
                    "book_staleness_s": staleness.total_seconds(),
                    "side": sweep.side,
                    "qty": sweep.qty,
                    "notional_usd": sweep.notional,
                    "n_prints": sweep.n_prints,
                    "n_prices": sweep.n_prices,
                    "actual_vwap": sweep.actual_vwap,
                    "sim_vwap": fill.vwap,
                    "best_bid": best_bid,
                    "best_ask": best_ask,
                    "mid": state.mid,
                    "n_bid_levels": len(state.bids),
                    "n_ask_levels": len(state.asks),
                    "two_sided": two_sided,
                    # A book whose best bid is at or above its best ask never
                    # existed on the venue; a walk down it is fiction.
                    "clean_book": bool(two_sided and best_ask > best_bid),
                    # Did the venue trade at a price the reconstruction says
                    # was unavailable? The sharpest single health check.
                    "trade_inside_touch": bool(
                        two_sided
                        and best_bid - 1e-9 <= sweep.actual_vwap <= best_ask + 1e-9
                    ),
                    "levels_walked": fill.levels_walked,
                    "filled": fill.filled_size,
                    "fill_shortfall": fill.unfilled_size / sweep.qty,
                    "sim_slippage_bps": fill.slippage_bps,
                    "actual_slippage_bps": (
                        sign * (sweep.actual_vwap - state.mid) / state.mid * 1e4
                        if state.mid is not None
                        else np.nan
                    ),
                    "optimism_bps": optimism,
                }
            )
    return pd.DataFrame(rows)


def recency_capped_touch(
    book_df: pd.DataFrame, asof: pd.Timestamp, *, depth: int = 3
) -> Tuple[Optional[float], Optional[float]]:
    """DIAGNOSTIC ONLY — not a proposed reconstruction, not a repair.

    Exists to answer one question: *why* does ``book_state`` return a crossed
    book on this fixture? The hypothesis it tests is that the recorded feed is
    depth-capped (every snapshot in ``fixtures/real/`` carries exactly 3 bids
    and 3 asks, i.e. the recorder ran with ``book_max_depth=3``) and that
    level *removals* for prices leaving that top-N window are largely absent
    from the stream. If so, a price-keyed last-write-wins reconstruction — the
    textbook one, which is what ``book_state`` correctly implements — must
    accumulate every price ever quoted and hand back the stale extremes as
    "best" bid and ask.

    This function reconstructs identically but then keeps only the ``depth``
    most recently *updated* live levels per side. If that restores a coherent
    book containing the trades that actually printed, the hypothesis holds and
    the defect is in the recorded stream (``cornucopia/``), not in
    ``costs.book``. Reporting that distinction is this track's job; fixing it
    belongs to whoever owns the recorder.
    """
    visible = book_df[book_df[S.KNOWN_TS] <= asof]
    if visible.empty:
        return None, None
    snapshots = visible[visible[S.IS_SNAPSHOT]]
    if not snapshots.empty:
        visible = visible[visible[S.KNOWN_TS] >= snapshots[S.KNOWN_TS].max()]
    ordered = visible.sort_values(S.KNOWN_TS, kind="stable")
    last = ordered.groupby([S.SIDE, S.PRICE], as_index=False, sort=False).last()
    live = last[last[S.SIZE] > 0]

    touches = []
    for side, best in (("bid", "max"), ("ask", "min")):
        recent = live[live[S.SIDE] == side].sort_values(S.KNOWN_TS, kind="stable").tail(depth)
        touches.append(getattr(recent[S.PRICE], best)() if len(recent) else None)
    return touches[0], touches[1]


@dataclass(frozen=True)
class SymbolReport:
    """Per-symbol verdict. Every field is a measurement, none is a target."""

    symbol: str
    n_sweeps: int
    n_two_sided: int
    n_clean: int
    clean_fraction: float
    trade_inside_touch_pct: float
    verdict: str
    # --- the composite as a backtest actually consumes it (every two-sided
    #     reconstruction, crossed or not — no filtering) ---
    shipped_median_optimism_bps: float
    shipped_mean_optimism_bps: float
    shipped_pct_optimistic: float
    # --- the fill model alone, scored only where the book is coherent ---
    clean_median_optimism_bps: float
    clean_mean_optimism_bps: float
    clean_max_optimism_bps: float
    clean_pct_optimistic: float
    # --- scope of what was actually exercised ---
    clean_full_fill_pct: float
    clean_max_levels_walked: int
    clean_n_multi_price: int
    clean_median_notional_usd: float
    clean_p95_notional_usd: float
    clean_median_staleness_s: float

    def as_dict(self) -> dict:
        return asdict(self)


def _pct(series: pd.Series, predicate: pd.Series) -> float:
    return float(100.0 * predicate.mean()) if len(series) else float("nan")


def summarize(symbol: str, measured: pd.DataFrame) -> SymbolReport:
    """Reduce ``measure`` output to one per-symbol verdict.

    The verdict turns on whether a MAJORITY of the symbol's recorded orders
    can be scored against a coherent book. A symbol that fails is reported
    NOT VALIDATABLE with its numbers still shown — the charter's instruction
    is to say so, not to average it away, and hiding the numbers would be its
    own kind of averaging.
    """
    nan = float("nan")
    if measured.empty:
        return SymbolReport(
            symbol=symbol, n_sweeps=0, n_two_sided=0, n_clean=0, clean_fraction=nan,
            trade_inside_touch_pct=nan, verdict=VERDICT_NOT_VALIDATABLE,
            shipped_median_optimism_bps=nan, shipped_mean_optimism_bps=nan,
            shipped_pct_optimistic=nan, clean_median_optimism_bps=nan,
            clean_mean_optimism_bps=nan, clean_max_optimism_bps=nan,
            clean_pct_optimistic=nan, clean_full_fill_pct=nan,
            clean_max_levels_walked=0, clean_n_multi_price=0,
            clean_median_notional_usd=nan, clean_p95_notional_usd=nan,
            clean_median_staleness_s=nan,
        )

    two_sided = measured[measured["two_sided"]]
    clean = measured[measured["clean_book"]]
    n_sweeps = len(measured)
    clean_fraction = len(clean) / n_sweeps

    verdict = (
        VERDICT_VALIDATED
        if clean_fraction >= MIN_CLEAN_FRACTION and len(clean) >= MIN_CLEAN_SWEEPS
        else VERDICT_NOT_VALIDATABLE
    )

    shipped_opt = two_sided["optimism_bps"].dropna()
    clean_opt = clean["optimism_bps"].dropna()
    # 1e-9 bps is far below one tick on any symbol here: it separates "exactly
    # right" from "optimistic" without letting float noise count as bias.
    tol = 1e-9

    return SymbolReport(
        symbol=symbol,
        n_sweeps=n_sweeps,
        n_two_sided=len(two_sided),
        n_clean=len(clean),
        clean_fraction=clean_fraction,
        trade_inside_touch_pct=_pct(two_sided, two_sided["trade_inside_touch"]),
        verdict=verdict,
        shipped_median_optimism_bps=float(shipped_opt.median()) if len(shipped_opt) else nan,
        shipped_mean_optimism_bps=float(shipped_opt.mean()) if len(shipped_opt) else nan,
        shipped_pct_optimistic=float(100.0 * (shipped_opt > tol).mean()) if len(shipped_opt) else nan,
        clean_median_optimism_bps=float(clean_opt.median()) if len(clean_opt) else nan,
        clean_mean_optimism_bps=float(clean_opt.mean()) if len(clean_opt) else nan,
        clean_max_optimism_bps=float(clean_opt.max()) if len(clean_opt) else nan,
        clean_pct_optimistic=float(100.0 * (clean_opt > tol).mean()) if len(clean_opt) else nan,
        clean_full_fill_pct=(
            float(100.0 * (clean["fill_shortfall"] <= 1e-9).mean()) if len(clean) else nan
        ),
        clean_max_levels_walked=int(clean["levels_walked"].max()) if len(clean) else 0,
        clean_n_multi_price=int((clean["n_prices"] > 1).sum()) if len(clean) else 0,
        clean_median_notional_usd=float(clean["notional_usd"].median()) if len(clean) else nan,
        clean_p95_notional_usd=float(clean["notional_usd"].quantile(0.95)) if len(clean) else nan,
        clean_median_staleness_s=(
            float(clean["book_staleness_s"].median()) if len(clean) else nan
        ),
    )


def format_report(reports: Sequence[SymbolReport]) -> str:
    """Render the per-symbol table that goes in REPORT.md and the PR body."""
    lines = [
        "| symbol | verdict | sweeps | clean | clean % | trade inside touch % | "
        "AS-SHIPPED median optimism (bps) | AS-SHIPPED mean | AS-SHIPPED % optimistic | "
        "CLEAN median | CLEAN max | CLEAN % optimistic |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        lines.append(
            f"| {r.symbol} | **{r.verdict}** | {r.n_sweeps} | {r.n_clean} | "
            f"{r.clean_fraction * 100:.1f}% | {r.trade_inside_touch_pct:.1f}% | "
            f"{r.shipped_median_optimism_bps:+.3f} | {r.shipped_mean_optimism_bps:+.3f} | "
            f"{r.shipped_pct_optimistic:.1f}% | {r.clean_median_optimism_bps:+.4f} | "
            f"{r.clean_max_optimism_bps:+.4f} | {r.clean_pct_optimistic:.1f}% |"
        )
    return "\n".join(lines)


def run_all() -> List[SymbolReport]:
    """Measure every symbol in ``fixtures/real/``. Requires pyarrow."""
    from costs.calibrate_io import SYMBOLS, load_recorded_frames

    reports = []
    for symbol in SYMBOLS:
        book_df, trades_df = load_recorded_frames(symbol)
        reports.append(summarize(symbol, measure(book_df, trades_df)))
    return reports


if __name__ == "__main__":  # pragma: no cover - reproduction entry point
    import json

    results = run_all()
    print(format_report(results))
    print()
    for report in results:
        print(json.dumps(report.as_dict(), default=float))
