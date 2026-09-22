"""H8 (first limb) — Kalshi 15-minute crypto favourite, held to settlement.

Registered mechanism, verbatim (RULES §4 H8, narrowed to this manifest's own
mechanism paragraph): "Retail lottery preference; slow updating vs. public
nowcasts; segmented markets pricing the same event." This tribute trades the
longshot-fade limb on Kalshi's 15-minute crypto up/down series (KXBTC15M,
KXETH15M, KXSOL15M): with ``lead_minutes`` left before settlement, buy the
favourite side when its ask sits in ``[band_lo, band_hi]`` cents, hold to
settlement. NO stop-loss, NO take-profit, NO intra-window exit of any kind —
structurally, not as a parameter (see the manifest, ``tributes/calibration/
T-0008-kalshi-15m-favourite.md``, on why: an exit before settlement converts
this calibration bet into a momentum bet on where a collapsing binary fills,
which is a different, unregistered hypothesis).

**Reads the backfilled ``kalshi_candles`` channel only** (RULES Amendment 7,
D-174/D-179): a 1-minute top-of-book bucket, not the live order book. Favourite
selection and ask derivation reuse ``tools.kalshi_15m_calibration.Quote`` /
``quotes_from_candles`` exactly as the census does (D-182) — this module adds
no second copy of that arithmetic.

**Deriving "T minus lead_minutes" without reading the outcome.** The
settlement instant is not something this strategy may read from
``kalshi_resolutions_hist``: that channel's rows do not exist, on a
point-in-time read, before the market has actually settled (the loader would
simply return nothing), and even if it could be read early, resolving the
resolution row's own timestamp only alongside its outcome is exactly the
shape of a lookahead. But a market's close time is not private information —
Kalshi publishes it the moment a market opens — and this project's own
15-minute-series tickers encode it directly in the ticker string:
``KXBTC15M-26SEP151530-30`` is the market closing at 15:30 on 2026-09-15 in
Kalshi's own clock, US Eastern time (19:30 UTC that day) — the format the
droplet's recorded tape actually carries (D-183: the trades of that market
cluster at 19:16–19:28 UTC in the 2026-09-16 QC report, which is what pins
the zone). :func:`parse_settlement_time` reads that string alone — no data
lookup, no lookahead, computable before the market's first candle has even
arrived.

**Which single candle bucket counts as "T minus lead_minutes".** The
strategy acts only on the bucket whose ``known_ts`` equals the settlement
instant minus ``lead_minutes`` EXACTLY. This is a deliberately conservative
reading of the manifest's "last recorded snapshot at or before T minus
lead_minutes": using a bucket that ends *after* that instant would mean
deciding "as of T minus 8" with information the strategy could not yet have
had, and falling back to an earlier bucket when the exact one is missing
would substitute a stale quote for the one the rule names. Both risk letting
a genuinely more favourable (and unregistered) reading of the rule in through
the back door, so a missing exact bucket means no entry for that market, full
stop, rather than a fallback. Flagged for the integrator as D-183: worth
re-deriving from real backfilled tape once it exists, to see how often that
exact bucket is actually missing.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional

import pandas as pd

from arena.engine import EventContext
from arena.orders import Order, Side
from cornucopia.kalshi.backfill_schemas import CHANNEL_KALSHI_CANDLES
from cornucopia.recorder import schemas as S
from tools.kalshi_15m_calibration import quotes_from_candles

#: Kalshi names its markets in US Eastern time; settlement instants are converted to UTC.
KALSHI_CLOCK = "America/New_York"

#: The manifest's registered parameter point (T-0008 entry_rules, verbatim).
DEFAULT_LEAD_MINUTES = 8
DEFAULT_BAND_LO = 85
DEFAULT_BAND_HI = 93


def parse_settlement_time(symbol: str) -> Optional[pd.Timestamp]:
    """The market's scheduled settlement instant, parsed from its own ticker.

    Real 15-minute-series tickers read ``SERIES-YYMONDDHHMM-MM``, e.g.
    ``KXBTC15M-26SEP151530-30``: the middle segment is the close time in
    **US Eastern** (Kalshi's clock), the trailing segment repeats its minute.
    The instant is returned in UTC. Returns ``None`` — never raises — for a
    ticker that does not match, or whose trailing minute disagrees with the
    close time: an unparseable settlement time means this strategy cannot
    honestly know when the market closes, so it trades nothing rather than
    guess.
    """
    parts = str(symbol).split("-")
    if len(parts) != 3:
        return None
    _series, close_part, minute_part = parts
    try:
        parsed = datetime.strptime(close_part, "%y%b%d%H%M")
    except ValueError:
        return None
    if not (minute_part.isdigit() and int(minute_part) == parsed.minute):
        return None
    return pd.Timestamp(parsed).tz_localize(KALSHI_CLOCK).tz_convert("UTC")


class KalshiFavouriteStrategy:
    """Buy the favourite once, at the T-minus-lead_minutes candle, hold to settlement.

    One instance trades exactly one market (``market``, a Kalshi ticker) —
    ``funnel.bindings.per_symbol`` dispatches one instance per resolved
    market, the same composition ``OrderFlowImbalanceStrategy`` uses for its
    universe. The strategy itself places no exit order and tracks no
    position: hold-to-settlement crediting is Amendment 7's job
    (``costs.d3_settlement``), not the Arena's continuous cost/fill stack —
    see that module's docstring for why the split.

    ``side=Side.BUY`` is emitted for a YES favourite, ``side=Side.SELL`` for a
    NO favourite: both mean "the contract that is trading rich", not a
    literal book side. ``costs.d3_settlement.settle_order`` reads that back
    with the same convention.
    """

    def __init__(
        self,
        market: str,
        *,
        lead_minutes: int = DEFAULT_LEAD_MINUTES,
        band_lo: int = DEFAULT_BAND_LO,
        band_hi: int = DEFAULT_BAND_HI,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        lead_minutes = int(lead_minutes)
        band_lo = int(band_lo)
        band_hi = int(band_hi)
        if lead_minutes < 1:
            raise ValueError(f"lead_minutes must be >= 1, got {lead_minutes!r}")
        if not (1 <= band_lo <= band_hi <= 99):
            raise ValueError(
                f"band must satisfy 1 <= band_lo <= band_hi <= 99, got "
                f"[{band_lo}, {band_hi}]"
            )
        if size <= 0:
            raise ValueError(f"size must be > 0, got {size!r}")
        self.market = market
        self.lead_minutes = lead_minutes
        self.band_lo = band_lo
        self.band_hi = band_hi
        self.size = size
        self.urgency = urgency
        settle_ts = parse_settlement_time(market)
        self._threshold: Optional[pd.Timestamp] = (
            None if settle_ts is None else settle_ts - pd.Timedelta(minutes=lead_minutes)
        )
        self._entered = False

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        event = ctx.event
        if event.channel != CHANNEL_KALSHI_CANDLES or event.symbol != self.market:
            return None
        if self._entered or self._threshold is None:
            return None
        if event.known_ts != self._threshold:
            return None

        row = pd.DataFrame(
            [
                {
                    S.KNOWN_TS: event.known_ts,
                    S.YES_BID_CLOSE: event.get(S.YES_BID_CLOSE),
                    S.YES_ASK_CLOSE: event.get(S.YES_ASK_CLOSE),
                }
            ]
        )
        quote = quotes_from_candles(row)[0]
        favourite = quote.favourite
        if favourite is None:
            return None
        ask = quote.favourite_ask()
        if ask is None:
            return None  # Amendment 7 clause 2: no ask at this bucket, no fill
        if not (self.band_lo <= ask <= self.band_hi):
            return None

        self._entered = True
        side = Side.BUY if favourite == "yes" else Side.SELL
        return [
            Order(
                asset=self.market,
                side=side,
                size=float(self.size),
                known_ts=event.known_ts,
                urgency=self.urgency,
            )
        ]
