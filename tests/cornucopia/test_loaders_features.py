"""Oracle tests for cornucopia/loaders/features.py (SPEC §5, Track F).

Every statistic is checked against a tiny hand-built frame with known answers
(code standard: synthetic cases with known answers), plus causality edges:
window boundaries are (t - window, t] on known_ts, NaT rows do not exist.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import features as F  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

UTC = "UTC"
T0 = pd.Timestamp("2026-01-01T00:00:00Z")


def _trades(rows):
    """rows: (known_offset_s, side, price, size); event_ts = known_ts (imputed-style)."""
    known = pd.DatetimeIndex([T0 + pd.Timedelta(seconds=o) for o, *_ in rows], tz=UTC)
    return pd.DataFrame({
        S.VENUE: "SYNTH",
        S.SYMBOL: "BTC-USD",
        S.EVENT_TS: known,
        S.KNOWN_TS: known,
        S.EVENT_TS_IMPUTED: False,
        S.TRADE_ID: [f"t{i}" for i in range(len(rows))],
        S.SIDE: [r[1] for r in rows],
        S.PRICE: [float(r[2]) for r in rows],
        S.SIZE: [float(r[3]) for r in rows],
    })


# known offsets:  0s        2s          4s          6s
_HAND = _trades([(0, "buy", 100.0, 1.0), (2, "sell", 110.0, 2.0),
                 (4, "buy", 120.0, 4.0), (6, "sell", 130.0, 8.0)])


def _at(*seconds):
    return pd.DatetimeIndex([T0 + pd.Timedelta(seconds=s) for s in seconds], tz=UTC)


def test_price_asof_known_answers():
    out = F.price_asof(_HAND, _at(-1, 0, 1, 2, 5, 100))
    # before first trade -> NaN; at a trade's known_ts the trade is visible
    assert np.isnan(out[0])
    assert out.tolist()[1:] == [100.0, 100.0, 110.0, 120.0, 130.0]


def test_trailing_return_known_answer():
    out = F.trailing_return(_HAND, _at(4), window=pd.Timedelta(seconds=4))
    # p_asof(4s)=120, p_asof(0s)=100 -> 0.2
    assert out[0] == pytest.approx(0.2)
    # window with no earlier price -> NaN
    assert np.isnan(F.trailing_return(_HAND, _at(0), window=pd.Timedelta(seconds=4))[0])


def test_signed_volume_window_is_left_open_right_closed():
    w = pd.Timedelta(seconds=4)
    # window (0s, 4s]: sell 2.0 at 2s + buy 4.0 at 4s = +2; the trade AT t-w (0s) excluded
    assert F.signed_volume(_HAND, _at(4), w)[0] == pytest.approx(2.0)
    # window (2s, 6s]: buy 4.0 - sell 8.0 = -4
    assert F.signed_volume(_HAND, _at(6), w)[0] == pytest.approx(-4.0)


def test_trade_count_known_answer():
    out = F.trade_count(_HAND, _at(0, 4, 6), pd.Timedelta(seconds=4))
    assert out.tolist() == [1.0, 2.0, 2.0]


def test_book_imbalance_known_answer():
    known = _at(1, 2)
    book = pd.DataFrame({
        S.VENUE: "SYNTH", S.SYMBOL: "BTC-USD",
        S.EVENT_TS: known, S.KNOWN_TS: known, S.EVENT_TS_IMPUTED: False,
        S.SIDE: ["bid", "ask"], S.PRICE: [99.0, 101.0], S.SIZE: [3.0, 1.0],
        S.IS_SNAPSHOT: [True, True],
    })
    out = F.book_imbalance(book, _at(2), pd.Timedelta(seconds=4))
    assert out[0] == pytest.approx((3.0 - 1.0) / 4.0)
    assert np.isnan(F.book_imbalance(book, _at(0.5), pd.Timedelta(seconds=0.2))[0])


def test_nat_known_ts_rows_do_not_exist_for_features():
    df = _HAND.copy()
    df.loc[df.index[-1], S.KNOWN_TS] = pd.NaT  # erase the 6s trade
    assert F.price_asof(df, _at(6))[0] == 120.0
    assert F.trade_count(df, _at(6), pd.Timedelta(seconds=4))[0] == 1.0


def test_forward_return_known_answer():
    out = F.forward_return(_HAND, _at(0), horizon=pd.Timedelta(seconds=4))
    assert out[0] == pytest.approx(0.2)  # 120/100 - 1
    # horizon beyond the data: label is the last known price (asof semantics)
    assert F.forward_return(_HAND, _at(4), pd.Timedelta(seconds=100))[0] == pytest.approx(130.0 / 120.0 - 1)


def test_features_require_tz_aware_eval_grid():
    with pytest.raises(ValueError, match="tz-aware"):
        F.price_asof(_HAND, pd.DatetimeIndex([pd.Timestamp("2026-01-01")]))


def test_spearman_ic_known_answers():
    n = 40
    x = np.arange(n, dtype=float)
    assert F.spearman_ic(x, x ** 3) == pytest.approx(1.0)   # monotone -> 1
    assert F.spearman_ic(x, -x) == pytest.approx(-1.0)
    with pytest.raises(ValueError, match="valid pairs"):
        F.spearman_ic(x[:5], x[:5])  # below min_obs


def test_spearman_ic_ignores_nan_pairs():
    x = np.arange(40, dtype=float)
    y = x.copy()
    y[::7] = np.nan
    assert F.spearman_ic(x, y) == pytest.approx(1.0)


def test_shuffle_preserves_marginals_and_breaks_path():
    trades = M.generate_trades(periods=300, seed=3)
    shuffled = F.shuffle_trade_returns(trades, seed=1)
    S.validate(S.CHANNEL_TRADES, shuffled)
    sorted_orig = trades.sort_values(S.KNOWN_TS).reset_index(drop=True)
    # timestamps, sides, sizes untouched; price path rebuilt from permuted returns
    assert shuffled[S.KNOWN_TS].equals(sorted_orig[S.KNOWN_TS])
    assert shuffled[S.SIDE].equals(sorted_orig[S.SIDE])
    p_orig = sorted_orig[S.PRICE].to_numpy()
    p_shuf = shuffled[S.PRICE].to_numpy()
    assert p_shuf[0] == p_orig[0]
    assert not np.array_equal(p_shuf, p_orig)
    # same multiplicative returns as a multiset (up to float noise)
    assert np.sort(p_shuf[1:] / p_shuf[:-1]) == pytest.approx(np.sort(p_orig[1:] / p_orig[:-1]))
    # deterministic given seed
    assert F.shuffle_trade_returns(trades, seed=1)[S.PRICE].equals(shuffled[S.PRICE])


def test_compute_features_is_deterministic_and_indexed_on_eval_grid():
    trades = M.generate_trades(periods=200, seed=7)
    book = M.generate_book(periods=100, seed=7)
    grid = pd.date_range(T0 + pd.Timedelta(seconds=10), periods=20, freq="1s", tz=UTC)
    a = F.compute_features(trades, book, grid)
    b = F.compute_features(trades, book, grid)
    assert a.equals(b)
    assert list(a.index) == list(grid)
    assert set(a.columns) == {"price_asof", "trailing_return", "signed_volume",
                              "trade_count", "book_imbalance"}
    assert a["price_asof"].notna().all()
