"""Momentum family (SPEC §7): slate hypothesis H4, cross-venue lead-lag.

H5 (residual momentum) and H6 (PEAD) are also momentum-family but are
registered as D2 (US equities): H5 needs the Phase 7 factor model for
neutralization and H6 needs EDGAR earnings surprises joined to prices;
neither has a data pipeline (D-063 deferral). Implementing them here would
mean inventing a different hypothesis. Both are noted in the PR.
"""
from tributes.momentum.cross_venue_lead_lag import CrossVenueLeadLagStrategy

__all__ = ["CrossVenueLeadLagStrategy"]
