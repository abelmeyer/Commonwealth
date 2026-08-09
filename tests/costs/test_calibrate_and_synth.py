"""Calibration from recorded frames + schema-contract smoke over Track E synth data.

The synth generator (tools/synth_market_data.py) is the sanctioned no-live-data
source; these tests prove the cost stack consumes its frames end-to-end
without schema friction, and that calibration produces sane magnitudes.
"""
from __future__ import annotations

import dataclasses
import math

import numpy as np
import pandas as pd
import pytest

from costs.adverse import markout_summary
from costs.aggregate import cost
from costs.calibrate import calibrate_asset_params
from costs.maker import simulate_maker_fill
from costs.taker import simulate_taker_fill
from tests.costs.frames import make_book_rows, make_trade_rows, ts
from tools.synth_market_data import generate_book, generate_trades

SEED = 1349


@pytest.fixture(scope="module")
def synth_book() -> pd.DataFrame:
    return generate_book(periods=300, seed=SEED)


@pytest.fixture(scope="module")
def synth_trades() -> pd.DataFrame:
    return generate_trades(periods=300, seed=SEED)


class TestCalibrate:
    def test_known_answer_small_case(self):
        # Book: constant 100/101 quotes for 2 minutes -> spread ~99.5 bps, std ~0.
        book = make_book_rows(
            [(0, "bid", 100.0, 1.0, True), (0, "ask", 101.0, 1.0, True)]
            + [(t, "bid", 100.0, 1.0, False) for t in range(1, 121)]
        )
        # Trades: constant price -> sigma 0; 120 * 1.0 @ 100.5 over 120s.
        trades = make_trade_rows([(t, "buy", 100.5, 1.0) for t in range(121)])
        p = calibrate_asset_params(book, trades)
        assert p.spread_bps_median == pytest.approx(1.0 / 100.5 * 1e4, rel=1e-6)
        assert p.spread_bps_std == pytest.approx(0.0, abs=1e-9)
        assert p.sigma_daily == pytest.approx(0.0, abs=1e-12)
        # 121 trades * 100.5 USD over 120s, scaled to 86400s.
        assert p.adv_usd == pytest.approx(121 * 100.5 * 86_400 / 120)
        assert p.maker_adverse_bps is None  # needs fills, not frames (module doc)
        assert p.venue == "kraken"

    def test_synth_frames_produce_sane_params(self, synth_book, synth_trades):
        p = calibrate_asset_params(synth_book, synth_trades)
        assert p.spread_bps_median > 0
        assert p.sigma_daily > 0
        assert p.adv_usd > 0
        assert len(p.tod_spread_mult) == 24
        # Calibrated params drive the aggregate once fees are pinned (synth
        # venue has no schedule — explicit zero fees for the smoke test).
        p = dataclasses.replace(p, maker_fee_bps=0.0, taker_fee_bps=0.0)
        est = cost("SYNTH", 1_000.0, 0.7, 3, params={"SYNTH": p})
        assert est.bps_expected > 0 and est.bps_std >= 0

    def test_thin_frames_refused(self):
        book = make_book_rows([(0, "bid", 100.0, 1.0, True), (0, "ask", 101.0, 1.0, True)])
        trades = make_trade_rows([(0, "buy", 100.5, 1.0), (1, "sell", 100.5, 1.0)])
        with pytest.raises(ValueError, match="min_span|too thin"):
            calibrate_asset_params(book, trades)

    def test_mismatched_instruments_refused(self, synth_book):
        other = make_trade_rows([(t, "buy", 100.0, 1.0) for t in range(0, 120, 1)])
        with pytest.raises(ValueError):
            calibrate_asset_params(synth_book, other)

    def test_known_ts_ties_break_by_row_order(self):
        """Real recorded data has genuine known_ts ties (batched prints —
        ~30-51% of rows across the D1 fixtures). Two trades tied at t=0
        (prices 100.0 and 110.0); whichever is listed LAST in the frame is
        the one the feed is taken to have delivered last (costs.book's
        documented two-timestamp-rule convention) and so wins the 1s-grid
        "last price" used for sigma. Swapping which row comes last must
        swap the result — deterministically, not arbitrarily."""
        book = make_book_rows(
            [(0, "bid", 100.0, 1.0, True), (0, "ask", 101.0, 1.0, True)]
            + [(t, "bid", 100.0, 1.0, False) for t in range(1, 121)]
        )
        price_110_last = make_trade_rows(
            [(0, "buy", 100.0, 1.0), (0, "buy", 110.0, 1.0)]
            + [(t, "buy", 100.5, 1.0) for t in range(1, 121)]
        )
        price_100_last = make_trade_rows(
            [(0, "buy", 110.0, 1.0), (0, "buy", 100.0, 1.0)]
            + [(t, "buy", 100.5, 1.0) for t in range(1, 121)]
        )

        p_110 = calibrate_asset_params(book, price_110_last)
        p_100 = calibrate_asset_params(book, price_100_last)

        # Deterministic on repeat, same ordering.
        assert p_110.sigma_daily == calibrate_asset_params(book, price_110_last).sigma_daily
        # Different orderings of the tie must disagree.
        assert p_110.sigma_daily != p_100.sigma_daily

        rets = np.zeros(120)
        rets[0] = math.log(100.5 / 110.0)
        expected_110 = float(pd.Series(rets).std(ddof=1) * math.sqrt(86_400))
        assert p_110.sigma_daily == pytest.approx(expected_110)

        rets[0] = math.log(100.5 / 100.0)
        expected_100 = float(pd.Series(rets).std(ddof=1) * math.sqrt(86_400))
        assert p_100.sigma_daily == pytest.approx(expected_100)

    def test_recorder_outage_excluded_from_sigma_and_adv(self):
        """A gap in the recording (feed dropped, process restarted) must not
        be counted as one ordinary 1-second return, and must not dilute ADV
        by the dead time — the bug found on the real fixture (D-096): a
        shared ~50.6h gap was 88% of SOL-USD's measured return variance
        before this fix. Synthetic: 120 flat 1s ticks, an 800s outage
        (> default max_gap=600s), then one final tick with a big price jump
        that must NOT show up as a single 1-second return."""
        book = make_book_rows(
            [(0, "bid", 100.0, 1.0, True), (0, "ask", 101.0, 1.0, True)]
            + [(t, "bid", 100.0, 1.0, False) for t in range(1, 121)]
        )
        trades = make_trade_rows(
            [(t, "buy", 100.5, 1.0) for t in range(120)]
            + [(120 + 800, "buy", 150.0, 1.0)]  # outage, then a huge jump
        )
        p = calibrate_asset_params(book, trades)
        # Flat pre-outage prices -> zero sigma if the post-outage jump is excluded.
        assert p.sigma_daily == pytest.approx(0.0, abs=1e-9)
        # ADV scales by active (non-outage) time, not the full 920s span. The
        # last flat tick is at t=119 and the jump tick at t=920, so the
        # excluded gap is 801s (920 - 119), not the nominal 800s outage.
        traded_value = 120 * 100.5 + 150.0
        active_seconds = 920.0 - 801.0
        assert p.adv_usd == pytest.approx(traded_value * 86_400 / active_seconds)


class TestSynthSchemaContract:
    """The stack runs end-to-end on schema-valid frames from the sanctioned generator."""

    def test_taker_on_synth(self, synth_book):
        asof = synth_book["known_ts"].iloc[len(synth_book) // 2]
        fill = simulate_taker_fill(synth_book, side="buy", size=0.5, decision_ts=asof)
        assert fill.filled_size > 0
        assert fill.slippage_bps is not None

    def test_maker_on_synth(self, synth_book, synth_trades):
        asof = synth_book["known_ts"].iloc[len(synth_book) // 4]
        from costs.book import book_state

        state = book_state(synth_book, asof)
        assert state.best_bid is not None
        fill = simulate_maker_fill(
            synth_book, synth_trades, side="buy",
            limit_price=state.best_bid, size=0.1, join_ts=asof,
        )
        assert fill.queue_ahead_at_join >= 0.0
        assert fill.filled_size + fill.unfilled_size == pytest.approx(0.1)

    def test_markouts_on_synth(self, synth_book):
        mid_ts = synth_book["known_ts"].iloc[len(synth_book) // 2]
        table = markout_summary(synth_book, [(mid_ts, "buy"), (mid_ts, "sell")])
        assert set(table.index) == {1, 10, 60}
