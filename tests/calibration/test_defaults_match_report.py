"""Guard against drift between costs.aggregate.DEFAULT_ASSET_PARAMS and what
costs.calibration_report currently measures + decides from fixtures/real/.

If this fails, either the fixture changed (re-run the report, update the
defaults and the PR body's before/after table) or someone hand-edited
DEFAULT_ASSET_PARAMS without going through the RULES §3 gate in
costs.calibration_report — both are things a human should look at, not
something to silently paper over.
"""
from __future__ import annotations

from costs.aggregate import DEFAULT_ASSET_PARAMS
from costs.calibration_report import build_calibration_report


def test_shipped_defaults_match_the_gated_report():
    report = build_calibration_report()
    for sym, r in report.items():
        shipped = DEFAULT_ASSET_PARAMS[sym]
        assert shipped.spread_bps_median == r.applied.spread_bps_median, sym
        assert shipped.spread_bps_std == r.applied.spread_bps_std, sym
        assert shipped.sigma_daily == r.applied.sigma_daily, sym
        assert shipped.adv_usd == r.applied.adv_usd, sym
        assert shipped.tod_spread_mult == r.applied.tod_spread_mult, sym


def test_no_shipped_default_is_less_conservative_than_its_measurement_without_a_flag():
    """Every field that WOULD lower modelled cost if replaced by the raw
    measurement must be flagged withheld_rules3, not_estimable, or
    applied_amendment4 (a dated, operator-approved amendment) — never
    silently 'applied' under the plain RULES §3 test with a value that
    happens to differ from the guess in the cost-lowering direction."""
    report = build_calibration_report()
    for sym, r in report.items():
        for d in r.decisions:
            if d.status in ("applied", "applied_amendment4"):
                assert d.applied == d.measured, (sym, d.field)
