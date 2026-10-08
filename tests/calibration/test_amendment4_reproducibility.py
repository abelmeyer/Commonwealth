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
import math

from costs.aggregate import DEFAULT_ASSET_PARAMS
from costs.calibration_report import build_calibration_report

# Amendment 4's own text, restated as a check, as amended by Amendment 5
# (2026-08-09, D-117): exactly these (symbol, field) pairs END with status
# "applied_amendment4". ETH-USD's sigma_daily is absent on purpose — it
# already applied under the plain RULES §3 test (measured value raised
# modelled cost), so Amendment 4 never touches it. The BTC/ETH spread pairs
# are absent because Amendment 5 RESCINDED their promotion (the book stream
# feeding the spread calibration is depth-capped without removal events —
# Track AY #96, D-114 — so the surviving-minority measurement is invalid on
# those two symbols); they end with status "rescinded_amendment5" instead,
# pinned separately below.
_EXPECTED_AMENDMENT4_FIELDS = {
    "BTC-USD": {"sigma_daily"},
    "ETH-USD": set(),
    "SOL-USD": {"spread_bps_median", "spread_bps_std", "sigma_daily"},
}

# Amendment 5's own scope, restated as a check: exactly these (symbol, field)
# pairs carry status "rescinded_amendment5", and for each the applied value
# is the pre-registered guess again.
_EXPECTED_AMENDMENT5_RESCINDED = {
    "BTC-USD": {"spread_bps_median", "spread_bps_std"},
    "ETH-USD": {"spread_bps_median", "spread_bps_std"},
    "SOL-USD": set(),
}


def _matches_across_machines(a, b) -> bool:
    """D-206: shipped defaults vs a fresh calibration on another CPU. Floats agree
    to 12 significant digits (vectorised sums differ by instruction set in the
    last ~2 digits); everything else, including tuple length, exactly."""
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(_matches_across_machines(x, y) for x, y in zip(a, b))
    return a == b


def test_repeated_calibration_is_byte_identical():
    """Same fixture -> byte-identical params (Amendment 4's mechanical bound)."""
    first = build_calibration_report()
    second = build_calibration_report()
    for sym in first:
        assert dataclasses.astuple(first[sym].applied) == dataclasses.astuple(second[sym].applied), sym
        assert dataclasses.astuple(first[sym].measured) == dataclasses.astuple(second[sym].measured), sym


def test_shipped_defaults_are_byte_identical_to_a_fresh_calibration():
    """DEFAULT_ASSET_PARAMS is exactly what re-running the calibration against
    the committed fixture produces now, field for field — catches hand-edits
    that happen to pass the looser drift check too. Across machines, floats
    agree to 12 significant digits (D-206); a hand edit or a changed method
    moves them by far more. Same-machine repeatability stays bit-exact
    (test_repeated_calibration_is_byte_identical)."""
    report = build_calibration_report()
    for sym, r in report.items():
        assert _matches_across_machines(
            dataclasses.astuple(DEFAULT_ASSET_PARAMS[sym]), dataclasses.astuple(r.applied)), sym


def test_amendment4_promotion_matches_exactly_the_authorized_field_allowlist():
    """No field ends promoted outside Amendment 4's named scope net of
    Amendment 5's rescission, and every field that should end promoted does
    (not still sitting withheld by an implementation bug)."""
    report = build_calibration_report()
    for sym, r in report.items():
        promoted = {d.field for d in r.decisions if d.status == "applied_amendment4"}
        assert promoted == _EXPECTED_AMENDMENT4_FIELDS[sym], sym


def test_amendment5_rescission_matches_exactly_its_scope_and_reverts_to_the_guess():
    """Amendment 5 rescinds exactly the BTC/ETH spread pairs — never more,
    never less — and each rescinded field ships its pre-registered guess, not
    some third value. The measured value stays on the decision for the record
    (the report shows withheld -> promoted -> rescinded, which is what
    happened)."""
    report = build_calibration_report()
    for sym, r in report.items():
        rescinded = {d.field for d in r.decisions if d.status == "rescinded_amendment5"}
        assert rescinded == _EXPECTED_AMENDMENT5_RESCINDED[sym], sym
        for d in r.decisions:
            if d.status == "rescinded_amendment5":
                assert d.applied == d.guess, (sym, d.field)
                assert d.measured != d.guess, (sym, d.field)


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
