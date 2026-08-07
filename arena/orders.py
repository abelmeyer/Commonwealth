"""Orders and fills (SPEC §6, Track G).

An ``Order`` is a strategy's request, submitted at its own ``known_ts``
(the strategy's "now" — see the two-timestamp rule in CLAUDE.md/SPEC §5). A
``Fill`` is what the Engine actually executed: it carries both the
reference price the injected cost model was quoted against and the actual
fill price after applying that model's expected slippage bps. Fills are
immediate market executions — there is no order-book queueing or partial
fills here; the maker queue-position model (SPEC §6) is Track H's
``costs/`` territory, layered on top of this core later via the injected
cost model, not reimplemented here.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum

import pandas as pd


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        """+1 for BUY, -1 for SELL — the signed-quantity convention used everywhere."""
        return 1 if self is Side.BUY else -1


_order_ids = itertools.count(1)


@dataclass(frozen=True)
class Order:
    """A strategy's request to trade, submitted at ``known_ts``."""

    asset: str
    side: Side
    size: float  # units of the asset, always > 0 — direction lives in `side`
    known_ts: pd.Timestamp
    urgency: float = 1.0  # in [0, 1], passed straight through to the cost model
    order_id: int = field(default_factory=lambda: next(_order_ids))

    def __post_init__(self) -> None:
        if not isinstance(self.side, Side):
            if isinstance(self.side, str):
                try:
                    coerced = Side(self.side)
                except ValueError:
                    raise ValueError(
                        "side must be Side.BUY/Side.SELL or the string "
                        f"'buy'/'sell', got {self.side!r}"
                    ) from None
                # frozen dataclass: __setattr__ is disabled outside __init__,
                # so the coercion has to go through object.__setattr__.
                object.__setattr__(self, "side", coerced)
            else:
                raise TypeError(
                    "side must be Side.BUY/Side.SELL or the string "
                    f"'buy'/'sell', got {type(self.side).__name__}"
                )
        if self.size <= 0:
            raise ValueError(f"order size must be > 0, got {self.size!r}")
        if not 0.0 <= self.urgency <= 1.0:
            raise ValueError(f"urgency must be in [0, 1], got {self.urgency!r}")


@dataclass(frozen=True)
class Fill:
    """An executed order, priced by the injected cost model (SPEC §6)."""

    order_id: int
    asset: str
    side: Side
    size: float
    ref_price: float  # mid/reference price the cost model was quoted against
    price: float  # actual fill price after applying bps_expected as slippage
    known_ts: pd.Timestamp  # fills are immediate: same known_ts as the order
    bps_expected: float
    bps_std: float
    bps_realized: float  # == bps_expected today; a distinct field so a future
    # stochastic fill model can diverge from the ex-ante estimate without an
    # interface change.
    notional: float  # size * price, unsigned
    cost_usd: float  # |bps_expected| / 1e4 * size * ref_price, unsigned
