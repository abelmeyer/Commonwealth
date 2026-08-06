"""Trivial fake cost model for arena tests (SPEC §6 injected-callable contract).

Track H builds the real cost stack (``costs/``); arena tests only need
something that satisfies ``cost(asset, size, urgency, tod) -> (bps_expected,
bps_std)`` predictably, per the Track G charter ("a trivial fake is what you
test against").
"""
from __future__ import annotations

from typing import List, Tuple


class FixedCostModel:
    """Always returns the same (bps_expected, bps_std); records every call."""

    def __init__(self, bps_expected: float = 5.0, bps_std: float = 1.0) -> None:
        self.bps_expected = bps_expected
        self.bps_std = bps_std
        self.calls: List[Tuple[str, float, float, float]] = []

    def __call__(self, asset: str, size: float, urgency: float, tod: float) -> Tuple[float, float]:
        self.calls.append((asset, size, urgency, tod))
        return self.bps_expected, self.bps_std


def zero_cost_model(asset: str, size: float, urgency: float, tod: float) -> Tuple[float, float]:
    """No slippage — fills land exactly on the reference price."""
    return 0.0, 0.0
