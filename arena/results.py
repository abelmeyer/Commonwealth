"""Per-run Arena outputs (SPEC §6): equity curve, per-trade log, turnover."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from arena.gaps import GapReport
from arena.orders import ORIGIN_STRATEGY, Fill
from arena.taker import BookWalkReport

_TRADE_LOG_COLUMNS = [
    "known_ts",
    "order_id",
    "asset",
    "side",
    "size",
    "ref_price",
    "price",
    "notional",
    "bps_expected",
    "bps_std",
    "bps_realized",
    "cost_usd",
    # Fill provenance (Track X). Constant/empty under the immediate model;
    # under the queue model these are what make a fill auditable — when the
    # order actually reached the venue, and how much size it had to outlast.
    "order_type",
    "fill_model",
    "arrival_ts",
    "queue_ahead_at_entry",
    "remaining_after",
    # Who asked for the trade (D-122 defect 1). ``strategy`` for everything
    # the strategy submitted; ``gap_flatten``/``gap_reenter`` for the two
    # forced crossings the Engine makes around a recorder blackout. They are
    # in the log because they are real trades that cost real money — but
    # they are labelled because attributing them to the strategy would be a
    # different kind of lie from hiding them.
    "origin",
    # What the recorded L2 book said about this taker fill (D-122 defect 2).
    # ``walk_status`` is present on every market fill once a taker model is
    # attached, INCLUDING the ones that could not be walked, so "this fill
    # was priced off a flat spread constant" is a fact in the log.
    "walk_status",
    "walk_slippage_bps",
    "walk_levels",
    "walk_excess_bps",
]


@dataclass(frozen=True)
class RunResult:
    """Everything one Arena run produces, ready to log to MLflow + the tribute record."""

    equity_curve: pd.DataFrame  # columns: known_ts, equity — one row per event processed
    trade_log: pd.DataFrame  # one row per fill, columns per _TRADE_LOG_COLUMNS
    turnover: float  # total traded notional / mean equity over the run (dimensionless)
    total_notional: float
    starting_cash: float
    ending_equity: float

    # Fill-model accounting (Track X). Under the immediate fill model every
    # order fills, so these are degenerate (unfilled == 0, fill_rate == 1) —
    # which is exactly the fact the queue model exists to stop assuming.
    # ``submitted_orders`` counts orders the strategy handed to the engine;
    # ``filled_orders`` counts those that produced at least one fill, so a
    # partially-filled order counts as filled here and shows its shortfall in
    # ``unfilled_size``.
    fill_model: str = "immediate"
    submitted_orders: int = 0
    filled_orders: int = 0
    unfilled_orders: int = 0
    unfilled_size: float = 0.0

    #: Recorder blackouts in this run and what the gap policy did about them
    #: (D-122 defect 1). Always present — "no gaps" is an assertion, not an
    #: absence — so a consumer never has to guess whether the run was checked.
    gap_report: GapReport = field(default_factory=GapReport)

    #: How much of this run's taker slippage came from walking the recorded
    #: L2 book rather than from the flat spread constant RULES §3 D1 forbids
    #: (D-122 defect 2). ``None`` when no taker model was attached, which is
    #: itself the honest answer: nothing was walked and nothing is claimed.
    book_walk: Optional[BookWalkReport] = None

    @property
    def gap_pnl_excluded_usd(self) -> float:
        """Blackout mark-to-market this run refused to credit. Convenience."""
        return self.gap_report.blind_pnl_excluded_usd

    @property
    def fill_rate(self) -> float:
        """Share of submitted orders that got any fill; 1.0 if none submitted."""
        if not self.submitted_orders:
            return 1.0
        return self.filled_orders / self.submitted_orders

    @classmethod
    def build(
        cls,
        equity_curve: list[tuple[pd.Timestamp, float]],
        fills: list[Fill],
        starting_cash: float,
        *,
        fill_model: str = "immediate",
        submitted_orders: int = 0,
        unfilled_orders: int = 0,
        unfilled_size: float = 0.0,
        gap_report: Optional[GapReport] = None,
        book_walk: Optional[BookWalkReport] = None,
    ) -> "RunResult":
        eq_df = pd.DataFrame(equity_curve, columns=["known_ts", "equity"])

        trade_rows = [
            {
                "known_ts": f.known_ts,
                "order_id": f.order_id,
                "asset": f.asset,
                "side": f.side.value,
                "size": f.size,
                "ref_price": f.ref_price,
                "price": f.price,
                "notional": f.notional,
                "bps_expected": f.bps_expected,
                "bps_std": f.bps_std,
                "bps_realized": f.bps_realized,
                "cost_usd": f.cost_usd,
                "order_type": f.order_type.value,
                "fill_model": f.fill_model,
                "arrival_ts": f.arrival_ts,
                "queue_ahead_at_entry": f.queue_ahead_at_entry,
                "remaining_after": f.remaining_after,
                "origin": f.origin,
                "walk_status": f.walk_status,
                "walk_slippage_bps": f.walk_slippage_bps,
                "walk_levels": f.walk_levels,
                "walk_excess_bps": f.walk_excess_bps,
            }
            for f in fills
        ]
        trade_log = pd.DataFrame(trade_rows, columns=_TRADE_LOG_COLUMNS)

        total_notional = float(sum(f.notional for f in fills))
        ending_equity = float(eq_df["equity"].iloc[-1]) if not eq_df.empty else float(starting_cash)
        mean_equity = float(eq_df["equity"].mean()) if not eq_df.empty else float(starting_cash)
        turnover = total_notional / mean_equity if mean_equity else 0.0

        return cls(
            equity_curve=eq_df,
            trade_log=trade_log,
            turnover=turnover,
            total_notional=total_notional,
            starting_cash=float(starting_cash),
            ending_equity=ending_equity,
            fill_model=fill_model,
            submitted_orders=submitted_orders,
            # Only the strategy's own orders count towards its fill rate. The
            # Engine's forced gap crossings always "fill", and letting them
            # into this ratio would push it above 1.0 and quietly flatter the
            # very metric that exists to stop assuming fills.
            filled_orders=len(
                {f.order_id for f in fills if f.origin == ORIGIN_STRATEGY}
            ),
            unfilled_orders=unfilled_orders,
            unfilled_size=float(unfilled_size),
            gap_report=gap_report if gap_report is not None else GapReport(),
            book_walk=book_walk,
        )
