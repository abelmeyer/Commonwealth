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
The default parameter table below is a set of **labelled guesses and
measurements** so the Arena has a working cost model on day one. Each field
names its source:

* spread level/dispersion and time-of-day multipliers → measured from OUR
  recorded Kraken spot book (``costs.calibrate.calibrate_asset_params``),
* σ and ADV → measured from our recorded trades,
* adverse selection → measured markouts on our fills (``costs.adverse``),
* impact Y → recalibrated only from our own live fills (SPEC §12, RULES §3 —
  a dated amendment).

Per RULES §3, any replacement that LOWERS modelled costs requires an
amendment justified independently of strategy performance. RULES Amendment 4
(2026-08-09, DECISIONS D-104) is that amendment for ``spread_bps_median``/
``spread_bps_std`` (all three D1 symbols) and ``sigma_daily`` (BTC-USD,
SOL-USD) — see :data:`DEFAULT_ASSET_PARAMS`'s docstring for the full
per-field provenance and ``costs.calibration_report`` for the mechanical
gate that produced these values.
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
    #: Median top-of-book spread in bps. MEASURED (all three D1 symbols) from
    #: the recorded Kraken book, applied under RULES Amendment 4 (2026-08-09,
    #: D-104): every symbol measured far tighter than the original guess,
    #: which Track V correctly withheld pending an amendment (RULES §3); the
    #: amendment is that authorization. See ``costs.calibration_report`` for
    #: the per-field gate and :data:`DEFAULT_ASSET_PARAMS` for provenance
    #: (window, row counts) per symbol.
    spread_bps_median: float
    #: 1-σ dispersion of the spread in bps. MEASURED, applied in lockstep
    #: with its paired median under the same Amendment 4 authorization — see
    #: above.
    spread_bps_std: float
    #: Daily volatility (fraction/day). MEASURED on all three D1 symbols:
    #: applied under the plain RULES §3 test where the measurement raised
    #: modelled cost (ETH-USD), applied under RULES Amendment 4 (D-104)
    #: elsewhere (BTC-USD, SOL-USD — measured lower than the guess).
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
    #: Out of Track V's scope by design (needs fills, not raw frames), and
    #: explicitly out of RULES Amendment 4's scope too — the amendment
    #: replaces only the spread/σ fields it names, and stays a deliberately
    #: pessimistic guess per RULES §3 until measured from our own live fills.
    maker_adverse_bps: Optional[float] = None
    #: Hour-of-day (UTC) multipliers on the spread terms, index 0–23. GUESS:
    #: flat 1.0. Track V found this NOT ESTIMABLE from ``fixtures/real/`` — a
    #: shared ~50.6h recorder gap leaves only two short bursts covering 4 of
    #: 24 UTC hours, not enough for an honest intraday shape. RULES Amendment
    #: 4 explicitly does not invent this value; it stays the flat guess.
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
#: Track V-calibrated (D-096/D-098) against ``fixtures/real/`` and, as of
#: 2026-08-09, RULES Amendment 4-applied (DECISIONS D-104, Track AQ) — see
#: ``costs.calibration_report`` for the measure-vs-guess-vs-apply table this
#: was generated from and the PR that introduced it. Regenerating this table
#: from the same fixture is byte-identical (``tests/calibration``):
#: ``costs.calibrate`` is a pure function of the committed parquet files, so
#: the only way these numbers change is the fixture window changing (a new
#: dated amendment/recalibration) or the estimator changing (a code review).
#:
#: Every field is one of four states, decided per RULES §3 ("costs may be
#: made MORE conservative at any time; making them LESS conservative
#: requires an amendment with justification independent of any strategy's
#: performance") and, where §3 alone withholds, per RULES Amendment 4 (which
#: names exactly which of the withheld fields it authorizes):
#:
#: * ``adv_usd`` — MEASURED and applied on all three symbols under the plain
#:   RULES §3 test (untouched by Amendment 4): the recorded value is smaller
#:   than the original guess on every symbol (thinner venue-local volume
#:   than assumed), which RAISES modelled impact cost (impact ~
#:   1/sqrt(ADV)) — conservative, so it ships freely.
#:     - BTC-USD: 56,950,916.78 (guess 150,000,000.00), from 29,622 trades
#:       (span 3d 09:45:16, 2026-08-05T19:33:31Z -> 2026-08-09T05:18:48Z).
#:     - ETH-USD: 28,332,503.15 (guess 60,000,000.00), from 13,967 trades
#:       (span 3d 09:45:25, 2026-08-05T19:33:37Z -> 2026-08-09T05:19:03Z).
#:     - SOL-USD: 8,660,019.95 (guess 30,000,000.00), from 9,262 trades
#:       (span 3d 09:45:33, 2026-08-05T19:33:31Z -> 2026-08-09T05:19:04Z).
#: * ``sigma_daily`` — MEASURED on all three symbols, from the same
#:   trades/spans as ``adv_usd`` above (1s-grid log-return std, outage-gap
#:   excluded per ``costs.calibrate``'s ``max_gap``).
#:     - BTC-USD: 0.021303129511102307 (guess 0.03) — LOWER than guess;
#:       applied under RULES Amendment 4 (D-104), not the plain §3 test.
#:     - ETH-USD: 0.046709888335696254 (guess 0.04) — HIGHER than guess;
#:       applied under the plain RULES §3 test (conservative on its own).
#:     - SOL-USD: 0.05916955170080071 (guess 0.06) — LOWER than guess;
#:       applied under RULES Amendment 4 (D-104), not the plain §3 test.
#: * ``spread_bps_median`` / ``spread_bps_std`` — measured on all three, but
#:   SHIPPED MEASURED ON SOL-USD ONLY. RULES Amendment 5 (2026-08-09, D-117)
#:   rescinded the BTC/ETH adoption: the fill-sim validation (Track AY, #96,
#:   D-114) proved the recorded book stream is depth-capped at 3 levels with
#:   no removal events, so long reconstructions accumulate stale levels and
#:   cross — the calibrator's crossed-state filter silently kept only 9/200
#:   (BTC) and 3/200 (ETH) samples, a non-random minority clustered just
#:   after snapshots. Those two symbols ship the pre-registered guesses
#:   again until a post-recorder-fix recalibration the AY harness scores
#:   VALIDATED. SOL's reconstruction was independently validated coherent
#:   (192/200 survive), so its Amendment 4 adoption stands. The pair always
#:   ships from the same window (paired rule in ``costs.calibration_report``).
#:   Historical measured values, for the record (fixture window above):
#:     - BTC-USD: median 0.015448560541525316, std 0.05699611067112618
#:       (guesses 2.0 / 1.5), from 90,249 book rows / 74,163 unique
#:       timestamps (span 2d 04:16:06, 2026-08-07T01:03:00Z ->
#:       2026-08-09T05:19:07Z).
#:     - ETH-USD: median 0.05231753605327444, std 0.1208208308706256
#:       (guesses 3.0 / 2.0), from 195,562 book rows / 122,364 unique
#:       timestamps (span 2d 04:15:45, 2026-08-07T01:03:22Z ->
#:       2026-08-09T05:19:07Z).
#:     - SOL-USD: median 1.375988992088767, std 0.5869085089457681 (guesses
#:       5.0 / 3.0), from 45,606 book rows / 41,982 unique timestamps (span
#:       2d 03:20:06, 2026-08-07T01:59:06Z -> 2026-08-09T05:19:12Z).
#: * ``tod_spread_mult`` — NOT ESTIMABLE on all three, unchanged by Amendment
#:   4 (which explicitly does not invent it): the ``fixtures/real/`` book_l2
#:   window has a shared ~50.6h recorder gap leaving only two short bursts
#:   (~1.7h combined) touching hours {1,2,4,5} UTC of 24 — stays the flat 1.0
#:   guess.
#: * ``maker_adverse_bps`` — out of scope for both Track V and Amendment 4
#:   (needs fills, not raw frames); stays the pessimistic half-spread-giveback
#:   guess (``None``, RULES §3) on all three symbols.
DEFAULT_ASSET_PARAMS: Mapping[str, AssetCostParams] = {
    # BTC/ETH spread pair: pre-registered GUESSES again, per RULES Amendment 5
    # (2026-08-09, D-117) — Amendment 4's measured values (BTC 0.0154/0.0570,
    # ETH 0.0523/0.1208) were rescinded because the book stream feeding the
    # calibration is depth-capped without removal events (Track AY, D-114):
    # the crossed-state filter silently kept only 9/200 and 3/200 samples, a
    # non-random minority, and the error's direction flatters backtests.
    # Re-adopt only from a post-fix recalibration the AY harness scores
    # VALIDATED. sigma_daily/adv_usd are trades-measured and unaffected.
    "BTC-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=2.0, spread_bps_std=1.5,
        sigma_daily=0.021303129511102307, adv_usd=56_950_916.779382065,
    ),
    "ETH-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=3.0, spread_bps_std=2.0,
        sigma_daily=0.046709888335696254, adv_usd=28_332_503.151009273,
    ),
    # SOL-USD keeps its Amendment 4 measured pair: its reconstruction was
    # independently validated coherent (98.4% clean; the taker model
    # reproduces 248 real orders on it to floating-point noise — #96).
    "SOL-USD": AssetCostParams(
        venue=KRAKEN, spread_bps_median=1.375988992088767, spread_bps_std=0.5869085089457681,
        sigma_daily=0.05916955170080071, adv_usd=8_660_019.952016838,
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
