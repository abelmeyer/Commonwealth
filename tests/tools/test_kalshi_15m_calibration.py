"""The 15-minute census on planted synthetic markets with answers known in advance.

Every property this tool promises is pinned here: it reads the quote strictly
at-or-before T−8 on ``known_ts``, it derives asks from the opposite side's raw
bids, it counts in-band entries per series per day, it measures where a stop
would have filled from the bid path alone, and — the one that matters most —
it never reports how often the favourite won.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.kalshi.backfill_schemas import (
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
)
from cornucopia.loaders.store import MemoryStore
from cornucopia.recorder import schemas as S
from tools import kalshi_15m_calibration as C

UTC = "UTC"
T0 = pd.Timestamp("2026-09-15T12:00:00Z")  # a settlement instant


def _book_rows(symbol, known_ts, yes_bid, no_bid):
    rows = []
    for side, px in (("yes", yes_bid), ("no", no_bid)):
        if px is None:
            continue
        rows.append({
            S.VENUE: C.VENUE, S.SYMBOL: symbol, S.EVENT_TS: known_ts, S.KNOWN_TS: known_ts,
            S.EVENT_TS_IMPUTED: True, S.SIDE: side, S.PRICE: int(px), S.SIZE: 10, S.IS_SNAPSHOT: True,
        })
    return rows


def _resolution_row(symbol, settle_ts, result, polled_after=pd.Timedelta(seconds=30)):
    return {
        S.VENUE: C.VENUE, S.SYMBOL: symbol, S.EVENT_TS: settle_ts,
        S.KNOWN_TS: settle_ts + polled_after, S.EVENT_TS_IMPUTED: False,
        S.RESULT: result, S.SETTLEMENT_PRICE: 100 if result == "yes" else (0 if result == "no" else None),
    }


def _market(store, symbol, settle_ts, path, result="yes"):
    """``path`` is [(minutes_before_settle, yes_bid, no_bid), ...]."""
    rows = []
    for mins, yb, nb in path:
        rows += _book_rows(symbol, settle_ts - pd.Timedelta(minutes=mins), yb, nb)
    store.ingest(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    # A one-row frame with a None settlement_price types the column `object`;
    # the recorder's real batches carry ints and NA as a nullable integer.
    res = pd.DataFrame([_resolution_row(symbol, settle_ts, result)])
    res[S.SETTLEMENT_PRICE] = res[S.SETTLEMENT_PRICE].astype("float64")
    store.ingest(S.CHANNEL_KALSHI_RESOLUTIONS, res)


def _candle_row(symbol, known_ts, yes_bid_close, yes_ask_close, price_close=None):
    return {
        S.VENUE: C.VENUE, S.SYMBOL: symbol, S.EVENT_TS: known_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False,
        S.YES_BID_CLOSE: yes_bid_close, S.YES_ASK_CLOSE: yes_ask_close,
        S.PRICE_CLOSE: price_close, S.VOLUME: None, S.OPEN_INTEREST: None,
    }


def _candle_resolution_row(symbol, settle_ts, result):
    # Backfilled rows carry no polling latency (D-174): known_ts is the
    # venue's own settlement instant, not a receipt stamp offset from it.
    return {
        S.VENUE: C.VENUE, S.SYMBOL: symbol, S.EVENT_TS: settle_ts,
        S.KNOWN_TS: settle_ts, S.EVENT_TS_IMPUTED: False,
        S.RESULT: result, S.SETTLEMENT_PRICE: 100 if result == "yes" else (0 if result == "no" else None),
    }


def _candle_market(store, symbol, settle_ts, path, result="yes"):
    """``path`` is [(minutes_before_settle, yes_bid_close, yes_ask_close), ...]."""
    rows = [
        _candle_row(symbol, settle_ts - pd.Timedelta(minutes=mins), yb, ya)
        for mins, yb, ya in path
    ]
    candles = pd.DataFrame(rows)
    for col in (S.YES_BID_CLOSE, S.YES_ASK_CLOSE, S.PRICE_CLOSE, S.VOLUME, S.OPEN_INTEREST):
        candles[col] = candles[col].astype("float64")
    store.ingest(CHANNEL_KALSHI_CANDLES, candles)
    res = pd.DataFrame([_candle_resolution_row(symbol, settle_ts, result)])
    res[S.SETTLEMENT_PRICE] = res[S.SETTLEMENT_PRICE].astype("float64")
    store.ingest(CHANNEL_KALSHI_RESOLUTIONS_HIST, res)


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def candle_store():
    return MemoryStore(schemas=BACKFILL_SCHEMAS)


def _census(store, **kw):
    return C.run_census(
        store, start=T0 - pd.Timedelta(days=2), end=T0 + pd.Timedelta(hours=1), **kw
    )


def _candle_census(store, **kw):
    return C.run_census(
        store, start=T0 - pd.Timedelta(days=2), end=T0 + pd.Timedelta(hours=1),
        source="candles", **kw
    )


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------


def test_asks_are_derived_from_the_opposite_sides_raw_bid():
    """The recorder stores NO bids in NO cents. YES ask = 100 − best NO bid."""
    q = C.Quote(known_ts=T0, yes_bid=88, no_bid=10)
    assert q.yes_ask == 90 and q.no_ask == 12
    assert q.mid == 89.0 and q.favourite == "yes"
    assert q.favourite_ask() == 90 and q.favourite_bid() == 88


def test_a_no_favourite_is_priced_from_the_yes_bid():
    q = C.Quote(known_ts=T0, yes_bid=8, no_bid=90)
    assert q.favourite == "no"
    assert q.favourite_ask() == 92 and q.favourite_bid() == 90


def test_a_one_sided_book_has_no_favourite():
    assert C.Quote(known_ts=T0, yes_bid=88, no_bid=None).favourite is None


# ---------------------------------------------------------------------------
# The two-timestamp discipline
# ---------------------------------------------------------------------------


def test_the_quote_is_the_last_snapshot_at_or_before_T_minus_lead(store):
    """A later poll — even one second later — must not be read."""
    sym = "KXBTC15M-26SEP15-1200"
    _market(store, sym, T0, [
        (9.0, 80, 18),      # 9 min out: fav ask 82 — outside the band
        (8.0, 88, 10),      # exactly T−8: fav ask 90 — in band; this one must be chosen
        (7.9, 95, 3),       # after: must be ignored for the entry read
    ])
    c = _census(store)
    obs = c.observations[0]
    assert obs.quote.known_ts == T0 - pd.Timedelta(minutes=8)
    assert obs.fav_ask == 90 and obs.in_band


def test_no_book_at_or_before_asof_is_counted_not_invented(store):
    sym = "KXETH15M-26SEP15-1200"
    _market(store, sym, T0, [(7.0, 88, 10)])   # only a snapshot AFTER T−8
    c = _census(store)
    assert c.no_book_at_asof == 1
    assert c.in_band() == []


# ---------------------------------------------------------------------------
# Counting
# ---------------------------------------------------------------------------


def test_entries_are_counted_per_series_per_day_and_only_in_band(store):
    _market(store, "KXBTC15M-26SEP15-1200", T0, [(8, 88, 10)])                      # ask 90, in
    _market(store, "KXBTC15M-26SEP15-1215", T0 + pd.Timedelta(minutes=15), [(8, 60, 38)])  # ask 62, out
    _market(store, "KXSOL15M-26SEP15-1200", T0, [(8, 4, 92)])                       # NO fav, ask 96, out (>93)
    _market(store, "KXSOL15M-26SEP15-1215", T0 + pd.Timedelta(minutes=15), [(8, 6, 89)])   # NO fav, ask 94, out
    _market(store, "KXSOL15M-26SEP15-1230", T0 + pd.Timedelta(minutes=30), [(8, 8, 87)])   # NO fav, ask 92, in
    c = _census(store)
    e = c.entries_per_series_day().set_index("series")["entries"].to_dict()
    assert e == {"KXBTC15M": 1, "KXSOL15M": 1}


def test_series_outside_the_requested_set_are_ignored(store):
    _market(store, "KXFED-26SEP-T4.00", T0, [(8, 88, 10)])
    c = _census(store)
    assert c.observations == []


def test_void_markets_are_counted_and_not_treated_as_entries(store):
    _market(store, "KXBTC15M-26SEP15-1200", T0, [(8, 88, 10)], result="void")
    c = _census(store)
    assert c.voided == 1 and c.in_band() == []


# ---------------------------------------------------------------------------
# Where a stop fills — the number the published bot cannot measure
# ---------------------------------------------------------------------------


def test_stop_fill_is_read_from_the_favourites_bid_path_after_asof(store):
    sym = "KXBTC15M-26SEP15-1200"
    _market(store, sym, T0, [
        (8, 88, 10),   # entry: fav YES, ask 90
        (6, 70, 28),   # YES bid 70 — above the 40 stop
        (4, 35, 63),   # YES bid 35 — FIRST crossing below 40: a stop fills here, not at 40
        (2, 12, 86),   # YES bid 12 — the low
        (1, 55, 43),   # recovers — irrelevant to this measurement, by design
    ], result="yes")
    c = _census(store)
    obs = c.in_band()[0]
    assert obs.crossed_stop
    assert obs.bid_at_first_cross == 35
    assert obs.min_bid_after_asof == 12
    sf = c.stop_fill_summary()
    assert sf["crossed"] == 1 and sf["bid_at_first_cross_median"] == 35.0 and sf["min_bid_median"] == 12.0


def test_a_favourite_that_never_crosses_the_stop_is_not_a_crossing(store):
    _market(store, "KXBTC15M-26SEP15-1200", T0, [(8, 88, 10), (4, 91, 7), (1, 97, 2)])
    c = _census(store)
    assert not c.in_band()[0].crossed_stop
    assert c.stop_fill_summary()["crossed"] == 0


def test_stop_fill_is_outcome_agnostic(store):
    """The same bid path yields the same measurement whether the market
    resolved YES or NO — the tool conditions on the path, never the result."""
    path = [(8, 88, 10), (4, 30, 68), (1, 20, 78)]
    _market(store, "KXBTC15M-26SEP15-1200", T0, path, result="yes")
    _market(store, "KXBTC15M-26SEP15-1215", T0 + pd.Timedelta(minutes=15), path, result="no")
    c = _census(store)
    fills = sorted(o.bid_at_first_cross for o in c.in_band())
    assert fills == [30, 30]


# ---------------------------------------------------------------------------
# The line this tool will not cross
# ---------------------------------------------------------------------------


def test_the_report_never_states_a_win_rate(store):
    """T-0008's registered question is how often the favourite won. Answering
    it here, before registration and outside the funnel, would spend the
    trial without counting it. The rendered report must not contain it."""
    for i, res in enumerate(["yes", "yes", "no", "yes"]):
        _market(store, f"KXBTC15M-26SEP15-{1200 + 15 * i}", T0 + pd.Timedelta(minutes=15 * i), [(8, 88, 10)], result=res)
    c = _census(store)
    text = C.render(c, T0 - pd.Timedelta(days=2), T0)
    for banned in ("win rate:", "won ", "resolved yes", "hit rate", "75%", "3/4", "3 of 4"):
        assert banned not in text.lower(), banned
    assert "never the win rate" in text.lower()
    assert "Not reported here, on purpose" in text


def test_the_census_object_carries_results_but_no_aggregate_exposes_them(store):
    """Per-market rows keep the result (the funnel will need it); no summary
    method aggregates it. If someone adds one, this is where it fails."""
    _market(store, "KXBTC15M-26SEP15-1200", T0, [(8, 88, 10)], result="yes")
    c = _census(store)
    assert c.observations[0].result == "yes"
    aggregates = {n for n in dir(c) if not n.startswith("_") and callable(getattr(c, n))}
    assert aggregates == {"in_band", "entries_per_series_day", "spread_summary", "stop_fill_summary"}


# ---------------------------------------------------------------------------
# The fee table
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("entry, fee_cents", [(80, 1.12), (85, 0.90), (88, 0.74), (93, 0.46)])
def test_hold_to_settlement_break_even_is_entry_plus_fee(entry, fee_cents):
    r = C.hold_to_settlement_break_even(entry)
    assert r["fee_cents"] == pytest.approx(fee_cents, abs=0.005)
    assert r["break_even_win_rate"] == pytest.approx((entry + fee_cents) / 100, abs=1e-4)
    # At fair odds every entry loses exactly the fee: the cushion IS minus the fee.
    assert r["cushion_pp"] == pytest.approx(-fee_cents, abs=0.005)


def test_the_band_in_the_manifest_is_where_the_fee_hurdle_is_under_one_point():
    """T-0008 pre-commits calibration_gap_pp_below: 1.0 and band [85, 93]. The
    band must be exactly where the fee hurdle sits under that floor."""
    under = [c for c in range(70, 100) if C.hold_to_settlement_break_even(c)["fee_cents"] < 1.0]
    assert min(under) <= 85 and 93 in under
    assert C.hold_to_settlement_break_even(80)["fee_cents"] > 1.0, "80¢ — the published bottom — is over the floor"


# ---------------------------------------------------------------------------
# The candle source (RULES Amendment 7; D-174, D-179) — not the same
# measurement as the book, and the report must say so.
# ---------------------------------------------------------------------------


def test_quotes_from_candles_route_close_prices_like_a_book_snapshot():
    df = pd.DataFrame([{S.KNOWN_TS: T0, S.YES_BID_CLOSE: 88.0, S.YES_ASK_CLOSE: 90.0}])
    q = C.quotes_from_candles(df)[0]
    assert q.yes_bid == 88 and q.yes_ask == 90
    assert q.favourite == "yes" and q.favourite_ask() == 90 and q.favourite_bid() == 88


def test_quotes_from_candles_route_a_nan_close_to_no_quote_not_a_quote_of_zero():
    """A NaN close is 'no quote on that side', never a bid/ask of zero — on
    one side alone, and on both at once."""
    df = pd.DataFrame([
        {S.KNOWN_TS: T0, S.YES_BID_CLOSE: float("nan"), S.YES_ASK_CLOSE: 90.0},
        {S.KNOWN_TS: T0 + pd.Timedelta(minutes=1), S.YES_BID_CLOSE: 88.0, S.YES_ASK_CLOSE: float("nan")},
        {S.KNOWN_TS: T0 + pd.Timedelta(minutes=2), S.YES_BID_CLOSE: float("nan"), S.YES_ASK_CLOSE: float("nan")},
    ])
    no_bid, no_ask, both_absent = C.quotes_from_candles(df)
    assert no_bid.yes_bid is None and no_bid.yes_ask == 90
    assert no_ask.yes_bid == 88 and no_ask.yes_ask is None
    assert both_absent.yes_bid is None and both_absent.yes_ask is None and both_absent.favourite is None


def test_book_and_candle_sources_agree_on_in_band_entry_when_close_equals_book_snapshot(store, candle_store):
    """Same market, same instant: the book's derived ask and the candle's own
    ask close are the same number here, so the two sources must not disagree
    about whether it was an entry."""
    sym = "KXBTC15M-26SEP15-1200"
    _market(store, sym, T0, [(8, 88, 10)])  # book: YES bid 88, NO bid 10 -> fav ask 90
    _candle_market(candle_store, sym, T0, [(8, 88.0, 90.0)])  # candle close: bid 88, ask 90 — matches
    book_obs = _census(store).observations[0]
    candle_obs = _candle_census(candle_store).observations[0]
    assert book_obs.in_band and candle_obs.in_band
    assert book_obs.fav_ask == candle_obs.fav_ask == 90
    assert book_obs.fav_bid == candle_obs.fav_bid == 88


def test_candle_stop_fill_path_reads_the_favourites_bid_close(candle_store):
    sym = "KXBTC15M-26SEP15-1200"
    _candle_market(candle_store, sym, T0, [
        (8, 88.0, 90.0),   # entry: fav YES, ask 90
        (6, 70.0, 72.0),   # bid 70 — above the 40 stop
        (4, 35.0, 37.0),   # bid 35 — first crossing below 40
        (2, 12.0, 14.0),   # the low
    ])
    c = _candle_census(candle_store)
    obs = c.in_band()[0]
    assert obs.crossed_stop and obs.bid_at_first_cross == 35 and obs.min_bid_after_asof == 12


def test_candle_report_names_the_source_and_the_one_minute_fidelity_caveat(candle_store):
    sym = "KXBTC15M-26SEP15-1200"
    _candle_market(candle_store, sym, T0, [(8, 88.0, 90.0)])
    c = _candle_census(candle_store)
    text = C.render(c, T0 - pd.Timedelta(days=2), T0).lower()
    assert "source: candles" in text
    assert "1-minute" in text and "close" in text
    assert "understate" in text and "stop" in text
    assert "polling latency" in text


def test_book_report_names_the_book_source(store):
    _market(store, "KXBTC15M-26SEP15-1200", T0, [(8, 88, 10)])
    text = C.render(_census(store), T0 - pd.Timedelta(days=2), T0).lower()
    assert "source: book" in text


def test_the_report_never_states_a_win_rate_on_candles(candle_store):
    """The candle path is bound by the same refusal as the book path: T-0008's
    win rate is never computed here, on either source."""
    for i, res in enumerate(["yes", "yes", "no", "yes"]):
        _candle_market(
            candle_store, f"KXBTC15M-26SEP15-{1200 + 15 * i}",
            T0 + pd.Timedelta(minutes=15 * i), [(8, 88.0, 90.0)], result=res,
        )
    c = _candle_census(candle_store)
    text = C.render(c, T0 - pd.Timedelta(days=2), T0)
    for banned in ("win rate:", "won ", "resolved yes", "hit rate", "75%", "3/4", "3 of 4"):
        assert banned not in text.lower(), banned
    assert "never the win rate" in text.lower()
    assert "Not reported here, on purpose" in text


def test_an_unknown_source_is_refused():
    with pytest.raises(ValueError):
        _census(MemoryStore(), source="nonsense")
