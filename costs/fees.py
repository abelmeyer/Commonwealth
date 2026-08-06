"""Venue fee schedules: Kraken spot maker/taker tiers, Kalshi per-contract fees.

RULES §3 (binding): D1 uses the *current public maker/taker fee tier at entry
VIP level*; D3 uses *Kalshi's published fee schedule at time of trade*. The
account venue is Kraken (D-036 closed D-006: account venue = Kraken, recording
= Kraken spot from the home node).

Fee tiers here are a transcription of a public schedule, not a guess — but the
transcription has a date, and schedules change. The load-bearing row under
RULES §3 is the ENTRY tier (we start at $0 30-day volume); higher tiers are
included so the model degrades gracefully as volume grows, and must be
re-verified against the account's actual tier before any live use (SPEC §12).
"""
from __future__ import annotations

import math

#: Kraken Pro spot fee schedule, (min 30-day USD volume, maker bps, taker bps),
#: ascending. Transcribed 2026-08-06 from Kraken's published schedule
#: (kraken.com/features/fee-schedule, "Kraken Pro" spot tiers). The entry tier
#: — 25 bps maker / 40 bps taker — is the tier RULES §3 binds for backtests.
#: VERIFY against the live account's realized tier at first fill (SPEC §12);
#: any change that would LOWER modelled fees requires a dated RULES amendment.
KRAKEN_SPOT_FEE_TIERS: tuple[tuple[float, float, float], ...] = (
    (0, 25.0, 40.0),
    (10_000, 20.0, 35.0),
    (50_000, 14.0, 24.0),
    (100_000, 12.0, 22.0),
    (250_000, 10.0, 20.0),
    (500_000, 8.0, 18.0),
    (1_000_000, 6.0, 16.0),
    (2_500_000, 4.0, 14.0),
    (5_000_000, 2.0, 12.0),
    (10_000_000, 0.0, 10.0),
)

MAKER = "maker"
TAKER = "taker"


def kraken_spot_fee_bps(*, liquidity: str, volume_30d_usd: float = 0.0) -> float:
    """Kraken spot fee in bps for a fill.

    Args:
        liquidity: ``"maker"`` or ``"taker"``.
        volume_30d_usd: trailing 30-day traded volume in USD; defaults to 0
            (the entry tier — the tier RULES §3 fixes for all backtests until
            the account demonstrably sits higher).
    """
    if liquidity not in (MAKER, TAKER):
        raise ValueError(f"liquidity must be 'maker' or 'taker', got {liquidity!r}")
    if volume_30d_usd < 0:
        raise ValueError(f"volume_30d_usd must be >= 0, got {volume_30d_usd!r}")
    maker_bps, taker_bps = KRAKEN_SPOT_FEE_TIERS[0][1], KRAKEN_SPOT_FEE_TIERS[0][2]
    for floor, m_bps, t_bps in KRAKEN_SPOT_FEE_TIERS:
        if volume_30d_usd >= floor:
            maker_bps, taker_bps = m_bps, t_bps
        else:
            break
    return maker_bps if liquidity == MAKER else taker_bps


#: Kalshi's published general fee factor: trading fee = ceil_to_cent(
#: 0.07 × contracts × P × (1−P)) with P the price in dollars. Transcribed
#: 2026-08-06 from Kalshi's published fee schedule (kalshi.com/docs/
#: kalshi-fee-schedule.pdf). Some series carry a reduced factor (e.g. certain
#: index dailies) — model those explicitly via the ``factor`` argument when a
#: D3 strategy trades them, verified against the schedule at time of trade
#: (RULES §3 D3).
KALSHI_GENERAL_FEE_FACTOR: float = 0.07


def kalshi_trade_fee_usd(
    *,
    contracts: int,
    yes_price_cents: int,
    factor: float = KALSHI_GENERAL_FEE_FACTOR,
) -> float:
    """Kalshi trading fee in USD for one fill, rounded up to the next cent.

    ``fee = ceil_cents(factor × C × P × (1 − P))``, P in dollars ∈ (0.01, 0.99).
    The fee is largest at P = 0.50 and vanishes toward the extremes, matching
    Kalshi's published schedule. Maker fees are zero on general markets under
    the published schedule; this function prices the taker side.

    Args:
        contracts: number of contracts (≥ 1).
        yes_price_cents: fill price of the YES contract in integer cents
            [1, 99] (the recorder's canonical D3 price unit, SPEC §5).
        factor: fee factor; default the published general-market 0.07.
    """
    if contracts < 1:
        raise ValueError(f"contracts must be >= 1, got {contracts!r}")
    if not 1 <= yes_price_cents <= 99:
        raise ValueError(f"yes_price_cents must be in [1, 99], got {yes_price_cents!r}")
    if factor < 0:
        raise ValueError(f"factor must be >= 0, got {factor!r}")
    p = yes_price_cents / 100.0
    raw = factor * contracts * p * (1.0 - p)
    return math.ceil(raw * 100.0 - 1e-9) / 100.0
