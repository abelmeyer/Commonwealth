"""The gate's inputs: a proposed order and a portfolio snapshot.

Nothing in this module can reach an exchange. A :class:`ProposedOrder` is an
inert record describing an order somebody *wants* to send; the only thing this
package ever does with one is judge it (:mod:`village.gate`) and write the
judgement down (:mod:`village.ledger`).

**Why these dataclasses do not validate themselves.** A ``__post_init__`` that
raises on a bad quantity moves the failure to construction time, where an
``except`` in unrelated caller code can swallow it. Validation belongs in the
gate, where a malformed value produces a recorded DENY instead of a traceback
somebody might catch and ignore. See ``village.gate._check_order_wellformed``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping

try:  # pragma: no cover - typing shim, py3.9 has Protocol in typing
    from typing import Protocol
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol  # type: ignore

BUY = "buy"
SELL = "sell"
SIDES = (BUY, SELL)


@dataclass(frozen=True)
class ProposedOrder:
    """An order a pod would like to send. Inert — never transmitted anywhere.

    ``quantity`` is always positive; direction lives in ``side``. The signed
    unit delta the gate reasons about is ``+quantity`` for a buy and
    ``-quantity`` for a sell (:func:`signed_quantity`).
    """

    order_id: str
    pod_id: str
    instrument: str
    side: str
    quantity: float
    limit_price: float


def signed_quantity(order: ProposedOrder) -> float:
    """``+quantity`` for a buy, ``-quantity`` for a sell.

    Raises ``ValueError`` on any other side value; the gate calls this only
    after ``_check_order_wellformed`` has pinned the side, so an unknown side
    can never reach a limit comparison as an unsigned (i.e. flattering) number.
    """
    if order.side == BUY:
        return float(order.quantity)
    if order.side == SELL:
        return -float(order.quantity)
    raise ValueError(f"unknown side: {order.side!r}")


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Positions and marks for one pod at one instant.

    ``positions`` maps instrument -> signed units held. ``marks`` maps
    instrument -> current price, and must cover every instrument in
    ``positions`` — a missing mark means gross exposure cannot be computed,
    which the gate treats as a DENY rather than as zero exposure.

    ``realized_pnl_today`` is signed: a loss is negative.
    """

    pod_id: str
    as_of: datetime
    positions: "Mapping[str, float]" = field(default_factory=dict)
    marks: "Mapping[str, float]" = field(default_factory=dict)
    realized_pnl_today: float = 0.0


class PositionSource(Protocol):
    """Where the gate gets the current book from.

    Any implementation that raises, hangs past its own timeout, or returns
    something that is not a :class:`PortfolioSnapshot` causes a DENY. There is
    deliberately no "assume flat" fallback: assuming flat is assuming the
    limits are miles away, which is precisely the wrong guess to make when the
    position service is broken.
    """

    def snapshot(self, pod_id: str) -> PortfolioSnapshot:  # pragma: no cover - protocol
        ...


@dataclass(frozen=True)
class StaticPositionSource:
    """A fixed snapshot, for tests and for dry-running a mandate offline."""

    _snapshot: PortfolioSnapshot

    def snapshot(self, pod_id: str) -> PortfolioSnapshot:
        return self._snapshot
