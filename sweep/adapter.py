"""Bridge from the real cost stack (``costs.aggregate.cost``) to the Arena.

The two packages agree on ``(bps_expected, bps_std)`` but differ on two
arguments, so a naive ``cost_model=costs.cost`` would silently misprice
every fill:

* **size** — ``arena.Engine`` passes ``Order.size`` in ASSET UNITS;
  ``costs.cost`` wants USD notional (the units of ``adv_usd``). The adapter
  converts via a caller-supplied ``notional_per_unit`` reference price per
  asset. A static reference price is an approximation: fees and spread are
  in bps (size-independent), so the only term it skews is the √-impact and
  the fee-tier lookup — documented here rather than hidden.
* **tod** — the Engine passes time-of-day as a fraction of the UTC day in
  [0, 1); ``costs.cost`` wants the int hour 0–23.

Track K owns the production wiring of ``costs`` into ``arena``; this adapter
is sweep-local so the harness can run every cell against the REAL cost model
today (Track J charter) without editing either package. When Track K's wiring
lands, the harness can switch to it and this module shrinks or dies.
"""
from __future__ import annotations

from typing import Mapping, Tuple

from costs.aggregate import AssetCostParams, cost as aggregate_cost


def arena_cost_model(
    asset_params: Mapping[str, AssetCostParams],
    notional_per_unit: Mapping[str, float],
):
    """Wrap ``costs.cost`` into the ``arena.CostModel`` protocol.

    Args:
        asset_params: per-asset cost parameters, keyed by the asset names the
            strategy's orders will use (e.g. ``costs.aggregate.DEFAULT_ASSET_PARAMS``
            for the D1 universe, or explicit params for synthetic assets).
        notional_per_unit: USD reference price per asset unit, used only to
            convert order size (units) into the notional ``costs.cost``
            prices impact and fee tiers against.

    Returns:
        A callable ``(asset, size, urgency, tod) -> (bps_expected, bps_std)``
        matching ``arena.costs.CostModel``.
    """
    missing = sorted(set(asset_params) - set(notional_per_unit))
    if missing:
        raise ValueError(f"notional_per_unit missing assets {missing}")
    bad = {a: p for a, p in notional_per_unit.items() if not p > 0}
    if bad:
        raise ValueError(f"notional_per_unit must be > 0, got {bad}")

    def model(asset: str, size: float, urgency: float, tod: float) -> Tuple[float, float]:
        if not 0.0 <= tod < 1.0:
            raise ValueError(f"tod must be a day-fraction in [0, 1), got {tod!r}")
        hour = min(23, int(tod * 24.0))
        estimate = aggregate_cost(
            asset,
            size * notional_per_unit[asset],
            urgency,
            hour,
            params=asset_params,
        )
        return estimate.bps_expected, estimate.bps_std

    return model
