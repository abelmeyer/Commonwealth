"""Tributes: the pre-registered hypothesis slate (RULES §4) as code.

Each subpackage is one SPEC §7 family and holds the Strategy implementations
and draft manifests for the slate hypotheses in that family. The slate is
BINDING: every strategy here implements its hypothesis exactly as registered
in RULES §4 (+ Amendment 1), never "improved". Strategies compute on the
Arena's ``EventContext`` only — there is no other input, by construction
(D-069) — and none of them has ever seen real recorded data: evaluating a
slate hypothesis against real data is the funnel's job, spends a real MLflow
trial, and is operator-gated.

Slate accounting (all ten registered hypotheses):

======  =============================================  ==========  =========================
id      hypothesis                                     family      status here
======  =============================================  ==========  =========================
H1      cross-sectional funding carry (D1)             carry       IMPLEMENTED — needs
                                                                   funding data we do not
                                                                   record yet (Kraken spot
                                                                   has no funding; perp
                                                                   connector ~Phase 4)
H2      order-flow imbalance, CKS (D1)                 microstructure  IMPLEMENTED
H3      liquidation-cascade reversal (D1)              reversal    IMPLEMENTED, manifest
                                                                   T-0004 — but NOT YET
                                                                   RUNNABLE: cascade detected
                                                                   from its trade signature (no
                                                                   liquidation feed exists on
                                                                   Kraken spot), and the
                                                                   recorded tape contains ZERO
                                                                   events at the registered
                                                                   thresholds. The volume and
                                                                   one-sidedness legs fire
                                                                   constantly; the 0.5%
                                                                   displacement leg never does
                                                                   (best co-occurring
                                                                   displacement 11-20 bps over
                                                                   ~18h/symbol of calm tape).
                                                                   Needs a stress episode or
                                                                   the Phase 4 perp connector,
                                                                   NOT a looser detector. See
                                                                   the manifest's Runnability
                                                                   section.
H4      cross-venue lead-lag (D1)                      momentum    IMPLEMENTED — needs a
                                                                   second venue's feed we do
                                                                   not record yet (D-036:
                                                                   Kraken only; H4 was
                                                                   registered expecting null
                                                                   after fees)
H5      residual momentum (D2)                         momentum    NOT implementable: no D2
                                                                   pipeline (D-063 deferral),
                                                                   needs factor model (Ph. 7)
H6      PEAD, liquidity-conditioned (D2)               momentum    NOT implementable: needs
                                                                   D2 prices + EDGAR earnings
                                                                   surprises
H7      short-term reversal, volume-conditioned (D2)   reversal    NOT implementable: D2
                                                                   cross-sectional; no D2 data
H8      event-market calibration edges (D3)            calibration Different family — not in
                                                                   this charter (AS/AT)
H9      13F cloning event study (D2)                   event       Different family — not in
                                                                   this charter (AS/AT)
H10     Kronos forecast signal (D1)                    (none —     Not in this charter; gated
                                                       ML signal)  by Amendment 1 constraints
======  =============================================  ==========  =========================

The vol family (``tributes/vol/``) is EMPTY: the registered slate contains no
vol-family hypothesis, and RULES §4 forbids adding one except by dated
amendment BEFORE any related data analysis. See ``tributes/vol/__init__.py``.

Manifest IDs follow the PROGRESS.md Phase 3 reservations (T-0001 funding
carry, T-0002 OFI); T-0003 stays reserved for H5 residual momentum, so H3
took T-0004. There is exactly ONE manifest per slate hypothesis — a second
file for a hypothesis that already has one would make intake ambiguous
about which document is the pre-registration. All manifests here are
status ``draft`` — nothing in this package registers, counts a trial, or
reads a fixture.

Runnability is tracked in the table above and argued in each manifest.
It is a separate question from "implemented": H2 is both implemented and
runnable and is the project's first trial; H3 is implemented, and its only
input (trade prints) is recorded, but its events are not present in the
tape we have. A strategy whose signal never fires cannot be judged, and
loosening its detector until it fires is the post-hoc fitting that
pre-registration exists to forbid.
"""
from tributes.carry.funding_carry import FundingCarryStrategy
from tributes.microstructure.order_flow_imbalance import OrderFlowImbalanceStrategy
from tributes.momentum.cross_venue_lead_lag import CrossVenueLeadLagStrategy
from tributes.reversal.liquidation_cascade_reversal import (
    LiquidationCascadeReversalStrategy,
)

__all__ = [
    "FundingCarryStrategy",
    "OrderFlowImbalanceStrategy",
    "CrossVenueLeadLagStrategy",
    "LiquidationCascadeReversalStrategy",
]
