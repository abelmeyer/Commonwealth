"""RULES Amendment 7's fill and settlement model for hold-to-settlement D3 tributes.

Every other district's cost model answers "what did crossing the spread
cost?" for a continuously-quoted instrument, and the Arena prices that
through ``arena.engine.Engine``'s injected ``CostModel``/``FillModel`` pair —
a bps-expected-value model over an order's size, urgency and time of day
(``arena.costs.AggregateCostModel``). A District 3 hold-to-settlement
tribute (T-0008 and any sibling with the same structure) does not fit that
shape at all: there is exactly one entry per market, no resting order, no
continuous mark, and the exit is not a crossed spread but a scheduled
settlement credited from ``kalshi_resolutions_hist`` at a specific future
``known_ts`` the strategy never chose. Forcing that through the bps engine
would either misprice Amendment 7's actual economics (a flat +1 cent
surcharge and a hard 1-contract cap, not a spread/impact curve) or require
inventing a fake urgency/tod signature for a decision that has none. This
module is the honest alternative: a small, standalone settlement function
that prices exactly what Amendment 7 licenses and nothing else.

**Scope (RULES Amendment 7 clause 1).** Only a District 3 tribute whose exit
is settlement — no stop, no take-profit, no intra-window exit. The strategy
enforces that structurally (it emits at most one ``Order`` per market and
never an exit order); this module enforces it independently by never reading
any candle after the entry bucket to decide anything except an unresolved
mark.

**Fill (clause 2).** A YES buy fills at the entry bucket's YES ask close plus
:data:`ENTRY_ASK_SURCHARGE_CENTS`; a NO buy (this strategy's ``Side.SELL``)
fills at the NO ask close plus the same surcharge, by the same reasoning —
the surcharge stands in for depth a candle cannot show, on whichever side is
actually bought. At most :data:`MAX_CONTRACTS_PER_MARKET` contract per
market; a bucket with no ask on the bought side is no fill. Both constants
are module-level exactly so a test can pin them: clause 2 permits making
either MORE conservative (raising the surcharge, lowering the cap) at any
time, and requires a further dated amendment to do the opposite.

**Settlement and fees (clause 3).** Credited from the resolution row's
``settlement_price`` (always on the YES contract, per
``cornucopia.recorder.schemas``) — translated to the bought side when that
side is NO — at the venue's own ``known_ts``. The fee is
``costs.fees.kalshi_trade_fee_usd`` at the fill price actually paid, on
whichever side that is: Kalshi's published factor ``0.07 * C * P * (1-P)``
is symmetric in ``P``/``1-P``, so pricing it against the side actually paid
for is exactly the schedule, not an approximation of it.

**Void and unresolved markets.** A voided market is treated as a full wash —
principal and fee both returned, ``pnl_usd == 0.0`` — the ordinary settlement
convention for a cancelled Kalshi market; this is a modelling assumption
this project has not yet measured against a real voided fill and is flagged
for the integrator (D-183) rather than asserted as fact. A market with no
resolution row inside the read window (manifest ``exit_rules``: "a position
still open at the end of the evaluation window") is marked at the last
recorded candle's mid on the bought side, reported with ``result ==
"unresolved"`` and never mixed into the settled book.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from arena.orders import Order, Side
from cornucopia.recorder import schemas as S
from costs.fees import kalshi_trade_fee_usd
from tools.kalshi_15m_calibration import Quote, quotes_from_candles

#: Amendment 7 clause 2's stand-in for the depth a candle cannot show, in
#: cents. May only be made MORE conservative (raised) without a further
#: dated RULES amendment (clause 2, restating §3's general rule).
ENTRY_ASK_SURCHARGE_CENTS: int = 1

#: Amendment 7 clause 2's cap on size per market. May only be made MORE
#: conservative (lowered) without a further dated RULES amendment.
MAX_CONTRACTS_PER_MARKET: int = 1

RESULT_UNRESOLVED = "unresolved"
RESULT_VOID = "void"

#: The bought side, encoded the way ``KalshiFavouriteStrategy`` encodes it:
#: BUY for a YES favourite, SELL for a NO favourite (never a literal book
#: side).
_SIDE_OF_ORDER = {Side.BUY: "yes", Side.SELL: "no"}


@dataclass(frozen=True)
class D3Settlement:
    """One market's whole trade, from entry fill to settlement (or a mark)."""

    market: str
    side: str  # "yes" | "no" — the side actually bought
    entry_known_ts: pd.Timestamp
    entry_price_cents: float
    contracts: int
    fee_usd: float
    result: str  # "yes" | "no" | "void" | "unresolved"
    settle_known_ts: Optional[pd.Timestamp]
    mark_price_cents: Optional[float]
    pnl_usd: float


