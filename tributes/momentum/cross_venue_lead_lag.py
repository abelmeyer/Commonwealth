"""H4 — cross-venue lead-lag (RULES §4, D1).

Registered mechanism, verbatim: "Deepest venue impounds information first."
Predicted sign, verbatim: "Thin venues follow; likely NOT tradeable after
fees (null expected — publish it)."

The strategy watches the same symbol print on two venues and trades the
thin (follower) venue toward the deep (leader) venue's price whenever the
two have diverged by more than a threshold: if the leader has already moved
and the follower has not, the registered mechanism says the follower will.
The null-after-fees expectation is part of the registration — a clean null
through the Arena cost stack is the publishable outcome, and this
implementation exists to measure it, not to rescue it.

Per-venue prices are tracked by the strategy itself from the raw events
(``EventContext.mid_prices`` and ``MidPriceTracker`` key by symbol only,
collapsing venues — see ``arena/pricing.py``), so the venue split is this
module's own bookkeeping over already-delivered events, nothing more.

Data honesty (flagged per the Round 10 charter): we record exactly one
venue (Kraken, D-036), so no real two-venue stream exists yet; H4 was
registered with the optional Binance VPS signal tap as its future data
source. Also, ``arena.orders.Order`` carries no venue field — order routing
to a specific venue is an execution-layer concern (Track AU); in the Arena
the follower-venue book is whichever book the event stream carries.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional

from arena.engine import EventContext
from arena.orders import Order, Side
from cornucopia.recorder import schemas as S


class CrossVenueLeadLagStrategy:
    """Trade the follower venue toward the leader venue's last price.

    Tracks the latest trade price for ``asset`` on ``leader_venue`` and
    ``follower_venue`` separately. When both are known and the fractional
    gap (leader - follower) / follower exceeds ``gap_threshold`` in
    magnitude, the strategy buys (leader above) or sells (leader below) on
    the follower, re-signalling only when its view flips
    (reference-strategy convention, ``arena.strategies``). Events from any
    other venue are ignored entirely.
    """

    def __init__(
        self,
        asset: str,
        *,
        leader_venue: str,
        follower_venue: str,
        gap_threshold: float = 0.001,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if leader_venue == follower_venue:
            raise ValueError(
                f"leader and follower venue must differ, both are {leader_venue!r}"
            )
        if gap_threshold <= 0:
            raise ValueError(f"gap_threshold must be > 0, got {gap_threshold!r}")
        self.asset = asset
        self.leader_venue = leader_venue
        self.follower_venue = follower_venue
        self.gap_threshold = gap_threshold
        self.size = size
        self.urgency = urgency
        self._last_price: Dict[str, float] = {}
        self._position_side: Optional[Side] = None

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        event = ctx.event
        if event.channel != S.CHANNEL_TRADES or event.symbol != self.asset:
            return None
        if event.venue not in (self.leader_venue, self.follower_venue):
            return None
        price = event.get(S.PRICE)
        if price is None or price <= 0:
            return None
        self._last_price[event.venue] = float(price)

        leader = self._last_price.get(self.leader_venue)
        follower = self._last_price.get(self.follower_venue)
        if leader is None or follower is None:
            return None

        gap = (leader - follower) / follower
        if gap > self.gap_threshold:
            desired = Side.BUY
        elif gap < -self.gap_threshold:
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
