"""Feed latency and order latency, modelled as separate delays (SPEC §6, D-095).

Two delays sit between a market event happening and our order interacting
with it, and they are *not* the same delay:

* **feed latency** — how long after ``known_ts`` the strategy actually gets
  to look at the event. The recorded ``known_ts`` is when the *recorder*
  received it; a live strategy sits further downstream (decode, normalize,
  feature update, its own process scheduling). Feed latency makes the
  strategy act on stale information.
* **order latency** — how long after the strategy decides that the order
  reaches the matching engine. Order latency makes the market move before
  the order lands.

Collapsing them into one round-trip number loses the distinction that
matters when you go to *fix* a latency problem: a co-located strategy with a
slow feed handler and a remote strategy with a fast one have the same round
trip and completely different remedies. They are configured separately here
and only added together at the point of use.

An order responding to an event stamped ``known_ts`` reaches the exchange at
``known_ts + feed + order`` — its **arrival time**. It cannot fill against
anything that happened before then, and when it is a passive limit order it
joins the queue behind the book as it stood at arrival, not as it stood when
the strategy decided. That is the whole of the latency model; everything
else is bookkeeping in ``arena.fills``.

Note on the two-timestamp rule: latency only ever pushes an order's
interaction *later*. There is no setting of this object that lets an order
touch an event it could not have reached, which is why the strict-ordering
guard in ``arena.engine`` is untouched by any of this.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

ZERO = pd.Timedelta(0)


@dataclass(frozen=True)
class LatencyModel:
    """Feed and order delays. Defaults to instantaneous — no behavior change."""

    feed: pd.Timedelta = ZERO
    order: pd.Timedelta = ZERO

    def __post_init__(self) -> None:
        for name in ("feed", "order"):
            value = getattr(self, name)
            if not isinstance(value, pd.Timedelta):
                object.__setattr__(self, name, pd.Timedelta(value))
            if getattr(self, name) < ZERO:
                raise ValueError(
                    f"{name} latency must be >= 0, got {value!r} — a negative "
                    "delay would let an order reach an event before it happened"
                )

    @classmethod
    def from_millis(cls, feed_ms: float = 0.0, order_ms: float = 0.0) -> "LatencyModel":
        """Convenience constructor; the unit real venues are quoted in."""
        return cls(
            feed=pd.Timedelta(milliseconds=feed_ms),
            order=pd.Timedelta(milliseconds=order_ms),
        )

    @property
    def round_trip(self) -> pd.Timedelta:
        """Total delay from an event's known_ts to our order's arrival."""
        return self.feed + self.order

    @property
    def is_instant(self) -> bool:
        return self.round_trip == ZERO

    def arrival_ts(self, decision_ts: pd.Timestamp) -> pd.Timestamp:
        """When an order decided on information stamped ``decision_ts`` lands."""
        return decision_ts + self.round_trip


ZERO_LATENCY = LatencyModel()
