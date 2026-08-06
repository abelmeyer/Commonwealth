"""Portfolio and position ledger (SPEC §6, Track G).

Positions are tracked per asset as a running weighted-average entry price;
realized P&L crystallizes on any fill that reduces or flips |position|.
Unrealized P&L / equity are computed against externally supplied mark
prices (the Engine's ``MidPriceTracker`` state) — the ledger itself never
looks up a price on its own, it only ever sees what it is handed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from arena.orders import Fill


@dataclass
class Position:
    """One asset's open position: signed quantity + weighted-average entry."""

    asset: str
    qty: float = 0.0  # signed: + long, - short
    avg_price: float = 0.0  # weighted-average entry price of the open qty
    realized_pnl: float = 0.0

    def market_value(self, mark_price: float) -> float:
        return self.qty * mark_price

    def unrealized_pnl(self, mark_price: float) -> float:
        return self.qty * (mark_price - self.avg_price) if self.qty else 0.0


class Portfolio:
    """Cash + per-asset positions ledger, updated fill-by-fill."""

    def __init__(self, starting_cash: float) -> None:
        if starting_cash < 0:
            raise ValueError(f"starting_cash must be >= 0, got {starting_cash!r}")
        self.starting_cash = float(starting_cash)
        self.cash = float(starting_cash)
        self.positions: dict[str, Position] = {}
        self.realized_pnl_total = 0.0

    def position(self, asset: str) -> Position:
        """Read-only-in-spirit accessor; creates a flat position if unseen."""
        return self.positions.setdefault(asset, Position(asset=asset))

    def apply_fill(self, fill: Fill) -> None:
        """Update cash and the asset's position from one executed fill.

        Cash moves by ``-signed_qty * fill.price``: since ``fill.price``
        already has the cost model's slippage baked in (buys pay up, sells
        receive less — see ``arena.orders.Fill``), that single line is the
        entire cost of the trade. There is no separate cost_usd deduction —
        that field exists purely for cost-attribution reporting.
        """
        pos = self.position(fill.asset)
        signed_qty = fill.side.sign * fill.size
        self.cash -= signed_qty * fill.price

        same_direction = pos.qty == 0 or (pos.qty > 0) == (signed_qty > 0)
        if same_direction:
            new_qty = pos.qty + signed_qty
            pos.avg_price = (
                (pos.avg_price * pos.qty + fill.price * signed_qty) / new_qty
                if new_qty != 0
                else 0.0
            )
            pos.qty = new_qty
            return

        # Reducing, closing, or flipping an existing position.
        closing_qty = min(abs(signed_qty), abs(pos.qty))
        existing_sign = 1 if pos.qty > 0 else -1
        realized = closing_qty * (fill.price - pos.avg_price) * existing_sign
        pos.realized_pnl += realized
        self.realized_pnl_total += realized

        is_flip = abs(signed_qty) > abs(pos.qty)
        pos.qty = pos.qty + signed_qty
        if is_flip:
            # The fill was bigger than the open position: it closed the old
            # position and opened a new one in the fill's own direction.
            pos.avg_price = fill.price
        elif pos.qty == 0:
            pos.avg_price = 0.0
        # else: partial close, remaining qty keeps its original entry price.

    def equity(self, mark_prices: Mapping[str, float]) -> float:
        """Cash + mark-to-market value of every open position.

        ``mark_prices`` must cover every asset with a non-zero position;
        missing marks are treated as 0 contribution (a defensive default,
        not a claim that the position is worthless — callers should ensure
        coverage, e.g. via ``MidPriceTracker.snapshot()``).
        """
        value = self.cash
        for asset, pos in self.positions.items():
            if pos.qty:
                value += pos.market_value(mark_prices.get(asset, 0.0))
        return value
