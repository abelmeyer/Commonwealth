"""Track V acceptance: calibration on a fixed fixture is REPRODUCIBLE.

Same recorded frames in -> byte-identical ``AssetCostParams`` out, every
call. ``calibrate_asset_params`` has no randomness and no wall-clock/
machine-dependent state (Date.now-style calls would break this), so a
regression here would mean a hidden nondeterminism — iteration order over an
unordered collection, a hash-seed-dependent step, floating point reduction
order sensitive to something other than input order.
"""
from __future__ import annotations

import dataclasses

from costs.calibrate import calibrate_asset_params


def test_repeated_calibration_is_byte_identical(real_frames):
    book_df, trades_df = real_frames
    first = calibrate_asset_params(book_df, trades_df)
    second = calibrate_asset_params(book_df, trades_df)
    assert dataclasses.asdict(first) == dataclasses.asdict(second)


def test_reloading_the_fixture_from_disk_is_byte_identical(symbol, real_frames):
    from costs.calibrate_io import load_recorded_frames

    book_df, trades_df = real_frames
    from_disk = calibrate_asset_params(book_df, trades_df)

    book_df2, trades_df2 = load_recorded_frames(symbol)
    reread = calibrate_asset_params(book_df2, trades_df2)

    assert dataclasses.asdict(from_disk) == dataclasses.asdict(reread)


def test_repeated_calibration_is_byte_identical_even_with_known_ts_ties(real_frames):
    """~45% of the SOL-USD fixture's trade rows share a known_ts with another
    row (batched prints). calibrate_asset_params must resolve those ties the
    same way every time it sees the same frame — this is the reproducibility
    acceptance criterion in the presence of the fixture's actual tie
    structure, not just on tie-free toy data.

    NOTE: reproducibility here is about repeated calls on the SAME frame
    ordering, not invariance under an arbitrary row shuffle. A shuffle
    destroys the one piece of information that makes a known_ts tie
    resolvable at all — which row the feed delivered first (row order,
    per costs.book's documented two-timestamp-rule convention) — so two
    different orderings of tied rows are not required, or expected, to
    calibrate identically. See costs.calibrate's stable-sort tie-break.
    """
    book_df, trades_df = real_frames
    assert trades_df["known_ts"].duplicated().any(), "expected ties in this fixture"
    first = calibrate_asset_params(book_df, trades_df)
    second = calibrate_asset_params(book_df, trades_df)
    assert dataclasses.asdict(first) == dataclasses.asdict(second)
