"""Track AP (D-095, SPEC §6): one reference-strategy run over ``fixtures/real/``
through the queue-position fill model, with cost attribution checked by hand.

Skips cleanly (not a failure) when ``pyarrow`` or ``fixtures/real/`` is
absent — the same gate ``tests/calibration/conftest.py`` uses, since this
file depends on the identical committed fixture (D-096/D-098).

This is deliberately NOT a fill-model correctness test (``tests/arena/``
and ``tests/arena/test_shared_execution_path.py`` already own that) and NOT
a calibration-correctness test (``tests/calibration/`` owns that). It is the
seam between all three: real recorded data -> the real cost stack, wired
through ``make_production_engine`` -> the real queue-position fill model ->
a trade log whose ``cost_usd`` column an independent, hand-written
computation can reproduce exactly. If any of those four pieces silently
drifted from what the others assume, this is the test that notices.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pyarrow")

from costs.calibrate_io import DEFAULT_FIXTURES_DIR, load_recorded_frames  # noqa: E402

if not DEFAULT_FIXTURES_DIR.exists():
    pytest.skip(f"fixtures/real/ not present at {DEFAULT_FIXTURES_DIR}", allow_module_level=True)

import pandas as pd  # noqa: E402

from arena.engine import make_production_engine, _time_of_day  # noqa: E402
from arena.events import build_event_stream  # noqa: E402
from arena.fills import QueueFillModel  # noqa: E402
from arena.strategies import MomentumStrategy  # noqa: E402
from costs.aggregate import DEFAULT_ASSET_PARAMS  # noqa: E402
from costs.aggregate import cost as costs_cost  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402

ASSET = "SOL-USD"
assert ASSET in DEFAULT_ASSET_PARAMS

# Real recorded frames span ~2 days at full density (D-096); a 5-minute
# window is plenty of book/trade activity to exercise the queue model and
# fire the reference strategy without the test taking minutes to run.
_WINDOW = pd.Timedelta(minutes=5)


def _windowed_events():
    book_df, trades_df = load_recorded_frames(ASSET)
    start = max(book_df[S.KNOWN_TS].min(), trades_df[S.KNOWN_TS].min())
    end = start + _WINDOW
    book_slice = book_df[(book_df[S.KNOWN_TS] >= start) & (book_df[S.KNOWN_TS] <= end)]
    trades_slice = trades_df[(trades_df[S.KNOWN_TS] >= start) & (trades_df[S.KNOWN_TS] <= end)]
    assert not book_slice.empty and not trades_slice.empty, (
        "fixture window produced no rows — widen _WINDOW"
    )
    return build_event_stream(
        {S.CHANNEL_BOOK: book_slice, S.CHANNEL_TRADES: trades_slice}
    )


def test_reference_strategy_completes_over_real_data_through_the_queue_fill_model():
    events = _windowed_events()
    strategy = MomentumStrategy(ASSET, window=3, size=0.5, urgency=0.6)

    engine = make_production_engine(events, strategy, fill_model=QueueFillModel())
    result = engine.run()

    assert result.fill_model == "queue"
    # Non-vacuous: guards against the window silently producing zero trades,
    # which would make every assertion below trivially true.
    assert len(result.trade_log) >= 1


def test_cost_attribution_matches_costs_aggregate_cost_recomputed_by_hand():
    events = _windowed_events()
    strategy = MomentumStrategy(ASSET, window=3, size=0.5, urgency=0.6)

    engine = make_production_engine(events, strategy, fill_model=QueueFillModel())
    result = engine.run()
    trade_log = result.trade_log
    assert len(trade_log) >= 1

    hand_total_cost_usd = 0.0
    for row in trade_log.to_dict("records"):
        notional = row["size"] * row["ref_price"]
        hour = int(_time_of_day(row["known_ts"]) * 24)
        expected = costs_cost(ASSET, notional, strategy.urgency, hour)

        assert row["bps_expected"] == pytest.approx(expected.bps_expected)
        assert row["bps_std"] == pytest.approx(expected.bps_std)

        # MomentumStrategy submits MARKET orders only, so every fill's cost
        # follows the unsigned |bps_expected| convention (arena.fills.
        # build_market_fill) — a LIMIT fill's signed bps_realized convention
        # does not apply here.
        assert row["order_type"] == "market"
        hand_cost = abs(expected.bps_expected) / 1e4 * row["size"] * row["ref_price"]
        assert row["cost_usd"] == pytest.approx(hand_cost)
        hand_total_cost_usd += hand_cost

    assert trade_log["cost_usd"].sum() == pytest.approx(hand_total_cost_usd)
