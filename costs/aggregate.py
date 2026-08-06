"""The SPEC §6 aggregate: ``cost(asset, size, urgency, tod) -> (bps_expected, bps_std)``.

Composition (per one-way execution of ``size`` USD notional):

* **taker leg** = taker fee + half-spread (time-of-day scaled) + √-impact
* **maker leg** = maker fee − half-spread earned + adverse selection + √-impact
* ``bps_expected`` = urgency-weighted blend of the two legs; ``urgency`` ∈
  [0, 1] is the probability the strategy crosses the spread (1 = pure taker,
  0 = pure passive).
* ``bps_std`` combines spread variability with impact-prefactor uncertainty
  (independent, added in quadrature).

Impact appears in both legs deliberately: the square-root law prices the
parent order's footprint, which does not disappear by resting passively —
what changes passively is the spread term and the adverse-selection term.

Parameter provenance — the honest part
--------------------------------------
The default parameter table below is a set of **labelled guesses** so the
Arena has a working cost model on day one. Each guess names its replacement:

* spread level/dispersion and time-of-day multipliers → measured from OUR
  recorded Kraken spot book (``costs.calibrate.calibrate_asset_params``),
* σ and ADV → measured from our recorded trades,
* adverse selection → measured markouts on our fills (``costs.adverse``),
* impact Y → recalibrated only from our own live fills (SPEC §12, RULES §3 —
  a dated amendment).

Per RULES §3, any replacement that LOWERS modelled costs requires an
amendment justified independently of strategy performance.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, NamedTuple, Optional

from costs.fees import MAKER, TAKER, kraken_spot_fee_bps
from costs.impact import impact_bps

KRAKEN = "kraken"

#: GUESS — relative 1-σ uncertainty on the impact term, standing in for the
#: spread of Y estimates across the literature (~0.4–1.0 around our 1.0, i.e.
#: roughly ±50%). Replaced by: the residual dispersion of predicted-vs-realized
#: impact on our own live fills (SPEC §12 attribution table).
IMPACT_REL_UNCERTAINTY: float = 0.5

_FLAT_TOD = tuple(1.0 for _ in range(24))


@dataclass(frozen=True)
class AssetCostParams:
    """Per-asset inputs to the aggregate cost function.

    Every numeric default in :data:`DEFAULT_ASSET_PARAMS` built from this
    class is a GUESS unless stated otherwise; see the module docstring for
    what replaces each one.
    """

    venue: str
    #: Median top-of-book spread in bps — GUESS until measured from our
    #: recorded book via ``costs.calibrate``.
    spread_bps_median: float
    #: 1-σ dispersion of the spread in bps — GUESS until measured likewise.
    spread_bps_std: float
    #: Daily volatility (fraction/day) — GUESS until measured from recorded trades.
    sigma_daily: float
    #: Average daily traded value on OUR venue, USD — GUESS until measured
    #: from recorded trades (impact is venue-local; global volume overstates it).
    adv_usd: float
    #: Expected adverse-selection cost of a passive fill, bps. None (default)
    #: applies the half-spread heuristic: a passive fill from uninformed flow
    #: roughly breaks even, so the earned half-spread is assumed given back to
    #: informed takers — a GUESS that deliberately zeroes the maker's spread
    #: edge until measured markouts (``costs.adverse`` on our fills) replace it.
    maker_adverse_bps: Optional[float] = None
    #: Hour-of-day (UTC) multipliers on the spread terms, index 0–23. GUESS:
    #: flat 1.0 — we know liquidity has an intraday shape but refuse to invent
    #: one; replaced by hourly spread medians from our recorded book.
    tod_spread_mult: tuple[float, ...] = _FLAT_TOD
    #: Trailing 30-day volume for fee-tier lookup. 0 = entry tier, the tier
    #: RULES §3 binds for backtests. Not a guess — a pessimistic floor.
    fee_volume_30d_usd: float = 0.0
    #: Explicit fee override for venues without a schedule in ``costs.fees``;
    #: leave None on Kraken (tier lookup applies).
    maker_fee_bps: Optional[float] = None
    taker_fee_bps: Optional[float] = None

    def __post_init__(self) -> None:
        if len(self.tod_spread_mult) != 24:
            raise ValueError(
                f"tod_spread_mult needs 24 hourly entries, got {len(self.tod_spread_mult)}"
            )

    def fees(self) -> tuple[float, float]:
        """(maker_bps, taker_bps) for this asset's venue and volume tier."""
        if self.maker_fee_bps is not None and self.taker_fee_bps is not None:
            return self.maker_fee_bps, self.taker_fee_bps
        if self.venue == KRAKEN:
            return (
                kraken_spot_fee_bps(liquidity=MAKER, volume_30d_usd=self.fee_volume_30d_usd),
                kraken_spot_fee_bps(liquidity=TAKER, volume_30d_usd=self.fee_volume_30d_usd),
            )
        raise ValueError(
            f"no fee schedule for venue {self.venue!r}; set maker_fee_bps/taker_fee_bps explicitly"
        )


