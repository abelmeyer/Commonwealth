"""Adverse-selection markouts: sign convention, horizons, gap handling."""
from __future__ import annotations

import math

import pandas as pd
import pytest

from costs.adverse import ADVERSE_HORIZONS_S, markout_summary, post_fill_markout
from tests.costs.frames import make_book_rows, ts


def stepping_book() -> pd.DataFrame:
    """Mid 100.0 at t=0, 100.5 from t=5, 99.0 from t=30."""
    return make_book_rows(
        [
            (0, "bid", 99.5, 1.0, True),
            (0, "ask", 100.5, 1.0, True),
            (5, "bid", 100.0, 1.0, False),
            (5, "ask", 101.0, 1.0, False),
            (5, "bid", 99.5, 0.0, False),
            (5, "ask", 100.5, 0.0, False),
            (30, "bid", 98.5, 1.0, False),
            (30, "ask", 99.5, 1.0, False),
            (30, "bid", 100.0, 0.0, False),
            (30, "ask", 101.0, 0.0, False),
        ]
    )


class TestSignConvention:
    def test_buy_then_rally_is_favorable(self):
        m1, m10, m60 = post_fill_markout(stepping_book(), fill_ts=ts(0), side="buy")
        assert (m1.horizon_s, m10.horizon_s, m60.horizon_s) == ADVERSE_HORIZONS_S
        # +1s: mid still 100.0 -> zero drift.
        assert m1.signed_bps == pytest.approx(0.0)
        # +10s: mid 100.5 -> +50 bps, favorable for a buy.
        assert m10.drift_bps == pytest.approx(50.0)
        assert m10.signed_bps == pytest.approx(50.0)
        # +60s: mid 99.0 -> -100 bps, adverse for a buy.
        assert m60.signed_bps == pytest.approx(-100.0)

    def test_sell_flips_the_sign(self):
        _, m10, m60 = post_fill_markout(stepping_book(), fill_ts=ts(0), side="sell")
        assert m10.signed_bps == pytest.approx(-50.0)  # rally after we sold: adverse
        assert m60.signed_bps == pytest.approx(100.0)


class TestHorizonsAndGaps:
    def test_custom_horizons(self):
        (m,) = post_fill_markout(stepping_book(), fill_ts=ts(0), side="buy", horizons_s=(30,))
        assert m.horizon_s == 30
        assert m.drift_bps == pytest.approx(-100.0)

    def test_fill_before_book_yields_nan(self):
        m1, *_ = post_fill_markout(
            stepping_book(), fill_ts=ts(-10), side="buy"
        )
        assert math.isnan(m1.signed_bps)

    def test_two_timestamp_rule_on_the_after_mid(self):
        # The t=5 update has known_ts = t=5; a +1s markout from t=4.5 lands at
        # t=5.5 where the update IS knowable; from t=3.5 it is not.
        m_before, *_ = post_fill_markout(stepping_book(), fill_ts=ts(3.5), side="buy")
        assert m_before.mid_after == pytest.approx(100.0)
        m_after, *_ = post_fill_markout(stepping_book(), fill_ts=ts(4.5), side="buy")
        assert m_after.mid_after == pytest.approx(100.5)


class TestSummary:
    def test_per_strategy_table(self):
        fills = [(ts(0), "buy"), (ts(0), "sell")]
        table = markout_summary(stepping_book(), fills)
        assert list(table.index) == list(ADVERSE_HORIZONS_S)
        # Buy and sell of the same instant cancel: mean signed markout 0.
        assert table.loc[10, "mean_signed_bps"] == pytest.approx(0.0)
        assert table.loc[10, "n"] == 2
        assert table.loc[10, "std_signed_bps"] == pytest.approx(
            pd.Series([50.0, -50.0]).std(ddof=1)
        )

    def test_dataframe_input_and_nan_exclusion(self):
        fills = pd.DataFrame({"fill_ts": [ts(0), ts(-500)], "side": ["buy", "buy"]})
        table = markout_summary(stepping_book(), fills)
        assert table.loc[1, "n"] == 1  # pre-data fill dropped, not imputed

    def test_bad_side_rejected(self):
        with pytest.raises(ValueError):
            post_fill_markout(stepping_book(), fill_ts=ts(0), side="both")
