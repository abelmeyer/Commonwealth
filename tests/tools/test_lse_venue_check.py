"""C23: does LSE's crypto tape track our own recorded Kraken trades? All
fixture-based -- no network, no ssh, per the branch charter.
"""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

pytest.importorskip("pyarrow", reason="pyarrow is districts/d1's parquet engine — requirements-d1.txt")

from districts.d1 import schemas as S
from districts.d1.cache import ResearchCache
from tools import lse_venue_check as V

UTC = "UTC"
N_ROWS = 200
BASE = pd.Timestamp("2026-09-15T00:00:00", tz=UTC)


def _lse_bars(n=N_ROWS, price_fn=lambda i: 60000 + i * 0.5, offset_seconds=0):
    rows = []
    for i in range(n):
        t = BASE + pd.Timedelta(seconds=i + offset_seconds)
        p = price_fn(i)
        rows.append(
            {
                S.VENUE: "lse", S.SYMBOL: "BTC-USD", S.EVENT_TS: t,
                S.KNOWN_TS: t + pd.Timedelta(seconds=10),
                S.OPEN: p, S.HIGH: p + 1, S.LOW: p - 1, S.CLOSE: p,
                S.VOLUME: 1.0, S.TRADE_COUNT: 1,
            }
        )
    return S.validate(S.CHANNEL_D1_LSE_BARS_1S, pd.DataFrame(rows))


def _kraken_trades(n=N_ROWS, price_fn=lambda i: 60000 + i * 0.5):
    if n == 0:
        return pd.DataFrame(columns=list(S.SCHEMAS[S.CHANNEL_D1_TRADES].columns))
    rows = []
    for i in range(n):
        t = BASE + pd.Timedelta(seconds=i)
        p = price_fn(i)
        rows.append(
            {
                S.VENUE: "kraken", S.SYMBOL: "BTC-USD", S.EVENT_TS: t,
                S.KNOWN_TS: t + pd.Timedelta(seconds=1), S.EVENT_TS_IMPUTED: False,
                "trade_id": str(i), "side": "buy", "price": p, "size": 0.1,
            }
        )
    return S.validate(S.CHANNEL_D1_TRADES, pd.DataFrame(rows))


# --- compare_lse_to_kraken: the decision rule --------------------------------


def test_matching_tapes_verdict_match():
    result = V.compare_lse_to_kraken(_lse_bars(), _kraken_trades())
    assert result["verdict"] == V.VERDICT_MATCH
    assert result["median_abs_dev_bps"] < V.MATCH_THRESHOLD_BPS
    assert result["best_offset"] == 0


def test_consistently_offset_prices_verdict_no_match():
    lse = _lse_bars()
    lse[S.CLOSE] = lse[S.CLOSE] * 1.01  # 100bps off, well past the 5bps bar
    result = V.compare_lse_to_kraken(lse, _kraken_trades())
    assert result["verdict"] == V.VERDICT_NO_MATCH
    assert result["median_abs_dev_bps"] >= V.MATCH_THRESHOLD_BPS


def test_too_few_rows_is_inconclusive_not_a_silent_pass():
    result = V.compare_lse_to_kraken(_lse_bars(n=5), _kraken_trades(n=5))
    assert result["verdict"] == V.VERDICT_INCONCLUSIVE
    assert "too little data" in result["reason"]


def test_empty_kraken_side_is_inconclusive():
    result = V.compare_lse_to_kraken(_lse_bars(), _kraken_trades(n=0))
    assert result["verdict"] == V.VERDICT_INCONCLUSIVE


def test_no_overlapping_time_window_is_inconclusive_not_no_match():
    """Low coverage (no matches within tolerance at any offset) must not be
    silently graded as a price mismatch -- it is a data problem, reported as
    such, never NO_MATCH."""
    far_future_lse = _lse_bars()
    far_future_lse[S.EVENT_TS] = far_future_lse[S.EVENT_TS] + pd.Timedelta(days=10)
    result = V.compare_lse_to_kraken(far_future_lse, _kraken_trades())
    assert result["verdict"] == V.VERDICT_INCONCLUSIVE
    assert "coverage" in result["reason"]


