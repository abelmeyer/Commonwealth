"""Per-run Arena outputs (SPEC §6): equity curve, per-trade log, turnover."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from arena.orders import Fill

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

    @classmethod
    def build(
        cls,
        equity_curve: list[tuple[pd.Timestamp, float]],
        fills: list[Fill],
        starting_cash: float,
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
        )
