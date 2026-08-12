"""The cost stack (SPEC §6) — pure functions over recorded book/trade frames.

SPEC calls this the highest-signal component of the project: a cost model that
is quietly too optimistic makes losing strategies look profitable, and nothing
downstream can tell the difference. Accordingly, every module here follows the
same discipline:

* **Pure functions over schema-validated frames.** Inputs are pandas frames
  validated against ``cornucopia.recorder.schemas`` (the recorder's canonical
  contract). No I/O, no hidden state, no live-venue calls.
* **Two-timestamp rule.** Every point-in-time lookup (book state, mids for
  markouts, maker queue consumption) is as-of a ``known_ts`` cutoff — the time
  we could first have known the data — never ``event_ts`` alone.
* **Guesses are labelled.** Any parameter that is a guess says so in its
  docstring and names the data that replaces it (our own recorded book, and —
  for impact Y and adverse selection — our own live fills, SPEC §12). Under
  RULES §3, guesses may be made MORE conservative at any time; making them
  LESS conservative requires a dated amendment.

Public surface::

    from costs import cost                      # SPEC §6 aggregate
    from costs.taker import simulate_taker_fill
    from costs.maker import simulate_maker_fill
    from costs.impact import impact_bps
    from costs.fees import kraken_spot_fee_bps, kalshi_trade_fee_usd
    from costs.funding import accrue_funding
    from costs.adverse import post_fill_markout, markout_summary
    from costs.calibrate import calibrate_asset_params
"""
from __future__ import annotations

from costs.adverse import ADVERSE_HORIZONS_S, Markout, markout_summary, post_fill_markout
from costs.aggregate import (
    DEFAULT_ASSET_PARAMS,
    AssetCostParams,
    CostEstimate,
    ModelledRebateWarning,
    NegativeCostError,
    cost,
)
from costs.book import BookState, book_state, mid_asof
from costs.calibrate import calibrate_asset_params
from costs.fees import KRAKEN_SPOT_FEE_TIERS, kalshi_trade_fee_usd, kraken_spot_fee_bps
from costs.funding import FundingAccrual, accrue_funding
from costs.impact import Y_SQRT_IMPACT, impact_bps
from costs.maker import MakerFill, simulate_maker_fill
from costs.taker import TakerFill, simulate_taker_fill

__all__ = [
    "ADVERSE_HORIZONS_S",
    "AssetCostParams",
    "BookState",
    "CostEstimate",
    "DEFAULT_ASSET_PARAMS",
    "FundingAccrual",
    "KRAKEN_SPOT_FEE_TIERS",
    "MakerFill",
    "Markout",
    "ModelledRebateWarning",
    "NegativeCostError",
    "TakerFill",
    "Y_SQRT_IMPACT",
    "accrue_funding",
    "book_state",
    "calibrate_asset_params",
    "cost",
    "impact_bps",
    "kalshi_trade_fee_usd",
    "kraken_spot_fee_bps",
    "markout_summary",
    "mid_asof",
    "post_fill_markout",
    "simulate_maker_fill",
    "simulate_taker_fill",
]