def _quote_at(candles: pd.DataFrame, known_ts: pd.Timestamp) -> Optional[Quote]:
    """The :class:`Quote` for the exact candle bucket at ``known_ts``, or ``None``."""
    if candles is None or candles.empty:
        return None
    row = candles[candles[S.KNOWN_TS] == known_ts]
    if row.empty:
        return None
    quotes = quotes_from_candles(row)
    return quotes[0] if quotes else None


def _ask(quote: Quote, side: str) -> Optional[int]:
    return quote.yes_ask if side == "yes" else quote.no_ask


def _mark(quote: Quote, side: str) -> Optional[float]:
    mid = quote.mid
    if mid is None:
        return None
    return mid if side == "yes" else (100.0 - mid)


def fill_price_cents(quote: Quote, side: str) -> Optional[float]:
    """Amendment 7 clause 2: the bought side's ask close plus the surcharge.

    ``None`` — no fill — when that side's ask is absent from the bucket.
    """
    ask = _ask(quote, side)
    if ask is None:
        return None
    return float(ask) + ENTRY_ASK_SURCHARGE_CENTS


def settle_order(
    order: Order,
    candles: pd.DataFrame,
    resolution: Optional[pd.Series],
) -> Optional[D3Settlement]:
    """Price and settle one strategy order under Amendment 7.

    ``candles`` is this market's own ``kalshi_candles`` rows (any window
    covering at least the entry bucket, and — for an unresolved mark — the
    last bucket recorded). ``resolution`` is this market's
    ``kalshi_resolutions_hist`` row if one exists inside the read window, or
    ``None`` if the market has not (yet, as far as this run can see) settled.

    Returns ``None`` when the order never fills at all (no ask on the bought
    side at the entry bucket, or the entry bucket itself is missing from
    ``candles``) — Amendment 7 clause 2's "no ask, no fill", extended the
    obvious way to "no bucket, no fill".
    """
    side = _SIDE_OF_ORDER[order.side]
    quote = _quote_at(candles, order.known_ts)
    if quote is None:
        return None
    entry_price = fill_price_cents(quote, side)
    if entry_price is None:
        return None

    contracts = min(int(round(order.size)), MAX_CONTRACTS_PER_MARKET)
    if contracts < 1:
        return None

    fee_price_cents = min(max(entry_price, 1.0), 99.0)
    fee_usd = kalshi_trade_fee_usd(contracts=contracts, yes_price_cents=int(round(fee_price_cents)))

    if resolution is None:
        last_row = candles.sort_values(S.KNOWN_TS).iloc[[-1]]
        last_quote = quotes_from_candles(last_row)[0]
        mark = _mark(last_quote, side)
        if mark is None:
            mark = entry_price  # no two-sided quote to mark against: carry cost forward
        pnl = (mark - entry_price) / 100.0 * contracts - fee_usd
        return D3Settlement(
            market=order.asset,
            side=side,
            entry_known_ts=order.known_ts,
            entry_price_cents=entry_price,
            contracts=contracts,
            fee_usd=fee_usd,
            result=RESULT_UNRESOLVED,
            settle_known_ts=pd.Timestamp(last_quote.known_ts),
            mark_price_cents=mark,
            pnl_usd=pnl,
        )

    result = str(resolution[S.RESULT])
    settle_ts = pd.Timestamp(resolution[S.KNOWN_TS])
    if result == RESULT_VOID:
        # Full wash: principal and fee both returned. A modelling assumption,
        # not a measured fact (module docstring) — flagged for D-183.
        return D3Settlement(
            market=order.asset,
            side=side,
            entry_known_ts=order.known_ts,
            entry_price_cents=entry_price,
            contracts=contracts,
            fee_usd=fee_usd,
            result=RESULT_VOID,
            settle_known_ts=settle_ts,
            mark_price_cents=None,
            pnl_usd=0.0,
        )

    settlement_price = float(resolution[S.SETTLEMENT_PRICE])  # YES cents: 100 or 0
    credit = settlement_price if side == "yes" else (100.0 - settlement_price)
    pnl = (credit - entry_price) / 100.0 * contracts - fee_usd
    return D3Settlement(
        market=order.asset,
        side=side,
        entry_known_ts=order.known_ts,
        entry_price_cents=entry_price,
        contracts=contracts,
        fee_usd=fee_usd,
        result=result,
        settle_known_ts=settle_ts,
        mark_price_cents=credit,
        pnl_usd=pnl,
    )


__all__ = [
    "ENTRY_ASK_SURCHARGE_CENTS",
    "MAX_CONTRACTS_PER_MARKET",
    "RESULT_UNRESOLVED",
    "RESULT_VOID",
    "D3Settlement",
    "fill_price_cents",
    "settle_order",
]
