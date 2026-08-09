"""Reversal family (SPEC §7): slate hypothesis H3, liquidation-cascade reversal.

H7 (short-term reversal, volume-conditioned) is also reversal-family but is
registered as D2 (US equities, cross-sectional); no D2 data pipeline exists
(D-063 deferral), so implementing it here against crypto events would be
evaluating a different hypothesis than the one registered. It is noted in
the PR, not silently skipped.
"""
from tributes.reversal.liquidation_cascade_reversal import (
    LiquidationCascadeReversalStrategy,
)

__all__ = ["LiquidationCascadeReversalStrategy"]
