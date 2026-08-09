"""H1 — cross-sectional funding carry (RULES §4, D1).

Registered mechanism, verbatim: "Leveraged retail longs pay financing; we
are the counterparty." Predicted sign, verbatim: "Short crowded-funding side
earns carry."

Cross-sectional means the signal is a *ranking*, not a level: at each
funding observation the strategy compares the latest known funding rate
across its universe, shorts the symbol whose longs are paying the most
(the crowded side) and longs the symbol whose funding is lowest, collecting
the funding differential while remaining roughly market-neutral. Nothing
beyond the funding events already delivered through ``EventContext`` is
consulted; there is no data path to a future rate.

Data honesty (flagged per the Round 10 charter): Kraken spot — the only
venue we record (D-036) — has no funding channel, so this strategy has no
real data to run on until the Kraken Derivatives US connector exists
(~Phase 4). It is exercised against synthetic funding frames only.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from arena.engine import EventContext
from arena.orders import Order, Side
from cornucopia.recorder import schemas as S


class FundingCarryStrategy:
    """Short the highest-funding symbol, long the lowest, when the
    cross-sectional funding dispersion is wide enough to matter.

    ``min_universe`` funding rates must be known before any signal (a
    cross-section of one is not a cross-section). ``min_dispersion`` is the
    minimum max-minus-min funding-rate spread (per funding interval, in rate
    units — e.g. 1e-4 = 1 bp) below which the strategy stays silent: with no
    dispersion there is no crowded side to short. The pair re-signals only
    when the (short, long) pair itself changes; the old pair is unwound with
    opposite orders before the new pair is established.
    """

    def __init__(
        self,
        *,
        min_universe: int = 2,
        min_dispersion: float = 1e-4,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if min_universe < 2:
            raise ValueError(f"min_universe must be >= 2, got {min_universe!r}")
        if min_dispersion <= 0:
            raise ValueError(f"min_dispersion must be > 0, got {min_dispersion!r}")
        self.min_universe = min_universe
        self.min_dispersion = min_dispersion
        self.size = size
        self.urgency = urgency
        self._rates: Dict[str, float] = {}
        # (short_symbol, long_symbol) currently held, or None when flat.
        self._pair: Optional[Tuple[str, str]] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        event = ctx.event
        if event.channel != S.CHANNEL_FUNDING:
            return None
        rate = event.get(S.FUNDING_RATE)
        if rate is None:
            return None
        self._rates[event.symbol] = float(rate)

        if len(self._rates) < self.min_universe:
            return None

        # Highest funding = most crowded longs = the side we short.
        crowded = max(self._rates, key=self._rates.get)
        cheapest = min(self._rates, key=self._rates.get)
        dispersion = self._rates[crowded] - self._rates[cheapest]
        if dispersion < self.min_dispersion:
            return None

        desired = (crowded, cheapest)
        if desired == self._pair:
            return None

        orders: List[Order] = []
        if self._pair is not None:
            old_short, old_long = self._pair
            orders.append(self._order(old_short, Side.BUY, ctx))
            orders.append(self._order(old_long, Side.SELL, ctx))
        orders.append(self._order(crowded, Side.SELL, ctx))
        orders.append(self._order(cheapest, Side.BUY, ctx))
        self._pair = desired
        return orders

    def _order(self, asset: str, side: Side, ctx: EventContext) -> Order:
        return Order(
            asset=asset,
            side=side,
            size=self.size,
            known_ts=ctx.known_ts,
            urgency=self.urgency,
        )
