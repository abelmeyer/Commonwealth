"""H3 — liquidation-cascade reversal (RULES §4, D1).

Registered mechanism, verbatim: "Forced deleveraging is price-insensitive;
liquidity providers demand compensation." Predicted sign, verbatim:
"Post-cascade short-horizon reversal."

A liquidation cascade's observable signature is the mechanism itself:
price-insensitive forced selling (or buying) prints as a burst of heavily
one-sided aggressive volume, far above the trailing norm, that moves price
sharply in its own direction. The strategy detects that signature from
trade prints, then takes the other side — providing the liquidity the
mechanism says is being paid for — and exits after a fixed short holding
period, since the registered edge is the post-cascade reversal, not a
directional view.

Data honesty (flagged per the Round 10 charter): no liquidation *feed* is
recorded — Kraken spot has no forced liquidations — so the cascade is
identified by its trade signature rather than by venue liquidation events.
That is a detection proxy, not a change of hypothesis: the mechanism as
registered is about forced, price-insensitive flow, which is exactly what
the signature measures. Real cascade-rich data (perp venues) awaits the
Phase 4 derivatives connector.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Iterable, Optional, Tuple

import pandas as pd

from arena.engine import EventContext
from arena.orders import Order, Side
from cornucopia.recorder import schemas as S

# One history row: (side, price, size) of a trade print.
_Trade = Tuple[str, float, float]


class LiquidationCascadeReversalStrategy:
    """Fade a detected liquidation cascade; flatten after ``hold``.

    Detection window = the last ``burst_window`` trades, judged against the
    ``baseline_window`` trades before them. A cascade requires, over the
    burst: (a) volume >= ``burst_mult`` x the baseline's per-trade mean
    volume x ``burst_window``; (b) the dominant side carries >=
    ``one_sided_frac`` of burst volume; (c) price displaced by >=
    ``displacement`` (fractional) in the dominant side's direction. All
    three planted together should fire; any alone should not — that is what
    the synthetic tests pin.

    On detection from flat: enter opposite the cascade side, remember the
    entry time, and clear history (re-entry needs a fresh, fully re-filled
    window). While holding: on the first event at or after ``entry + hold``,
    emit the flattening order.
    """

    def __init__(
        self,
        asset: str,
        *,
        baseline_window: int = 50,
        burst_window: int = 10,
        burst_mult: float = 3.0,
        one_sided_frac: float = 0.8,
        displacement: float = 0.005,
        hold: pd.Timedelta = pd.Timedelta(minutes=30),
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if baseline_window < 1:
            raise ValueError(f"baseline_window must be >= 1, got {baseline_window!r}")
        if burst_window < 1:
            raise ValueError(f"burst_window must be >= 1, got {burst_window!r}")
        if burst_mult <= 1.0:
            raise ValueError(f"burst_mult must be > 1, got {burst_mult!r}")
        if not 0.5 < one_sided_frac <= 1.0:
            raise ValueError(f"one_sided_frac must be in (0.5, 1], got {one_sided_frac!r}")
        if displacement <= 0:
            raise ValueError(f"displacement must be > 0, got {displacement!r}")
        if hold <= pd.Timedelta(0):
            raise ValueError(f"hold must be positive, got {hold!r}")
        self.asset = asset
        self.baseline_window = baseline_window
        self.burst_window = burst_window
        self.burst_mult = burst_mult
        self.one_sided_frac = one_sided_frac
        self.displacement = displacement
        self.hold = hold
        self.size = size
        self.urgency = urgency
        self._history: Deque[_Trade] = deque(maxlen=baseline_window + burst_window)
        self._entry_side: Optional[Side] = None
        self._entry_ts: Optional[pd.Timestamp] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        # Exit check runs on every event: the hold expires on the clock, not
        # only when this asset happens to print.
        if self._entry_side is not None:
            if ctx.known_ts >= self._entry_ts + self.hold:
                flatten = Side.SELL if self._entry_side is Side.BUY else Side.BUY
                self._entry_side = None
                self._entry_ts = None
                return [self._order(flatten, ctx)]
            return None

        event = ctx.event
        if event.channel != S.CHANNEL_TRADES or event.symbol != self.asset:
            return None
        trade_side = event.get(S.SIDE)
        price = event.get(S.PRICE)
        trade_size = event.get(S.SIZE)
        if trade_side not in ("buy", "sell") or price is None or trade_size is None:
            return None
        if price <= 0 or trade_size <= 0:
            return None
        self._history.append((trade_side, float(price), float(trade_size)))
        if len(self._history) < self.baseline_window + self.burst_window:
            return None

        cascade_side = self._detect_cascade()
        if cascade_side is None:
            return None

        # Fade the cascade: forced selling -> we buy, and vice versa.
        entry = Side.BUY if cascade_side == "sell" else Side.SELL
        self._entry_side = entry
        self._entry_ts = ctx.known_ts
        self._history.clear()
        return [self._order(entry, ctx)]

    def _detect_cascade(self) -> Optional[str]:
        """The dominant side of a cascade in the burst window, else None."""
        rows = list(self._history)
        baseline = rows[: self.baseline_window]
        burst = rows[self.baseline_window :]

        baseline_mean = sum(s for _, _, s in baseline) / len(baseline)
        burst_volume = sum(s for _, _, s in burst)
        if burst_volume < self.burst_mult * baseline_mean * self.burst_window:
            return None

        buy_volume = sum(s for side, _, s in burst if side == "buy")
        sell_volume = burst_volume - buy_volume
        if buy_volume >= sell_volume:
            dominant, dominant_volume = "buy", buy_volume
        else:
            dominant, dominant_volume = "sell", sell_volume
        if dominant_volume < self.one_sided_frac * burst_volume:
            return None

        ref_price = baseline[-1][1]
        last_price = burst[-1][1]
        disp = (last_price - ref_price) / ref_price
        if dominant == "sell" and disp <= -self.displacement:
            return "sell"
        if dominant == "buy" and disp >= self.displacement:
            return "buy"
        return None

    def _order(self, side: Side, ctx: EventContext) -> Order:
        return Order(
            asset=self.asset,
            side=side,
            size=self.size,
            known_ts=ctx.known_ts,
            urgency=self.urgency,
        )