def test_a_constant_offset_is_recovered_and_still_matches():
    """A 3s labeling/clock difference between the two tapes should not by
    itself read as a price mismatch -- the offset search should find it."""
    lse = _lse_bars(offset_seconds=3)
    result = V.compare_lse_to_kraken(lse, _kraken_trades())
    assert result["verdict"] == V.VERDICT_MATCH
    assert result["best_offset"] == -3  # shifting LSE back by 3s realigns it


def test_decision_rule_is_symmetric_around_the_stated_threshold():
    """Prices just inside the threshold match; just outside do not -- proves
    the comparison is against MATCH_THRESHOLD_BPS, not some other number."""
    lse_inside = _lse_bars()
    lse_inside[S.CLOSE] = lse_inside[S.CLOSE] * (1 + (V.MATCH_THRESHOLD_BPS * 0.5) / 1e4)
    assert V.compare_lse_to_kraken(lse_inside, _kraken_trades())["verdict"] == V.VERDICT_MATCH

    lse_outside = _lse_bars()
    lse_outside[S.CLOSE] = lse_outside[S.CLOSE] * (1 + (V.MATCH_THRESHOLD_BPS * 2) / 1e4)
    assert V.compare_lse_to_kraken(lse_outside, _kraken_trades())["verdict"] == V.VERDICT_NO_MATCH


# --- load_kraken_trades: defence in depth ------------------------------------


def test_load_kraken_trades_validates_the_schema(tmp_path):
    bad = pd.DataFrame([{"not": "a trade row"}])
    path = tmp_path / "bad.parquet"
    bad.to_parquet(path)
    with pytest.raises(pandera.errors.SchemaErrors):
        V.load_kraken_trades([path])


def test_load_kraken_trades_concatenates_multiple_files(tmp_path):
    trades = _kraken_trades(n=10)
    p1, p2 = tmp_path / "a.parquet", tmp_path / "b.parquet"
    trades.iloc[:5].to_parquet(p1)
    trades.iloc[5:].to_parquet(p2)
    out = V.load_kraken_trades([p1, p2])
    assert len(out) == 10
    assert (out[S.EVENT_TS].diff().dropna() >= pd.Timedelta(0)).all()  # sorted


def test_load_kraken_trades_empty_paths_returns_correct_columns():
    out = V.load_kraken_trades([])
    assert list(out.columns) == list(S.SCHEMAS[S.CHANNEL_D1_TRADES].columns)


# --- load_lse_bars: reads the research cache, filters to the day -----------


def test_load_lse_bars_filters_to_the_requested_day(tmp_path):
    cache = ResearchCache(source="lse", root=tmp_path)
    two_days = pd.concat([_lse_bars(n=50), _lse_bars(n=50)], ignore_index=True)
    two_days[S.EVENT_TS] = [BASE + pd.Timedelta(seconds=i) for i in range(50)] + [
        BASE + pd.Timedelta(days=1, seconds=i) for i in range(50)
    ]
    cache.write(S.CHANNEL_D1_LSE_BARS_1S, "lse", "BTC-USD", two_days)

    day_one = V.load_lse_bars(cache, "lse", "BTC-USD", BASE)
    assert len(day_one) == 50
    assert (day_one[S.EVENT_TS] < BASE + pd.Timedelta(days=1)).all()


# --- CLI ----------------------------------------------------------------------


def test_main_reports_match(tmp_path, capsys):
    cache = ResearchCache(source="lse", root=tmp_path / "cache")
    cache.write(S.CHANNEL_D1_LSE_BARS_1S, "lse", "BTC-USD", _lse_bars())
    kraken_path = tmp_path / "kraken.parquet"
    _kraken_trades().to_parquet(kraken_path)

    rc = V.main(
        [
            "--symbol", "BTC-USD", "--date", "2026-09-15",
            "--lse-cache-root", str(tmp_path / "cache"),
            "--kraken-parquet", str(kraken_path),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "MATCH" in out


def test_main_refuses_a_missing_kraken_file(tmp_path):
    rc = V.main(
        [
            "--symbol", "BTC-USD", "--date", "2026-09-15",
            "--lse-cache-root", str(tmp_path / "cache"),
            "--kraken-parquet", str(tmp_path / "does-not-exist.parquet"),
        ]
    )
    assert rc == 2
