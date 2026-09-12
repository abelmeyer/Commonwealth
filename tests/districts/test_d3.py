"""District 3 — the Arena's door into the recorded Kalshi tape (D-151).

Everything here runs against a ``MemoryStore`` through the real ``PITLoader``,
so the point-in-time guarantees under test are the shipped ones, not a
re-implementation. No network, no credentials, no ArcticDB.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.loaders import MemoryStore, PITLoader
from cornucopia.recorder import schemas as S
from districts.d3 import D3District, D3Universe
from districts.d3.universe import series_of

VENUE = "kalshi"
SERIES = ["KXFED", "KXCPIYOY"]

T0 = pd.Timestamp("2026-09-01T00:00:00Z")


def _book_row(symbol, known_ts, side="yes", price=43, size=120):
    return {
        S.VENUE: VENUE, S.SYMBOL: symbol, S.EVENT_TS: known_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: True, S.SIDE: side, S.PRICE: price, S.SIZE: size,
        S.IS_SNAPSHOT: True,
    }


def _trade_row(symbol, event_ts, known_ts, trade_id="t1", price=43, size=7):
    return {
        S.VENUE: VENUE, S.SYMBOL: symbol, S.EVENT_TS: event_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False, S.TRADE_ID: trade_id, S.SIDE: "yes",
        S.PRICE: price, S.SIZE: size,
    }


def _resolution_row(symbol, event_ts, known_ts, result="yes", settlement=100):
    return {
        S.VENUE: VENUE, S.SYMBOL: symbol, S.EVENT_TS: event_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False, S.RESULT: result, S.SETTLEMENT_PRICE: settlement,
    }


@pytest.fixture
def store():
    """Two tracked markets and one from an untracked series.

    KXFED-A trades from T0 and resolves at T0+3d; KXCPIYOY-B appears at T0+1d
    and is still open; NOTTRACKED-C is recorded but outside the universe file.
    """
    st = MemoryStore()
    st.ingest(S.CHANNEL_KALSHI_BOOK, pd.DataFrame([
        _book_row("KXFED-A", T0),
        _book_row("KXFED-A", T0 + pd.Timedelta(days=2)),
        _book_row("KXFED-A", T0 + pd.Timedelta(days=2), side="no", price=56, size=80),
        _book_row("KXCPIYOY-B", T0 + pd.Timedelta(days=1)),
        _book_row("NOTTRACKED-C", T0),
    ]))
    st.ingest(S.CHANNEL_KALSHI_TRADES, pd.DataFrame([
        _trade_row("KXFED-A", T0 + pd.Timedelta(hours=1), T0 + pd.Timedelta(hours=1, minutes=2)),
        _trade_row("KXCPIYOY-B", T0 + pd.Timedelta(days=1, hours=1),
                   T0 + pd.Timedelta(days=1, hours=1, minutes=2), trade_id="t2"),
    ]))
    st.ingest(S.CHANNEL_KALSHI_RESOLUTIONS, pd.DataFrame([
        _resolution_row("KXFED-A", T0 + pd.Timedelta(days=3),
                        T0 + pd.Timedelta(days=3, minutes=2)),
    ]))
    return st


@pytest.fixture
def district(store):
    loader = PITLoader(store)
    return D3District(loader, universe=D3Universe(loader, series=SERIES, store=store))


def test_the_series_of_a_market_ticker_is_its_first_segment():
    assert series_of("KXFED-26SEP-T4.00") == "KXFED"
    assert series_of("KXCPIYOY-26NOV-T4.1") == "KXCPIYOY"


def test_the_universe_holds_only_tracked_series(district):
    symbols = {i.symbol for i in district.universe(T0 + pd.Timedelta(days=5))}
    assert symbols == {"KXFED-A", "KXCPIYOY-B"}
    assert "NOTTRACKED-C" not in symbols


def test_the_universe_is_observed_point_in_time(district):
    """A market enters the universe when WE first recorded it, not when the
    venue created it — asking the venue today is the survivorship trap."""
    early = {i.symbol for i in district.universe(T0 + pd.Timedelta(hours=6))}
    assert early == {"KXFED-A"}, "KXCPIYOY-B had not been seen yet"
    later = {i.symbol for i in district.universe(T0 + pd.Timedelta(days=2))}
    assert later == {"KXFED-A", "KXCPIYOY-B"}


def test_a_resolved_market_stays_in_the_universe_with_its_end_date(district):
    by_symbol = {i.symbol: i for i in district.universe(T0 + pd.Timedelta(days=5))}
    resolved = by_symbol["KXFED-A"]
    assert resolved.delisted_ts == T0 + pd.Timedelta(days=3, minutes=2)
    assert resolved.listed_ts == T0
    assert by_symbol["KXCPIYOY-B"].delisted_ts is None


def test_resolutions_are_not_visible_before_we_recorded_them(district):
    """The whole point of reading outcomes on known_ts: a backtest at T+2d
    cannot know how a market settled at T+3d."""
    before = district.resolutions(T0 + pd.Timedelta(days=2))
    assert before.empty
    after = district.resolutions(T0 + pd.Timedelta(days=4))
    assert list(after[S.SYMBOL]) == ["KXFED-A"]
    assert after[S.RESULT].iloc[0] == "yes"
    assert after[S.SETTLEMENT_PRICE].iloc[0] == 100


def test_bars_returns_recorded_trades_over_the_window(district):
    frame = district.bars(T0 + pd.Timedelta(days=5), pd.Timedelta(days=10))
    assert set(frame[S.SYMBOL]) == {"KXFED-A", "KXCPIYOY-B"}
    assert frame[S.KNOWN_TS].is_monotonic_increasing


def test_bars_refuses_a_session_count_because_the_venue_has_no_sessions(district):
    with pytest.raises(TypeError, match="no trading sessions"):
        district.bars(T0 + pd.Timedelta(days=5), 30)


def test_the_book_is_the_last_snapshot_we_had_polled(district):
    instrument = [i for i in district.universe(T0 + pd.Timedelta(days=5)) if i.symbol == "KXFED-A"][0]
    book = district.book(instrument, T0 + pd.Timedelta(days=2, hours=1))
    assert book is not None
    assert book.known_ts == T0 + pd.Timedelta(days=2)
    assert book.bids == ((43.0, 120.0),)   # the venue's YES side, in cents
    assert book.asks == ((56.0, 80.0),)    # the venue's NO side, untransformed
    # nothing had been polled a week before the first snapshot
    assert district.book(instrument, T0 - pd.Timedelta(days=7)) is None


def test_asof_must_be_timezone_aware(district):
    with pytest.raises(ValueError, match="tz-aware"):
        district.universe(pd.Timestamp("2026-09-05"))


def test_the_cost_model_is_the_pre_registered_kalshi_fee(district):
    """RULES §3's worked example: 100 contracts at 50¢ costs $1.75, which on
    $50 of notional is 350 bps."""
    bps, std = district.costs()("KXFED-A", 100, urgency=0.5, tod=0.5)
    assert bps == pytest.approx(350.0)
    assert std == 0.0


def test_execution_is_a_stub_that_refuses(district):
    adapter = district.execute()
    assert adapter.mode == "paper_stub"
    with pytest.raises(Exception):
        adapter.submit_order(
            [i for i in district.universe(T0 + pd.Timedelta(days=5))][0], "buy", 1
        )


def test_a_holdout_bound_district_refuses_the_window_before_reading(store):
    """The refusal must not depend on what the store happens to hold — it
    fires on the request, the way the loader's does."""
    from holdout import HoldoutBoundary, HoldoutReachError

    loader = PITLoader(store)
    # D3 is forward-from-registration (RULES §1): everything after the moment
    # the tribute registered is its holdout.
    boundary = HoldoutBoundary(
        district="D3",
        registered_at=T0 - pd.Timedelta(days=1),
        forward_boundary=T0 - pd.Timedelta(days=1),
    )
    district = D3District(
        loader, universe=D3Universe(loader, series=SERIES, store=store), holdout=boundary
    )
    with pytest.raises(HoldoutReachError):
        district.bars(T0 + pd.Timedelta(days=5), pd.Timedelta(days=2))
    with pytest.raises(HoldoutReachError):
        district.resolutions(T0 + pd.Timedelta(days=5), pd.Timedelta(days=2))
