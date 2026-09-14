"""H7 — short-term reversal, volume-conditioned (RULES §4, D2).

Registered mechanism, verbatim: "Liquidity provision to non-informational
demand." Predicted sign, verbatim: "Reversal stronger when move was NOT
volume-confirmed."

The two legs of that sentence are one claim, and the strategy is built so they
cannot be separated. A stock that fell hard last week fell for one of two
reasons. Either somebody learned something — an earnings miss, a downgrade, a
guidance cut — in which case the new price is the right price and there is
nothing to collect. Or somebody *needed to sell*: a fund meeting redemptions, an
index deletion, a tax-loss harvest, a liquidation of a portfolio that had
nothing to do with this company's prospects. That seller is paying for
immediacy, and whoever stands on the other side and warehouses the inventory is
being paid to provide it. The payment is the price concession, and it is
returned as the price recovers once the demand is exhausted.

**Volume is what separates the two cases, which is why it is in the hypothesis
rather than in a filter added later.** Information arrives with participation:
when the market is repricing a company, many people trade, and volume rises
with the move. Liquidity demand is the opposite shape — one motivated
participant pushing price through a book that nobody else is attending to, on
volume no higher than any other week. So a large move on ordinary volume is the
signature of the case we want, and a large move on heavy volume is the
signature of the case we must refuse. A reversal strategy without the volume
condition trades both, collects the liquidity premium on one and is run over by
information on the other, and reports the average — which is the result the
literature keeps rediscovering and the reason H7 registers the condition as
part of the hypothesis and not as a tuning knob.

Who keeps paying, and why they do not stop: redemptions, index reconstitutions,
margin calls and tax-driven selling are structural features of how money is
managed, not mistakes anyone learns out of. The payers are not trying to
predict returns and are not competing with us; they are accepting a worse price
because the alternative — waiting — is not available to them.

Data honesty: this reads District 2 daily bars (``d2_daily_bars``), which is
one row per name per session from CRSP, unadjusted, with ``known_ts`` set to
the session close plus the vendor publication lag. Everything below is computed
on bars whose ``known_ts`` has already passed, so the formation window is
strictly information the market had. The holding period is counted in *this
asset's own sessions*, not in wall-clock time, because a calendar hold on daily
data silently varies with weekends and holidays.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Iterable, Optional, Tuple

import pandas as pd

from arena.engine import EventContext
from arena.orders import Order, Side
from districts.d2 import schemas as S

# One history row: (close, volume) of a daily bar.
_Bar = Tuple[float, float]


class ShortTermReversalStrategy:
    """Fade a large move that was NOT volume-confirmed; flatten after ``hold`` sessions.

    On each of this asset's bars, the last ``lookback`` sessions form the
    *formation window*. Two conditions must hold together to enter:

    * **the move**: the formation return is at least ``move_threshold`` in
      magnitude — large enough to be a liquidity event rather than noise;
    * **the silence**: mean volume over the formation window is no more than
      ``volume_ratio_max`` times the mean volume over the ``baseline_window``
      sessions before it — the move did *not* come with participation.

    On entry, take the side opposite the move. Hold for ``hold`` of this
    asset's own subsequent bars, then flatten. Re-entry requires the formation
    window to refill after the exit, so one move cannot double-trigger.

    Both conditions are registered, and neither is a filter bolted on to a
    simpler idea: a move with no volume condition is not H7, and a volume
    condition with no move is not a hypothesis at all.
    """

    def __init__(
        self,
        asset: str,
        *,
        lookback: int = 5,
        baseline_window: int = 60,
        move_threshold: float = 0.05,
        volume_ratio_max: float = 1.0,
        hold: int = 5,
        size: float = 1.0,
        urgency: float = 1.0,
    ) -> None:
        if lookback < 2:
            raise ValueError(f"lookback must be >= 2 (a return needs two bars), got {lookback!r}")
        if baseline_window < 1:
            raise ValueError(f"baseline_window must be >= 1, got {baseline_window!r}")
        if move_threshold <= 0:
            raise ValueError(f"move_threshold must be > 0, got {move_threshold!r}")
        if volume_ratio_max <= 0:
            raise ValueError(f"volume_ratio_max must be > 0, got {volume_ratio_max!r}")
        if hold < 1:
            raise ValueError(f"hold must be >= 1 session, got {hold!r}")
        self.asset = asset
        self.lookback = lookback
        self.baseline_window = baseline_window
        self.move_threshold = move_threshold
        self.volume_ratio_max = volume_ratio_max
        self.hold = hold
        self.size = size
        self.urgency = urgency
        self._history: Deque[_Bar] = deque(maxlen=baseline_window + lookback)
        self._entry_side: Optional[Side] = None
        self._bars_held = 0

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        event = ctx.event
        if event.channel != S.CHANNEL_D2_BARS or event.symbol != self.asset:
            return None

        close = event.get(S.CLOSE)
        volume = event.get(S.VOLUME)
        if close is None or volume is None or close <= 0 or volume < 0:
            return None

        # The hold is counted in this asset's own sessions. A daily-bar
        # strategy that held for a wall-clock timedelta would hold across a
        # three-day weekend for one bar and across a midweek stretch for
        # three, which is not one holding period — it is two.
        if self._entry_side is not None:
            self._bars_held += 1
            if self._bars_held >= self.hold:
                flatten = Side.SELL if self._entry_side is Side.BUY else Side.BUY
                self._entry_side = None
                self._bars_held = 0
                self._history.clear()
                return [self._order(flatten, ctx)]
            return None

        self._history.append((float(close), float(volume)))
        if len(self._history) < self.baseline_window + self.lookback:
            return None

        move_side = self._detect_move()
        if move_side is None:
            return None

        # Fade it: a fall was somebody selling for liquidity -> we buy.
        entry = Side.BUY if move_side == "down" else Side.SELL
        self._entry_side = entry
        self._bars_held = 0
        return [self._order(entry, ctx)]

    def _detect_move(self) -> Optional[str]:
        """``"up"``/``"down"`` for a large move on ordinary volume, else ``None``."""
        rows = list(self._history)
        baseline = rows[: self.baseline_window]
        formation = rows[self.baseline_window :]

        start_close = formation[0][0]
        end_close = formation[-1][0]
        if start_close <= 0:
            return None
        move = (end_close - start_close) / start_close
        if abs(move) < self.move_threshold:
            return None

        baseline_volume = sum(v for _, v in baseline) / len(baseline)
        formation_volume = sum(v for _, v in formation) / len(formation)
        if baseline_volume <= 0:
            # No trailing volume to compare against: the "was it confirmed?"
            # question has no answer here, and an unanswerable condition is
            # not a satisfied one.
            return None
        if formation_volume > self.volume_ratio_max * baseline_volume:
            return None

        return "down" if move < 0 else "up"

    def _order(self, side: Side, ctx: EventContext) -> Order:
        return Order(
            asset=self.asset,
            side=side,
            size=self.size,
            known_ts=ctx.known_ts,
            urgency=self.urgency,
        )
