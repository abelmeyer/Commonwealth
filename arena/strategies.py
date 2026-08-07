"""Reference Arena strategies (SPEC §6): momentum and mean-reversion.

Both are genuine causal ``Strategy`` callables (``arena.engine.Strategy``) —
plain objects that close over nothing but a trailing window of mid prices
they accumulate themselves, one ``EventContext`` at a time, through
``ctx.mid_prices``. Neither ever receives, stores, or references anything
beyond the current ``EventContext``; there is no field on that object (see
``arena.engine.EventContext`` and D-069's structural defense) through which
either could reach a future price even if it wanted to.

They exist for two reasons: (1) the ``arena.costs.AggregateCostModel``
production wiring needs a real strategy to demonstrate against, not just a
one-off closure in a test, and (2) the Phase 2 planted-leak acceptance
(``tests/lookahead/test_shuffle_arena.py``) needs two honest strategies to
run the shuffle audit against as the counterpart to a deliberately dishonest
one — completing, for the Arena's own strategy layer, what Track F's
``tests/lookahead/test_shuffle.py`` already proved for the reference PIT
feature pipeline.

Both strategies are single-asset, always-flat-or-one-directional (never
pyramid an existing position) and re-signal only when their view flips, to
keep behavior legible for the acceptance test's per-trade signal reading.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Iterable, Optional

from arena.engine import EventContext
from arena.orders import Order, Side


class MomentumStrategy:
    """Trend-following: buy when the trailing return over ``window`` mid-price
    observations is positive, sell when it is negative, hold otherwise.

    Trades ``size`` units of ``asset`` whenever the desired side differs from
    the side currently held (including the first signal, from flat).
    """

    def __init__(
        self, asset: str, *, window: int = 10, size: float = 1.0, urgency: float = 1.0
    ) -> None:
        if window < 1:
            raise ValueError(f"window must be >= 1, got {window!r}")
        self.asset = asset
        self.window = window
        self.size = size
        self.urgency = urgency
        self._history: Deque[float] = deque(maxlen=window + 1)
        self._position_side: Optional[Side] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        price = ctx.mid_prices.get(self.asset)
        if price is None:
            return None
        self._history.append(price)
        if len(self._history) <= self.window:
            return None  # not enough trailing history yet

        oldest, newest = self._history[0], self._history[-1]
        trailing_return = (newest - oldest) / oldest if oldest else 0.0

        if trailing_return > 0:
            desired = Side.BUY
        elif trailing_return < 0:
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


class MeanReversionStrategy:
    """Contrarian: buy when the current mid price is more than ``z_threshold``
    trailing standard deviations below its trailing mean (oversold), sell
    when that far above (overbought), hold inside the band.

    Trades ``size`` units of ``asset`` whenever the desired side differs from
    the side currently held.
    """

    def __init__(
        self,
        asset: str,
        *,
        window: int = 20,
        z_threshold: float = 1.0,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if window < 2:
            raise ValueError(f"window must be >= 2, got {window!r}")
        if z_threshold <= 0:
            raise ValueError(f"z_threshold must be > 0, got {z_threshold!r}")
        self.asset = asset
        self.window = window
        self.z_threshold = z_threshold
        self.size = size
        self.urgency = urgency
        self._history: Deque[float] = deque(maxlen=window)
        self._position_side: Optional[Side] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        price = ctx.mid_prices.get(self.asset)
        if price is None:
            return None
        self._history.append(price)
        if len(self._history) < self.window:
            return None  # not enough trailing history yet

        n = len(self._history)
        mean = sum(self._history) / n
        variance = sum((p - mean) ** 2 for p in self._history) / n
        std = variance**0.5
        if std == 0:
            return None  # flat trailing window; z-score undefined

        z = (price - mean) / std
        if z < -self.z_threshold:
            desired = Side.BUY
        elif z > self.z_threshold:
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
