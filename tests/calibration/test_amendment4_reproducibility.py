"""RULES Amendment 4 (2026-08-09, D-104) application: reproducibility + scope.

Amendment 4 authorizes adopting Track V's withheld measurements for exactly
``spread_bps_median``/``spread_bps_std`` (all three D1 symbols) and
``sigma_daily`` (BTC-USD, SOL-USD) — never more, never less. These tests pin
that scope and the amendment's own reproducibility requirement: the same
fixture must yield byte-identical params, since ``costs.calibrate`` is a
pure function of the committed ``fixtures/real/`` parquet files and nothing
here is allowed to introduce nondeterminism (e.g. dict-ordering, hashing).
"""
from __future__ import annotations

import dataclasses

from costs.aggregate import DEFAULT_ASSET_PARAMS
from costs.calibration_report import build_calibration_report

# Amendment 4's own text, restated as a check: exactly these (symbol, field)
# pairs may carry status "applied_amendment4". ETH-USD's sigma_daily is
# absent on purpose — it already applied under the plain RULES §3 test
# (measured value raised modelled cost), so Amendment 4 never touches it.
_EXPECTED_AMENDMENT4_FIELDS = {
    "BTC-USD": {"spread_bps_median", "spread_bps_std", "sigma_daily"},
    "ETH-USD": {"spread_bps_median", "spread_bps_std"},
    "SOL-USD": {"spread_bps_median", "spread_bps_std", "sigma_daily"},
}


def test_repeated_calibration_is_byte_identical():
    """Same fixture -> byte-identical params (Amendment 4's mechanical bound)."""
    first = build_calibration_report()
    second = build_calibration_report()
    for sym in first:
        assert dataclasses.astuple(first[sym].applied) == dataclasses.astuple(second[sym].applied), sym
        assert dataclasses.astuple(first[sym].measured) == dataclasses.astuple(second[sym].measured), sym


def test_shipped_defaults_are_byte_identical_to_a_fresh_calibration():
    """DEFAULT_ASSET_PARAMS is not just equal-by-value but exactly what
    re-running the calibration against the committed fixture produces now —
    catches hand-edits that happen to pass the looser drift check too."""
    report = build_calibration_report()
    for sym, r in report.items():
        assert dataclasses.astuple(DEFAULT_ASSET_PARAMS[sym]) == dataclasses.astuple(r.applied), sym


def test_amendment4_promotion_matches_exactly_the_authorized_field_allowlist():
    """No field is promoted by Amendment 4 outside its named scope, and every
    field the amendment names for a symbol is in fact promoted (not still
    sitting withheld by an implementation bug)."""
    report = build_calibration_report()
    for sym, r in report.items():
        promoted = {d.field for d in r.decisions if d.status == "applied_amendment4"}
        assert promoted == _EXPECTED_AMENDMENT4_FIELDS[sym], sym


def test_tod_spread_mult_untouched_by_amendment4():
    """RULES Amendment 4 explicitly does not invent tod_spread_mult — it must
    stay the flat 1.0 guess, status not_estimable, on every symbol."""
    report = build_calibration_report()
    for sym, r in report.items():
        tod = next(d for d in r.decisions if d.field == "tod_spread_mult")
        assert tod.status == "not_estimable", sym
        assert tod.applied == 1.0, sym
        assert DEFAULT_ASSET_PARAMS[sym].tod_spread_mult == tuple(1.0 for _ in range(24)), sym


def test_adverse_selection_term_untouched_by_amendment4():
    """The adverse-selection term stays a pessimistic guess per RULES §3;
    Amendment 4 is out of scope for it and this application must not touch
    it either."""
    for sym, params in DEFAULT_ASSET_PARAMS.items():
        assert params.maker_adverse_bps is None, sym
