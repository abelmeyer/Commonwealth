"""Square-root market impact: cost ≈ σ · Y · √(Q / ADV)  (SPEC §6, RULES §3).

The square-root law is the most replicated empirical regularity in market
microstructure: the price impact of a metaorder of size Q grows with the
square root of its size relative to daily volume, scaled by daily volatility,
with a dimensionless prefactor Y of order one across venues and asset classes.

Literature for the initialization of Y (cited per the Track H charter):

* Tóth, Lempérière, Deremble, de Lataillade, Kockelkoren & Bouchaud (2011),
  "Anomalous price impact and the critical nature of liquidity in financial
  markets", *Physical Review X* 1, 021006 — Y ≈ 0.5 on futures (CFM data).
* Almgren, Thum, Hauptmann & Li (2005), "Direct estimation of equity market
  impact", *Risk* 18(7) — US equities; prefactor of comparable magnitude
  (their functional form differs slightly; the √-scaling is the robust part).
* Zarinelli, Treccani, Farmer & Lillo (2015), "Beyond the square root:
  evidence for logarithmic dependence of market impact on size and
  participation rate" — Y in the ~0.4–0.8 band across a large broker dataset.

The literature band is roughly Y ∈ [0.4, 1.0]. We initialize at the TOP of
that band (see ``Y_SQRT_IMPACT``) because RULES §3 permits conservative-only
drift: an overestimate of impact can be walked down with evidence; an
underestimate silently flatters every backtest.
"""
from __future__ import annotations

import math

#: GUESS — dimensionless square-root-law prefactor, initialized from the
#: literature above at the conservative top of the reported band (crypto spot
#: measurements typically land near the futures value of ~0.5, so 1.0 is a
#: deliberate ~2x safety margin). Replaced by: recalibration from OUR OWN live
#: fills on the venue we trade (SPEC §12); per RULES §3 that recalibration is
#: a dated amendment, not a code edit.
Y_SQRT_IMPACT: float = 1.0


def impact_bps(
    *,
    sigma_daily: float,
    order_notional: float,
    adv_notional: float,
    y: float = Y_SQRT_IMPACT,
) -> float:
    """Expected impact cost of a metaorder, in basis points of notional.

    ``cost_fraction = y * sigma_daily * sqrt(Q / ADV)``, returned × 1e4.

    Args:
        sigma_daily: daily volatility as a fraction (0.03 = 3%/day).
        order_notional: metaorder size Q, in the same currency units as
            ``adv_notional`` (we use USD notional throughout the stack).
        adv_notional: average daily traded value of the instrument on the
            venue we trade (not global volume — impact is venue-local).
        y: prefactor, default :data:`Y_SQRT_IMPACT`.

    Returns:
        Expected impact in bps (≥ 0). Impact applies to both taker and maker
        executions of the same metaorder — it prices the information/pressure
        of the parent order, not the fill mechanics.
    """
    if sigma_daily < 0:
        raise ValueError(f"sigma_daily must be >= 0, got {sigma_daily!r}")
    if order_notional < 0:
        raise ValueError(f"order_notional must be >= 0, got {order_notional!r}")
    if adv_notional <= 0:
        raise ValueError(f"adv_notional must be > 0, got {adv_notional!r}")
    if y < 0:
        raise ValueError(f"y must be >= 0, got {y!r}")
    return y * sigma_daily * math.sqrt(order_notional / adv_notional) * 1e4
