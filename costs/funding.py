"""Funding accrual over a holding period, from recorded funding frames.

SPEC §6: *"maker/taker tiers, 8h (or venue-specific) funding accrual"*. The
venue cadence is whatever the recorded frame contains — accrual sums the
actual recorded events inside the holding window, so an 8h venue accrues
three times a day and a 1h venue twenty-four times, with no hardcoded cadence.

Venue notes:

* **Kraken spot (the current D1 venue, D-036) has no funding** — spot carries
  no perpetual funding leg. Callers pass an empty funding frame and accrue
  zero. This module exists because SPEC §5/§104 brings funding back with the
  Kraken Derivatives US connector (~Phase 4), and the Arena's cost interface
  should not change when it does.
* Sign convention: a **positive funding rate means longs pay shorts** (the
  near-universal perp convention). Accrued cost is reported positive-is-cost
  for the given position side.

Timestamp note (deliberate, and worth being explicit about in this codebase):
accrual selects events by ``event_ts``, not ``known_ts``. Funding is a
realized cash flow charged at the venue's clock — the exchange debits the
account at the funding timestamp whether or not our feed had delivered the
message yet. Using ``known_ts`` here would misstate actual PnL. The
two-timestamp rule governs *decision features*; this is *accounting* of an
outcome, the same category as a fill. No decision may be conditioned on a
funding rate before its ``known_ts`` — that constraint lives with feature
code, not here.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import require_single_instrument, require_utc_timestamp

LONG = "long"
SHORT = "short"


@dataclass(frozen=True)
class FundingAccrual:
    """Funding accrued over a holding window. Positive = cost to the position."""

    total_usd: float
    bps_of_notional: float
    n_events: int


def accrue_funding(
    funding_df: pd.DataFrame,
    *,
    position: str,
    notional_usd: float,
    entry_ts: pd.Timestamp,
    exit_ts: pd.Timestamp,
    validate: bool = True,
) -> FundingAccrual:
    """Accrue funding for a position held over ``(entry_ts, exit_ts]``.

    Args:
        funding_df: recorded funding frame (``FUNDING_SCHEMA``), one instrument.
            Empty frame (e.g. any spot venue) accrues zero.
        position: ``"long"`` or ``"short"``.
        notional_usd: position notional the venue applies the rate to. Held
            constant over the window — a simplification appropriate for the
            short holding periods the Arena models; replaced by per-event
            mark-to-market notional when live fills exist (SPEC §12).
        entry_ts / exit_ts: tz-aware UTC window bounds. Events with
            ``entry_ts < event_ts <= exit_ts`` accrue (you pay a funding event
            you hold *through*, not the one printing the instant you enter).
        validate: run the pandera schema on entry.
    """
    if position not in (LONG, SHORT):
        raise ValueError(f"position must be 'long' or 'short', got {position!r}")
    if notional_usd < 0:
        raise ValueError(f"notional_usd must be >= 0, got {notional_usd!r}")
    entry_ts = require_utc_timestamp(entry_ts, "entry_ts")
    exit_ts = require_utc_timestamp(exit_ts, "exit_ts")
    if exit_ts < entry_ts:
        raise ValueError(f"exit_ts {exit_ts} precedes entry_ts {entry_ts}")
    if validate and not funding_df.empty:
        funding_df = S.validate(S.CHANNEL_FUNDING, funding_df)
    require_single_instrument(funding_df, "funding_df")

    if funding_df.empty:
        return FundingAccrual(total_usd=0.0, bps_of_notional=0.0, n_events=0)

    window = funding_df[
        (funding_df[S.EVENT_TS] > entry_ts) & (funding_df[S.EVENT_TS] <= exit_ts)
    ]
    sign = 1.0 if position == LONG else -1.0  # positive rate: longs pay
    total = float((window[S.FUNDING_RATE] * notional_usd * sign).sum())
    bps = total / notional_usd * 1e4 if notional_usd > 0 else 0.0
    return FundingAccrual(total_usd=total, bps_of_notional=bps, n_events=len(window))
