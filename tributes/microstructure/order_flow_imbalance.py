"""H2 — order-flow imbalance, Cont–Kukanov–Stoikov (RULES §4, D1).

Registered mechanism, verbatim: "Mechanical price impact of net aggressive
flow." Predicted sign, verbatim: "OFI positively predicts short-horizon
returns."

The observable is signed aggressive (taker) flow: each trade print carries
the taker side, so net aggressive flow over a trailing window is the sum of
signed trade sizes, normalized by gross volume to land in [-1, +1]. The
registered mechanism names *net aggressive flow* as the driver, so the
trade-print form is the direct implementation; Cont–Kukanov–Stoikov's
best-quote-delta variant of OFI is a refinement the slate did not register,
and swapping it in would be "improving" the hypothesis (flagged in the PR).

Positive imbalance predicts positive short-horizon returns, so the strategy
trades WITH the net flow: buy when buyers are lifting, sell when sellers are
hitting, silent when flow is balanced.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Iterable, Optional

from arena.engine import EventContext
from arena.orders import Order, Side
from cornucopia.recorder import schemas as S


class OrderFlowImbalanceStrategy:
    """Trade in the direction of net aggressive flow when it is one-sided.

    Maintains the last ``window`` trade prints for ``asset``. OFI is the sum
    of signed sizes (+size for a buy-side taker, -size for sell) divided by
    gross volume. |OFI| must exceed ``threshold`` to signal, and the
    strategy re-signals only when its view flips (reference-strategy
    convention, ``arena.strategies``).
    """

    def __init__(
        self,
        asset: str,
        *,
        window: int = 20,
        threshold: float = 0.6,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if window < 1:
            raise ValueError(f"window must be >= 1, got {window!r}")
        if not 0.0 < threshold <= 1.0:
            raise ValueError(f"threshold must be in (0, 1], got {threshold!r}")
        self.asset = asset
        self.window = window
        self.threshold = threshold
        self.size = size
        self.urgency = urgency
        self._signed_sizes: Deque[float] = deque(maxlen=window)
        self._position_side: Optional[Side] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        event = ctx.event
        if event.channel != S.CHANNEL_TRADES or event.symbol != self.asset:
            return None
        trade_side = event.get(S.SIDE)
        trade_size = event.get(S.SIZE)
        if trade_side not in ("buy", "sell") or trade_size is None or trade_size <= 0:
            return None
        signed = float(trade_size) if trade_side == "buy" else -float(trade_size)
        self._signed_sizes.append(signed)
        if len(self._signed_sizes) < self.window:
            return None

        gross = sum(abs(x) for x in self._signed_sizes)
        if gross == 0:
            return None
        ofi = sum(self._signed_sizes) / gross

        if ofi > self.threshold:
            desired = Side.BUY
        elif ofi < -self.threshold:
            desired = Side.SELL
        else:
            return None

        if desired == self._position_side:
            return None
        self._position_side = desired
        return [
            Order(
                asset=self.asset,
                side=desired,
                size=self.size,
                known_ts=ctx.known_ts,
                urgency=self.urgency,
            )
        ]
