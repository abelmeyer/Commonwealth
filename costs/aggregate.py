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
    class is either a GUESS or a MEASURED value (from Track V calibration
    against ``fixtures/real/``, gated by RULES §3 — see
    :data:`DEFAULT_ASSET_PARAMS`'s docstring and ``costs.calibration_report``
    for the per-field, per-symbol decision).
    """

    venue: str
    #: Median top-of-book spread in bps. GUESS (all three D1 symbols): Track
    #: V measured this from the recorded book but every symbol measured
    #: tighter than the guess, which would lower modelled cost — withheld
    #: pending a RULES §3 amendment. See ``costs.calibration_report``.
    spread_bps_median: float
    #: 1-σ dispersion of the spread in bps. GUESS, withheld alongside its
    #: paired median — see above.
    spread_bps_std: float
    #: Daily volatility (fraction/day). MEASURED from recorded trades where
    #: that raises modelled cost (ETH-USD); GUESS elsewhere (BTC-USD,
    #: SOL-USD measured lower than the guess, withheld per RULES §3).
    sigma_daily: float
    #: Average daily traded value on OUR venue, USD (impact is venue-local;
    #: global volume overstates it). MEASURED from recorded trades on all
    #: three D1 symbols — every symbol measured smaller than the guess,
    #: which raises modelled impact cost, so all three applied freely.
    adv_usd: float
    #: Expected adverse-selection cost of a passive fill, bps. None (default)
    #: applies the half-spread heuristic: a passive fill from uninformed flow
    #: roughly breaks even, so the earned half-spread is assumed given back to
    #: informed takers — a GUESS that deliberately zeroes the maker's spread
    #: edge until measured markouts (``costs.adverse`` on our fills) replace it.
    #: Out of Track V's scope by design (needs fills, not raw frames).
    maker_adverse_bps: Optional[float] = None
    #: Hour-of-day (UTC) multipliers on the spread terms, index 0–23. GUESS:
    #: flat 1.0. Track V found this NOT ESTIMABLE from ``fixtures/real/`` — a
    #: shared ~50.6h recorder gap leaves only two short bursts covering 4 of
    #: 24 UTC hours, not enough for an honest intraday shape.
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


#: Day-one parameter table for the D1 universe on Kraken spot (D-036),
#: Track V-calibrated (D-096/D-098) against ``fixtures/real/`` — see
#: ``costs.calibration_report`` for the measure-vs-guess-vs-apply table this
#: was generated from and the PR that introduced it.
#:
#: Every field is one of three states, decided per RULES §3 ("costs may be
#: made MORE conservative at any time; making them LESS conservative
#: requires an amendment with justification independent of any strategy's
#: performance" — a worker session cannot author that amendment, so it can
#: only ever apply a measurement that raises modelled cost):
#:
#: * ``adv_usd`` — MEASURED and applied on all three symbols: the recorded
#:   value is smaller than the original guess on every symbol (thinner
#:   venue-local volume than assumed), which RAISES modelled impact cost
#:   (impact ~ 1/sqrt(ADV)) — conservative, so it ships freely.
#: * ``sigma_daily`` — MEASURED and applied only where it raises cost
#:   (ETH-USD: 0.0467 > guess 0.04). BTC-USD (0.0213 < 0.03) and SOL-USD
#:   (0.0592 < 0.06) measured LOWER than the guess and stay GUESS, pending
#:   a RULES §3 amendment.
#: * ``spread_bps_median`` / ``spread_bps_std`` — MEASURED on all three
#:   (from ~74k-195k reconstructed book states each) but every symbol
#:   measured far tighter than the guess (e.g. BTC-USD: 0.015 bps vs. guess
#:   2.0 bps) — applying it would lower modelled cost, so all six values
#:   stay GUESS pending the same amendment. (The pair is withheld together
#:   even where one component alone might read as conservative, so the
#:   shipped median/std always come from the same window.)
#: * ``tod_spread_mult`` — NOT ESTIMABLE on all three: the ``fixtures/real/``
#:   book_l2 window has a shared ~50.6h recorder gap leaving only two short
#:   bursts (~1.7h combined) touching hours {1,2,4,5} UTC of 24 — stays the
#:   flat 1.0 guess.
DEFAULT_ASSET_PARAMS: Mapping[str, AssetCostParams] = {
    "BTC-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=2.0, spread_bps_std=1.5,
        sigma_daily=0.03, adv_usd=56_950_916.779382065,
    ),
    "ETH-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=3.0, spread_bps_std=2.0,
        sigma_daily=0.046709888335696254, adv_usd=28_332_503.151009273,
    ),
    "SOL-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=5.0, spread_bps_std=3.0,
        sigma_daily=0.06, adv_usd=8_660_019.952016838,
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
