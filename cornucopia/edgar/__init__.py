"""D2 (US equities) fundamentals: SEC EDGAR via edgartools (SPEC §5).

Keyed to FILING timestamps, never fiscal period end — the two-timestamp rule
applied to fundamentals data (SPEC §5, D2 line). This package is a data source
only: it fetches, normalizes and schema-validates EDGAR facts and exports a
dataframe for later integration into the Cornucopia storage layer. It does not
write to ArcticDB and does not touch ``cornucopia.recorder``'s channel registry.
"""
