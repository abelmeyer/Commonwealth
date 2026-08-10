"""Why the simulator is optimistic: the book it is handed never existed.

The fill model is not the defect (``test_taker_validation`` shows it is exact
on a coherent book). These tests locate the actual one, and go one step
further than "the reconstruction is crossed" to establish *why* — because a
finding a reviewer cannot act on is half a finding.

Nothing here repairs anything. ``costs/``, ``arena/`` and ``cornucopia/`` are
outside this track's charter, and a validator that edits its subject proves
nothing.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from costs.book import book_state
from tests.fillsim_validation import harness as H
from tests.fillsim_validation.gate import require_real_fixtures

require_real_fixtures()

CROSSED_SYMBOLS = ("BTC-USD", "ETH-USD")


def test_the_reconstructed_book_is_crossed_on_btc_and_eth(measured):
    """A crossed book — best bid at or above best ask — is not a tight market,
    it is an impossible one. Walking its asks for a buy starts at a price no
    seller ever offered, which is exactly how the optimism gets in."""
    for symbol in CROSSED_SYMBOLS:
        frame = measured[symbol]
        crossed = frame["two_sided"] & ~frame["clean_book"]
        assert crossed.mean() > 0.80, (
            f"{symbol}: {crossed.mean() * 100:.1f}% of reconstructions crossed"
        )
    sol = measured["SOL-USD"]
    assert (sol["two_sided"] & ~sol["clean_book"]).mean() < 0.05, (
        "SOL-USD is the control: same code, same reconstruction, coherent book"
    )


def test_real_trades_print_outside_the_reconstructed_touch(measured):
    """The sharpest single statement of the problem, in venue terms: the
    exchange repeatedly executed at prices the reconstruction says were
    unavailable. 88.6% of BTC-USD orders and 99.1% of ETH-USD orders printed
    outside [best_bid, best_ask]."""
    outside = {
        symbol: 100.0 * (~frame["trade_inside_touch"] & frame["two_sided"]).mean()
        for symbol, frame in measured.items()
    }
    assert outside["BTC-USD"] > 85.0
    assert outside["ETH-USD"] > 95.0
    assert outside["SOL-USD"] < 10.0


def test_crossing_grows_with_time_since_the_last_snapshot(real_frames):
    """The signature of an accumulation bug rather than a market condition: a
    book that is coherent the moment a snapshot lands and degrades from there.

    Right after the BTC-USD snapshot the reconstruction has 3 levels a side and
    a sane 0.0155 bps spread; ~25 minutes later it holds >1,500 levels a side
    and a spread of about −40 bps. Levels are being added and never removed.
    """
    book_df, _ = real_frames["BTC-USD"]
    book_df = book_df.sort_values(S.KNOWN_TS, kind="stable")
    snapshot_ts = book_df.loc[book_df[S.IS_SNAPSHOT], S.KNOWN_TS].max()
    segment = book_df[book_df[S.KNOWN_TS] >= snapshot_ts]

    samples = []
    ticks = pd.Series(sorted(segment[S.KNOWN_TS].unique()))
    for ts in ticks.iloc[:: max(1, len(ticks) // 12)]:
        state = book_state(segment, ts, validate=False)
        samples.append((ts - snapshot_ts, len(state.bids) + len(state.asks), state.spread_bps))

    first_levels, first_spread = samples[0][1], samples[0][2]
    last_levels, last_spread = samples[-1][1], samples[-1][2]

    assert first_levels <= 6, "a snapshot on this fixture carries 3 levels a side"
    assert first_spread is not None and first_spread >= 0, "coherent at the snapshot"
    assert last_levels > 20 * first_levels, "levels accumulate without bound"
    assert last_spread is not None and last_spread < 0, "and the book ends up crossed"


def test_depth_capped_feed_with_missing_removals_explains_it(real_frames, measured):
    """The root cause, tested rather than asserted.

    Hypothesis: the recorder ran with ``book_max_depth=3`` (every snapshot in
    the fixture carries exactly 3 bids and 3 asks) and the stream is missing
    the size-0 removals for prices that leave that top-3 window. A price-keyed
    last-write-wins reconstruction — which is what ``costs.book.book_state``
    correctly implements — then keeps every price ever quoted forever.

    Prediction: keep only the 3 most recently *updated* live levels per side
    and the book becomes coherent again and contains the trades that really
    printed. It does, on every symbol — including the two where the shipped
    reconstruction fails almost completely.
    """
    for symbol in ("BTC-USD", "ETH-USD", "SOL-USD"):
        book_df, _ = real_frames[symbol]
        book_df = book_df.sort_values(S.KNOWN_TS, kind="stable")

        snapshots = book_df[book_df[S.IS_SNAPSHOT]]
        per_snapshot = snapshots.groupby([S.KNOWN_TS, S.SIDE]).size().unique()
        assert set(per_snapshot) == {3}, (
            f"{symbol}: expected a depth-3 feed, got {sorted(per_snapshot)} levels per side"
        )

        frame = measured[symbol]
        sample = frame.sample(n=min(60, len(frame)), random_state=0)
        ok = 0
        for row in sample.itertuples(index=False):
            asof = row.known_ts - H.DECISION_OFFSET
            segment = book_df[book_df[S.KNOWN_TS] <= asof]
            bid, ask = H.recency_capped_touch(segment, asof, depth=3)
            if bid is None or ask is None:
                continue
            if ask > bid and bid - 1e-9 <= row.actual_vwap <= ask + 1e-9:
                ok += 1
        assert ok / len(sample) > 0.80, (
            f"{symbol}: recency-capped touch explained only {ok}/{len(sample)}"
        )


def test_shipped_spread_calibration_rests_on_the_surviving_minority(real_frames):
    """A consequence outside this track's charter, measured because it was
    material and nobody else was looking at it.

    ``costs/calibrate.py`` keeps a sampled book state only when its spread is
    non-negative — on this fixture that discards 95% of BTC-USD samples and
    98% of ETH-USD samples, and the surviving minority's median is what
    Amendment 4 briefly shipped as ``spread_bps_median`` (BTC-USD: 0.0154 bps
    against a 2.0 bps guess).

    The integrator ruled on the methodology question this test originally
    flagged: **RULES Amendment 5 (2026-08-09, D-117) rescinded the BTC/ETH
    adoption** — those symbols ship the pre-registered guesses again, SOL-USD
    (whose reconstruction this suite validates as coherent) keeps its
    measured value, and the calibrator now reports its drop counts loudly.
    This test keeps pinning the underlying facts: the drop rates, the
    surviving-minority medians (frozen constants — the fixture's history),
    and that the shipped table reflects the amendment on every symbol.
    """
    from costs.aggregate import DEFAULT_ASSET_PARAMS

    # The medians of the surviving minority, as measured on this fixture —
    # frozen so the calibration's history stays checkable after the revert.
    minority_median = {
        "BTC-USD": 0.015448560541525316,
        "ETH-USD": 0.05231753605327444,
        "SOL-USD": 1.375988992088767,
    }
    # What ships after Amendment 5: guesses on BTC/ETH, measured on SOL.
    shipped = {"BTC-USD": 2.0, "ETH-USD": 3.0, "SOL-USD": minority_median["SOL-USD"]}

    expected_kept = {"BTC-USD": 9, "ETH-USD": 3, "SOL-USD": 192}
    for symbol, expected in expected_kept.items():
        book_df, _ = real_frames[symbol]
        # Replicate costs.calibrate.calibrate_asset_params exactly.
        cutoffs = book_df[S.KNOWN_TS].drop_duplicates().sort_values()
        idx = np.linspace(0, len(cutoffs) - 1, 200).round().astype(int)
        spreads = [book_state(book_df, ts, validate=False).spread_bps for ts in cutoffs.iloc[idx]]
        series = pd.Series(spreads, dtype=float)
        kept = series[series.notna() & (series >= 0)]

        assert len(kept) == expected, f"{symbol}: {len(kept)}/200 samples survived the filter"
        assert float(kept.median()) == pytest.approx(
            minority_median[symbol], rel=1e-12
        ), f"{symbol}: the surviving minority's median drifted from the frozen record"
        assert DEFAULT_ASSET_PARAMS[symbol].spread_bps_median == pytest.approx(
            shipped[symbol], rel=1e-12
        ), f"{symbol}: shipped spread must reflect Amendment 5 (guess on BTC/ETH, measured on SOL)"

    # BTC-USD and ETH-USD's measurements rested on under 5% of their samples —
    # the fact that made them non-adoptable.
    assert expected_kept["BTC-USD"] / 200 < 0.05
    assert expected_kept["ETH-USD"] / 200 < 0.05


def test_segment_slicing_is_equivalent_to_the_whole_frame(real_frames):
    """The harness reconstructs from a segment slice for speed. That is only
    sound because ``book_state`` restarts at the latest visible snapshot, so a
    slice beginning at a snapshot (or at the frame head) is the same book.
    Asserted rather than assumed — a wrong slice would fabricate the exact
    kind of thin book that produces a false optimism reading."""
    book_df, _ = real_frames["SOL-USD"]
    book_df = book_df.sort_values(S.KNOWN_TS, kind="stable")

    checked = 0
    for start, end in H.coverage_segments(book_df):
        segment = book_df[(book_df[S.KNOWN_TS] >= start) & (book_df[S.KNOWN_TS] <= end)]
        ticks = pd.Series(sorted(segment[S.KNOWN_TS].unique()))
        for ts in ticks.iloc[:: max(1, len(ticks) // 5)]:
            sliced = book_state(segment, ts, validate=False)
            whole = book_state(book_df, ts, validate=False)
            pd.testing.assert_frame_equal(sliced.bids, whole.bids)
            pd.testing.assert_frame_equal(sliced.asks, whole.asks)
            checked += 1
    assert checked >= 5
