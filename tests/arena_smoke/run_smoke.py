"""Run the T-0002 -> Arena -> costs rehearsal over the whole fixture and print it.

    python tests/arena_smoke/run_smoke.py            # all three symbols
    python tests/arena_smoke/run_smoke.py SOL-USD    # one

Read-only: no registration, no MLflow, no store writes. See
``tests/arena_smoke/harness.py`` for what each counterfactual proves and for
the standing caveat about looking at a slate hypothesis' P&L before
registration.

Not a pytest module (it takes minutes over the full fixture); the fast,
windowed version of the same checks is ``test_t0002_arena_smoke.py``.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from arena.fills import QueueFillModel  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tests.arena_smoke import harness as H  # noqa: E402

SHIFTS = ["1s", "10s", "60s", "300s"]
DELAYS = ["10s", "60s"]


def _fmt(x) -> str:
    if isinstance(x, float):
        if np.isnan(x):
            return "nan"
        return f"{x:,.4f}" if abs(x) < 1000 else f"{x:,.2f}"
    return str(x)


def report(symbol: str) -> None:
    print("=" * 78)
    print(f"SYMBOL {symbol}")
    print("=" * 78)

    t0 = time.time()
    events, frames = H.build_stream(symbol)
    known_ts = np.array([e.known_ts.value for e in events], dtype="datetime64[ns]")
    trades = frames[S.CHANNEL_TRADES]
    book = frames[S.CHANNEL_BOOK]
    print(
        f"stream: {len(events):,} events "
        f"({len(book):,} book_l2 + {len(trades):,} trades) "
        f"built in {time.time() - t0:.1f}s"
    )
    print(f"window: {events[0].known_ts} -> {events[-1].known_ts}")
    span = events[-1].known_ts - events[0].known_ts
    print(f"span:   {span}")

    # ---- the live run -----------------------------------------------------
    t0 = time.time()
    live, rec = H.run_live(events, symbol)
    print(f"live run: {time.time() - t0:.1f}s")
    tape = H.tape_of(rec.decisions)

    live_zero = H.run_tape(events, symbol, tape, zero_cost=True)

    # The tape must reproduce the live strategy exactly, or every
    # counterfactual below is measuring the wrong thing.
    replay = H.run_tape(events, symbol, tape)
    identical = (
        replay.ending_equity == live.ending_equity
        and replay.submitted_orders == live.submitted_orders
        and replay.trade_log[["known_ts", "side", "size", "price"]].equals(
            live.trade_log[["known_ts", "side", "size", "price"]]
        )
    )
    print(f"tape replay reproduces the live run exactly: {identical}")

    rows = [
        H.run_metrics("live (real costs)", live, len(events)),
        H.run_metrics("live tape @ zero cost", live_zero, len(events)),
    ]

    # ---- counterfactuals --------------------------------------------------
    rows.append(
        H.run_metrics(
            "inverted tape (real costs)",
            H.run_tape(events, symbol, H.invert_tape(tape)),
            len(events),
        )
    )
    rows.append(
        H.run_metrics(
            "inverted tape @ zero cost",
            H.run_tape(events, symbol, H.invert_tape(tape), zero_cost=True),
            len(events),
        )
    )
    rows.append(
        H.run_metrics("empty tape (real costs)", H.run_tape(events, symbol, {}), len(events))
    )

    for s in SHIFTS:
        shifted = H.shift_tape(rec.decisions, known_ts, pd.Timedelta(s))
        rows.append(
            H.run_metrics(
                f"LOOKAHEAD +{s} @ zero cost",
                H.run_tape(events, symbol, shifted, zero_cost=True),
                len(events),
            )
        )
        rows.append(
            H.run_metrics(
                f"LOOKAHEAD +{s} (real costs)",
                H.run_tape(events, symbol, shifted),
                len(events),
            )
        )
    for s in DELAYS:
        delayed = H.shift_tape(rec.decisions, known_ts, -pd.Timedelta(s))
        rows.append(
            H.run_metrics(
                f"delayed -{s} @ zero cost",
                H.run_tape(events, symbol, delayed, zero_cost=True),
                len(events),
            )
        )

    # ---- queue fill model (the conservative bound) ------------------------
    rows.append(
        H.run_metrics(
            "live tape, QueueFillModel",
            H.run_tape(events, symbol, tape, fill_model=QueueFillModel()),
            len(events),
        )
    )

    # ---- perfect foresight: is the engine connected to direction at all? --
    prices = H.event_reference_prices(events, symbol)
    oracle = H.run_targets(events, symbol, H.oracle_targets(rec.decisions, prices), zero_cost=True)
    anti = H.run_targets(
        events, symbol, H.oracle_targets(rec.decisions, prices, sign=-1.0), zero_cost=True
    )
    oracle_cost = H.run_targets(events, symbol, H.oracle_targets(rec.decisions, prices))
    rows.append(H.run_metrics("ORACLE (foresight) @ zero cost", oracle, len(events)))
    rows.append(H.run_metrics("ANTI-ORACLE @ zero cost", anti, len(events)))
    rows.append(H.run_metrics("ORACLE (foresight), real costs", oracle_cost, len(events)))

    df = H.summarize(rows)
    cols = [
        "label",
        "n_orders",
        "n_fills",
        "fill_rate",
        "pnl_usd",
        "cost_usd",
        "total_notional",
        "turnover",
        "mean_bps_expected",
        "max_drawdown_usd",
        "sharpe_1min_annualized",
    ]
    with pd.option_context("display.width", 220, "display.max_columns", 50):
        print()
        print(df[cols].to_string(index=False, float_format=lambda v: f"{v:,.4f}"))

    # ---- exposure ---------------------------------------------------------
    pos = H._position_series(live.trade_log)
    print()
    print(
        f"exposure: min {pos.min():+.1f} max {pos.max():+.1f} units; "
        f"distinct levels {sorted(set(pos.round(6).tolist()))}"
    )
    print(f"sides: {live.trade_log['side'].value_counts().to_dict()}")

    # ---- cost accounting --------------------------------------------------
    a = live.ending_equity
    b = live_zero.ending_equity
    print()
    print(
        f"cost check: zero-cost ending equity {b:,.4f} - real {a:,.4f} = {b - a:,.6f}; "
        f"sum(cost_usd) = {live.trade_log['cost_usd'].sum():,.6f}"
    )

    # ---- error bar on the gross number ------------------------------------
    legs = H.interval_pnl(live_zero)
    if len(legs) > 2:
        t = legs.mean() / (legs.std(ddof=1) / np.sqrt(len(legs)))
        print(
            f"gross P&L error bar: {len(legs)} legs, mean {legs.mean():+.6f} USD/leg, "
            f"sd {legs.std(ddof=1):.6f}, t = {t:+.3f}"
        )
    gross = live_zero.ending_equity - live_zero.starting_cash
    if live.total_notional:
        print(
            f"gross edge {gross / live.total_notional * 1e4:+.3f} bps of traded notional "
            f"vs modelled cost {live.trade_log['bps_expected'].mean():.3f} bps per leg"
        )
    oracle_gross = oracle.ending_equity - oracle.starting_cash
    dp = np.abs(np.diff(prices[[d.index for d in rec.decisions]]))
    print(
        f"oracle bound: sum|dref| over the live run's own trade times = {np.nansum(dp):,.4f} USD/unit; "
        f"oracle gross = {oracle_gross:,.4f} (must match); live captures "
        f"{gross / oracle_gross * 100 if oracle_gross else float('nan'):.1f}% of it"
    )

    # ---- recorder gaps: how much of the result is blackout P&L? -----------
    gaps = H.event_gaps(events)
    covered, span2 = H.recorded_coverage(events)
    print()
    print(
        f"recorder gaps: {len(gaps)} intervals > {H.GAP_THRESHOLD}; "
        f"actually recorded {covered.total_seconds()/3600:.2f}h of "
        f"{span2.total_seconds()/3600:.2f}h wall clock "
        f"({covered / span2 * 100:.1f}%)"
    )
    if gaps:
        worst = max(gaps, key=lambda g: g[1] - g[0])
        print(f"  largest outage {worst[1] - worst[0]} ({worst[0]} -> {worst[1]})")
    total, gap_pnl, clean_pnl, n_gap, n_legs = H.gap_attribution(live_zero, gaps)
    share = gap_pnl / total * 100 if total else float("nan")
    print(
        f"  gross P&L attribution: {n_gap} of {n_legs} legs cross an outage and carry "
        f"{gap_pnl:+,.4f} of {total:+,.4f} ({share:.1f}%); "
        f"the other {n_legs - n_gap} legs carry {clean_pnl:+,.4f}"
    )

    # ---- two-timestamp: independent recomputation -------------------------
    hand = H.recompute_decisions_from_frame(trades)
    engine_dec = [(d.known_ts, d.side) for d in rec.decisions]
    same = hand == engine_dec
    print(
        f"two-timestamp: independent known_ts-only recomputation reproduces "
        f"{len(hand)} decisions; identical to engine run: {same}"
    )
    if not same:
        n = min(len(hand), len(engine_dec))
        first_diff = next((i for i in range(n) if hand[i] != engine_dec[i]), n)
        print(f"  first divergence at {first_diff}: hand={hand[first_diff:first_diff+2]} "
              f"engine={engine_dec[first_diff:first_diff+2]}")

    lat = (trades[S.KNOWN_TS] - trades[S.EVENT_TS]).dt.total_seconds()
    print(
        f"  feed latency known_ts-event_ts: median {lat.median():.4f}s "
        f"p99 {lat.quantile(0.99):.4f}s max {lat.max():.4f}s"
    )


def main(argv: list[str]) -> int:
    symbols = argv[1:] or list(H.SMOKE_SYMBOLS)
    if not H.FIXTURE_DIR.exists():
        print(f"fixtures/real/ not present at {H.FIXTURE_DIR} — nothing to run")
        return 1
    for sym in symbols:
        report(sym)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
