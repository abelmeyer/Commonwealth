"""D2 cost model (SPEC §6 aggregate, via ``districts.protocol.CostModel``).

Wraps ``costs.aggregate.cost`` (Track H's implementation — imported, never
reimplemented, matching the crypto districts' cost stack) with Alpaca-paper
parameters instead of building a second cost engine. Alpaca's paper API is
commission-free, so ``maker_fee_bps``/``taker_fee_bps`` are set to an
explicit 0.0 override rather than a venue fee-tier lookup (``costs.aggregate.
AssetCostParams.fees()`` supports both paths; D2 uses the override path the
same way a venue with no ``costs.fees`` schedule would have to).

Every numeric default below is a labelled GUESS, same convention as
``costs.aggregate.DEFAULT_ASSET_PARAMS`` (D1): plausible large-cap magnitudes,
not measurements. D2 never accumulates live fills to calibrate against (SPEC
§4: "Never live in v1"), so unlike D1 there is no §12 recalibration path —
these guesses are what D2 costs will be until a manual literature-based
review revises them.

**Known simplification, stated rather than hidden**: SEC Section 31 fees and
FINRA TAF (small per-share regulatory pass-through fees Alpaca charges on
SELL orders only) are omitted. They are asymmetric (sell-only) and
``costs.aggregate.cost`` has no buy/sell side parameter — only maker/taker —
so modelling them precisely would mean either extending that shared function
(out of scope: not this track's file) or a side-channel adjustment here. At
current SEC/FINRA rates the fees are sub-0.1bps for typical position sizes,
negligible relative to the spread/impact terms already modelled; adding them
is a plausible follow-up once a real D2 backtest cares about basis points at
that scale.
"""
from __future__ import annotations

from typing import Dict, Mapping, Optional, Tuple

from costs.aggregate import AssetCostParams
from costs.aggregate import cost as _aggregate_cost

ALPACA = "ALPACA"

#: GUESS — default large/mid-cap US equity execution parameters. Spread and
#: ADV are far more dispersed cross-sectionally in equities than in D1's
#: three-symbol crypto universe; this is a single starting point, not a
#: claim that one number fits every D2 name. Override per-symbol via
#: ``D2CostModel(overrides={...})`` once real spread/ADV data exists.
DEFAULT_D2_PARAMS = AssetCostParams(
    venue=ALPACA,
    spread_bps_median=3.0,
    spread_bps_std=2.0,
    sigma_daily=0.02,
    adv_usd=50_000_000.0,
    maker_fee_bps=0.0,
    taker_fee_bps=0.0,
)


class _FallbackParams:
    """Mapping-like: explicit per-symbol overrides, else a shared default.

    Only the subset of the ``Mapping`` protocol ``costs.aggregate.cost``
    actually uses (``__contains__``, ``__getitem__``) — ``__contains__``
    always True since ``default`` covers every symbol.
    """

    def __init__(self, overrides: Mapping[str, AssetCostParams], default: AssetCostParams):
        self._overrides: Dict[str, AssetCostParams] = dict(overrides)
        self._default = default

    def __contains__(self, key: object) -> bool:
        return True

    def __getitem__(self, key: str) -> AssetCostParams:
        return self._overrides.get(key, self._default)


class D2CostModel:
    """``districts.protocol.CostModel`` for District 2 (paper, Alpaca)."""

    def __init__(
        self,
        overrides: Optional[Mapping[str, AssetCostParams]] = None,
        default: AssetCostParams = DEFAULT_D2_PARAMS,
    ) -> None:
        self._params = _FallbackParams(overrides or {}, default)

    def __call__(self, asset: str, size: float, urgency: float, tod: float) -> Tuple[float, float]:
        """SPEC §6 signature: ``tod`` is a UTC-day fraction in [0, 1)."""
        if not 0.0 <= tod < 1.0:
            raise ValueError(f"tod must be in [0, 1), got {tod!r}")
        hour = min(23, max(0, int(tod * 24)))
        estimate = _aggregate_cost(asset, size, urgency, hour, params=self._params)
        return estimate.bps_expected, estimate.bps_std