class CostEstimate(NamedTuple):
    """SPEC §6 return shape — a 2-tuple with named fields."""

    bps_expected: float
    bps_std: float


#: Day-one parameter table for the D1 universe on Kraken spot (D-036). Every
#: number below is a GUESS in the sense defined above — plausible magnitudes
#: from public Kraken market pages as of 2026-08-06, NOT measurements — and
#: exists so the aggregate is runnable before calibration data accumulates.
#: Replace via ``costs.calibrate.calibrate_asset_params`` on recorded frames,
#: then live fills (SPEC §12). Spreads are set toward the wide end on purpose
#: (RULES §3: conservative-only drift without an amendment).
DEFAULT_ASSET_PARAMS: Mapping[str, AssetCostParams] = {
    "BTC-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=2.0, spread_bps_std=1.5,
        sigma_daily=0.03, adv_usd=150_000_000.0,
    ),
    "ETH-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=3.0, spread_bps_std=2.0,
        sigma_daily=0.04, adv_usd=60_000_000.0,
    ),
    "SOL-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=5.0, spread_bps_std=3.0,
        sigma_daily=0.06, adv_usd=30_000_000.0,
    ),
}


def cost(
    asset: str,
    size: float,
    urgency: float,
    tod: int,
    *,
    params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
) -> CostEstimate:
    """Expected one-way execution cost and its uncertainty, in bps of notional.

    The SPEC §6 aggregate. Pure: everything venue- or asset-specific comes in
    through ``params``.

    Args:
        asset: key into ``params`` (e.g. ``"BTC-USD"``).
        size: order notional in USD (same units as the params' ``adv_usd``).
        urgency: probability mass on crossing the spread, ∈ [0, 1];
            1 = immediate taker, 0 = fully passive maker.
        tod: hour of day UTC, 0–23, selecting the spread multiplier.
        params: per-asset parameter table; defaults to the labelled-guess
            day-one table :data:`DEFAULT_ASSET_PARAMS`.

    Returns:
        :class:`CostEstimate` — a ``(bps_expected, bps_std)`` named 2-tuple.
    """
    if asset not in params:
        raise KeyError(f"unknown asset {asset!r}; have {sorted(params)}")
    if not size > 0:
        raise ValueError(f"size must be > 0 (USD notional), got {size!r}")
    if not 0.0 <= urgency <= 1.0:
        raise ValueError(f"urgency must be in [0, 1], got {urgency!r}")
    if not (isinstance(tod, int) and 0 <= tod <= 23):
        raise ValueError(f"tod must be an int hour 0-23 UTC, got {tod!r}")

    p = params[asset]
    tod_mult = p.tod_spread_mult[tod]
    half_spread = p.spread_bps_median * tod_mult / 2.0
    adverse = p.maker_adverse_bps if p.maker_adverse_bps is not None else half_spread
    maker_fee, taker_fee = p.fees()
    imp = impact_bps(sigma_daily=p.sigma_daily, order_notional=size, adv_notional=p.adv_usd)

    taker_leg = taker_fee + half_spread + imp
    maker_leg = maker_fee - half_spread + adverse + imp
    expected = urgency * taker_leg + (1.0 - urgency) * maker_leg

    spread_term = p.spread_bps_std * tod_mult / 2.0
    std = math.sqrt(spread_term**2 + (IMPACT_REL_UNCERTAINTY * imp) ** 2)
    return CostEstimate(bps_expected=expected, bps_std=std)
