"""Orders and fills (SPEC §6, Track G/X).

An ``Order`` is a strategy's request, submitted at its own ``known_ts``
(the strategy's "now" — see the two-timestamp rule in CLAUDE.md/SPEC §5). A
``Fill`` is what the Engine actually executed: it carries both the
reference price the injected cost model was quoted against and the actual
fill price.

An order is a MARKET order (cross the spread now, price unknown until you
trade, priced through the injected cost model) or a LIMIT order (price
known — it is the limit — but *whether* and *when* you trade is not). That
split is the whole reason the fill models in ``arena.fills`` exist: a market
order's uncertainty is a cost-model question, a limit order's uncertainty is
a queue question, and answering the second with the first is the assumption
this track was opened to remove.

One order may produce several ``Fill``s: a resting limit order is consumed
in whatever pieces the trades that reach it happen to arrive in. Fills carry
``remaining_after`` so a partial fill is legible in the trade log without
re-deriving it, and ``queue_ahead_at_entry`` / ``arrival_ts`` so the fill's
provenance under the queue and latency models is auditable after the fact.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import pandas as pd


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        """+1 for BUY, -1 for SELL — the signed-quantity convention used everywhere."""
        return 1 if self is Side.BUY else -1


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


_order_ids = itertools.count(1)

#: Who asked for a fill. Almost everything is ``strategy``; the two gap
#: origins are the Engine's own forced trades when the recorder went dark
#: (``arena.gaps``, D-122 defect 1). They are real trades — they pay the full
#: taker cost and move the ledger — but they are not the strategy's
#: decisions, so anything counting a strategy's orders (fill rate, decision
#: tapes, IC) must be able to tell them apart without guessing from
#: timestamps.
ORIGIN_STRATEGY = "strategy"
ORIGIN_GAP_FLATTEN = "gap_flatten"
ORIGIN_GAP_REENTER = "gap_reenter"
GAP_ORIGINS = (ORIGIN_GAP_FLATTEN, ORIGIN_GAP_REENTER)


@dataclass(frozen=True)
class Order:
    """A strategy's request to trade, submitted at ``known_ts``.

    ``known_ts`` is the timestamp of the information the strategy acted on,
    not necessarily the moment the order reaches the exchange — under a
    non-zero ``arena.latency.LatencyModel`` the two differ, and the fill
    model derives the arrival time from this field. Keeping the *decision*
    time on the order (rather than pre-baking latency into it) is what lets
    the same order object be replayed against different latency assumptions.
    """

    asset: str
    side: Side
    size: float  # units of the asset, always > 0 — direction lives in `side`
    known_ts: pd.Timestamp
    urgency: float = 1.0  # in [0, 1], passed straight through to the cost model
    order_id: int = field(default_factory=lambda: next(_order_ids))
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None  # required iff order_type is LIMIT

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

        if not isinstance(self.order_type, OrderType):
            if isinstance(self.order_type, str):
                try:
                    object.__setattr__(self, "order_type", OrderType(self.order_type))
                except ValueError:
                    raise ValueError(
                        "order_type must be OrderType.MARKET/OrderType.LIMIT or "
                        f"the string 'market'/'limit', got {self.order_type!r}"
                    ) from None
            else:
                raise TypeError(
                    "order_type must be OrderType.MARKET/OrderType.LIMIT or the "
                    f"string 'market'/'limit', got {type(self.order_type).__name__}"
                )

        if self.order_type is OrderType.LIMIT:
            if self.limit_price is None:
                raise ValueError("a LIMIT order requires a limit_price")
            if self.limit_price <= 0:
                raise ValueError(f"limit_price must be > 0, got {self.limit_price!r}")
        elif self.limit_price is not None:
            raise ValueError(
                "limit_price is only meaningful on a LIMIT order; a MARKET "
                f"order got limit_price={self.limit_price!r} (did you mean to "
                "pass order_type=OrderType.LIMIT?)"
            )


@dataclass(frozen=True)
class Fill:
    """One execution against one order (SPEC §6).

    ``bps_realized`` is the honest number: what this fill actually cost
    against ``ref_price``, whatever the cost model predicted. For a market
    order the two agree by construction (the fill price *is* the reference
    price moved by ``bps_expected``). For a limit order they need not: the
    fill lands on the limit price, and ``bps_realized`` measures where that
    sat relative to the reference at the moment of execution. This is
    exactly the divergence the field was reserved for, and on a passive fill
    it is a direct read of adverse selection — a maker filled because the
    market was on its way through shows the distance it was run over by,
    while one filled at its own price on a print at that price shows zero.

    ``cost_usd`` follows ``bps_realized`` for limit fills and is therefore
    *signed* there: price improvement is a negative cost, and flooring it at
    zero would flatter every passive strategy. Market fills keep the
    original unsigned ``|bps_expected|`` convention. (With today's
    trade-driven reference price — ``arena.pricing`` overwrites the mid with
    each print — a trade-triggered passive fill lands at or worse than the
    reference, so the negative branch is reachable in principle rather than
    common in practice. It stays signed because the formula, not the current
    reference-price convention, is what this field means.)

    The trailing fields are provenance, not economics — they let a trade log
    answer "why did this fill happen (or, in the counterfactual run, not)?"
    without re-running the engine.
    """

    order_id: int
    asset: str
    side: Side
    size: float
    ref_price: float  # mid/reference price the cost model was quoted against
    price: float  # actual fill price
    known_ts: pd.Timestamp  # when the fill happened (>= the order's known_ts)
    bps_expected: float
    bps_std: float
    bps_realized: float
    notional: float  # size * price, unsigned
    cost_usd: float

    order_type: OrderType = OrderType.MARKET
    fill_model: str = "immediate"  # which model produced it, for A/B attribution
    arrival_ts: Optional[pd.Timestamp] = None  # when the order reached the venue
    queue_ahead_at_entry: Optional[float] = None  # size in front on joining, LIMIT only
    remaining_after: float = 0.0  # unfilled size left on the order after this fill
    origin: str = ORIGIN_STRATEGY  # strategy | gap_flatten | gap_reenter

    # Taker book-walk provenance (D-122 defect 2; ``arena.taker``). ``None``
    # on limit fills and whenever no book walk was attempted. ``walk_status``
    # is the reason a walk did or did not produce a usable slippage number,
    # and it is recorded on EVERY market fill precisely so that "the Arena
    # priced this fill off a flat spread constant" is a fact in the trade
    # log rather than something a reader has to infer.
    walk_status: Optional[str] = None
    walk_slippage_bps: Optional[float] = None
    walk_levels: Optional[int] = None
    walk_excess_bps: float = 0.0  # bps added to the parametric estimate by the walk
