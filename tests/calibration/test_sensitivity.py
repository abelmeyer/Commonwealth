"""Track V acceptance: calibration is SENSITIVE — it actually reads the data.

A calibration pipeline that returns a constant regardless of input would
pass every other test in this package. This doctors a copy of the real
fixture with the spread deliberately widened and asserts the measured
spread parameter moves proportionally — proof the pipeline is reading the
book, not returning a fixed number.

Doctoring method: rescale every recorded price by a fixed anchor (the
window's median quoted price) — ``new = anchor + (price - anchor) * factor``
— applied identically to bid and ask sides. Because both sides of the
top-of-book move by the same linear transform, the reconstructed spread
(ask - bid) scales by exactly ``factor``; bps-normalization by the (slightly
shifted) new mid introduces only a small second-order deviation, confirmed
empirically at ~0.5-2% off across all three D1 symbols for factor=2 — well
inside the 25% tolerance band asserted here. size/timestamp columns are
untouched, so this is not a value the fixture no longer resembles: same
frequency, same identifiers, same volumes — literally the same book, wider.
"""
from __future__ import annotations

from costs.calibrate import calibrate_asset_params

FACTOR = 2.0
TOLERANCE = 0.25  # measured ratio must land within factor * (1 +/- TOLERANCE)


def _widen_spread(book_df, factor: float):
    anchor = float(book_df["price"].median())
    doctored = book_df.copy()
    doctored["price"] = anchor + (doctored["price"] - anchor) * factor
    return doctored


def test_doubled_spread_moves_the_measured_spread_parameter(real_frames):
    book_df, trades_df = real_frames
    baseline = calibrate_asset_params(book_df, trades_df)

    doctored_book = _widen_spread(book_df, FACTOR)
    doctored = calibrate_asset_params(doctored_book, trades_df)

    assert baseline.spread_bps_median > 0, "need a nonzero baseline to test a ratio against"
    ratio = doctored.spread_bps_median / baseline.spread_bps_median
    assert FACTOR * (1 - TOLERANCE) <= ratio <= FACTOR * (1 + TOLERANCE), (
        f"doubling the book's spread should roughly double the measured spread_bps_median "
        f"(got ratio={ratio:.4f}); a flat/insensitive ratio here means the pipeline is not "
        f"actually reading the doctored book"
    )
    # std should widen with it too, same direction.
    assert doctored.spread_bps_std > baseline.spread_bps_std


def test_untouched_fixture_is_unaffected_by_a_zero_factor_noop(real_frames):
    """Factor=1.0 (no-op transform) must reproduce the baseline exactly —
    guards the doctoring helper itself, not just the calibration pipeline."""
    book_df, trades_df = real_frames
    baseline = calibrate_asset_params(book_df, trades_df)
    noop = calibrate_asset_params(_widen_spread(book_df, 1.0), trades_df)
    assert noop.spread_bps_median == baseline.spread_bps_median
    assert noop.spread_bps_std == baseline.spread_bps_std


def test_halved_spread_moves_the_measured_spread_parameter_down(real_frames):
    book_df, trades_df = real_frames
    baseline = calibrate_asset_params(book_df, trades_df)

    doctored_book = _widen_spread(book_df, 0.5)
    doctored = calibrate_asset_params(doctored_book, trades_df)

    ratio = doctored.spread_bps_median / baseline.spread_bps_median
    assert 0.5 * (1 - TOLERANCE) <= ratio <= 0.5 * (1 + TOLERANCE)
