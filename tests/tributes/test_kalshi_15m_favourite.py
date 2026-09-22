"""H8 (T-0008) — favourite-at-T-minus-8, held to settlement, no exceptions.

Two claims matter more than the rest:

* the strategy fires exactly once, only at the exact candle bucket that is
  ``lead_minutes`` before settlement, and only when the favourite's ask sits
  in the registered band (:func:`test_enters_once_at_the_exact_threshold_bucket`,
  :func:`test_silent_out_of_band_at_threshold`, :func:`test_silent_on_a_null_ask_at_threshold`);
* nothing that happens to price AFTER entry — including a collapse straight
  through the published bot's 40-cent stop — ever produces a second order
  (:func:`test_a_post_entry_collapse_through_the_published_stop_produces_no_exit`).
  That is the structural "no stop, no take-profit" claim the manifest makes;
  a strategy that emitted an exit order here would be trading a different,
  unregistered hypothesis.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.orders import Side
from tests.tributes.helpers import candle_ctx
from tributes.calibration.kalshi_15m_favourite import (
    DEFAULT_BAND_HI,
    DEFAULT_BAND_LO,
    DEFAULT_LEAD_MINUTES,
    KalshiFavouriteStrategy,
    parse_settlement_time,
)

SYMBOL = "KXBTC15M-26SEP151530-30"  # a real ticker from the droplet's tape
SETTLE = pd.Timestamp("2026-09-15T19:30:00Z")  # 15:30 US Eastern (EDT) that day
THRESHOLD = SETTLE - pd.Timedelta(minutes=DEFAULT_LEAD_MINUTES)


def test_ticker_settlement_time_is_parsed_without_reading_any_data():
    assert parse_settlement_time(SYMBOL) == SETTLE


@pytest.mark.parametrize(
    "ticker,utc",
    [
        # Three tickers from the droplet's own 2026-09-16 QC report, whose recorded
        # trades cluster in the quarter hour before these instants (D-183).
        ("KXBTC15M-26SEP151530-30", "2026-09-15T19:30:00Z"),
        ("KXBTC15M-26SEP142345-45", "2026-09-15T03:45:00Z"),
        ("KXETH15M-26SEP150030-30", "2026-09-15T04:30:00Z"),
        # Standard time: the same wall clock is UTC-5 in January.
        ("KXSOL15M-27JAN051200-00", "2027-01-05T17:00:00Z"),
    ],
)
def test_real_tickers_parse_in_kalshi_eastern_time(ticker, utc):
    assert parse_settlement_time(ticker) == pd.Timestamp(utc)


@pytest.mark.parametrize(
    "ticker",
    ["KXBTC15M-26SEP15-1200", "KXBTC15M-26SEP151530-45", "KXBTC15M-26SEP151530", "KXBTC15M-26SEP151530-30-x"],
)
def test_fixture_style_and_inconsistent_tickers_never_parse(ticker):
    assert parse_settlement_time(ticker) is None


def test_an_unparseable_ticker_never_trades():
    strat = KalshiFavouriteStrategy("WEIRD-TICKER")
    assert strat._threshold is None
    orders = strat(candle_ctx("WEIRD-TICKER", known_ts=THRESHOLD, yes_bid_close=86, yes_ask_close=90))
    assert orders is None


def test_enters_once_at_the_exact_threshold_bucket():
    strat = KalshiFavouriteStrategy(SYMBOL)
    # Earlier candles, even if in-band, must not trigger an entry.
    early = THRESHOLD - pd.Timedelta(minutes=3)
    assert strat(candle_ctx(SYMBOL, known_ts=early, yes_bid_close=86, yes_ask_close=90)) is None

    orders = strat(candle_ctx(SYMBOL, known_ts=THRESHOLD, yes_bid_close=86, yes_ask_close=90))
    assert orders is not None
    [order] = orders
    assert order.asset == SYMBOL
    assert order.side is Side.BUY  # favourite is YES (mid 88 >= 50)
    assert order.size == 1.0
    assert order.known_ts == THRESHOLD

    # A later candle at the same or a different ask must never re-trigger.
    later = THRESHOLD + pd.Timedelta(minutes=1)
    assert strat(candle_ctx(SYMBOL, known_ts=later, yes_bid_close=80, yes_ask_close=91)) is None


def test_no_favourite_side_is_bought_when_no_is_the_favourite():
    strat = KalshiFavouriteStrategy(SYMBOL)
    # mid = (6 + 12) / 2 = 9 < 50 -> favourite is NO, ask = 100 - yes_bid = 94... out of band.
    # Pick values so NO's ask lands in-band: yes_bid=10 -> no_ask=90.
    orders = strat(candle_ctx(SYMBOL, known_ts=THRESHOLD, yes_bid_close=10, yes_ask_close=14))
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL  # favourite is NO


def test_silent_out_of_band_at_threshold():
    strat = KalshiFavouriteStrategy(SYMBOL)
    # yes_ask_close = 60: favourite yes ask 60, below band_lo (85).
    assert strat(candle_ctx(SYMBOL, known_ts=THRESHOLD, yes_bid_close=55, yes_ask_close=60)) is None


def test_silent_on_a_null_ask_at_threshold():
    """Amendment 7 clause 2: no ask, no fill — so the strategy must not even try."""
    strat = KalshiFavouriteStrategy(SYMBOL)
    assert strat(candle_ctx(SYMBOL, known_ts=THRESHOLD, yes_bid_close=86, yes_ask_close=None)) is None


def test_silent_when_the_exact_threshold_bucket_is_missing():
    """Conservative reading (module docstring): a missing exact bucket is no
    entry, never a fallback to an earlier or later quote."""
    strat = KalshiFavouriteStrategy(SYMBOL)
    before = THRESHOLD - pd.Timedelta(minutes=1)
    after = THRESHOLD + pd.Timedelta(minutes=1)
    assert strat(candle_ctx(SYMBOL, known_ts=before, yes_bid_close=86, yes_ask_close=90)) is None
    assert strat(candle_ctx(SYMBOL, known_ts=after, yes_bid_close=86, yes_ask_close=90)) is None


def test_a_post_entry_collapse_through_the_published_stop_produces_no_exit():
    """The central structural claim: no stop, no take-profit, by construction.

    A strategy carrying even a latent stop would emit a second order the
    moment the bid crossed 40. This strategy has no code path that could.
    """
    strat = KalshiFavouriteStrategy(SYMBOL)
    entry = strat(candle_ctx(SYMBOL, known_ts=THRESHOLD, yes_bid_close=86, yes_ask_close=90))
    assert entry is not None

    # Walk the bid straight through the published bot's 40-cent stop, all the
    # way to a near-total collapse, one candle per minute to settlement.
    collapsing_bids = [80, 60, 40, 30, 15, 5, 1]
    for i, bid in enumerate(collapsing_bids, start=1):
        known_ts = THRESHOLD + pd.Timedelta(minutes=i)
        orders = strat(candle_ctx(SYMBOL, known_ts=known_ts, yes_bid_close=bid, yes_ask_close=bid + 2))
        assert orders is None, f"strategy emitted an order after entry at bid={bid}"


def test_ignores_other_markets_and_other_channels():
    strat = KalshiFavouriteStrategy(SYMBOL)
    assert strat(candle_ctx("KXETH15M-26SEP151530-30", known_ts=THRESHOLD, yes_bid_close=86, yes_ask_close=90)) is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lead_minutes": 0},
        {"band_lo": 0, "band_hi": 93},
        {"band_lo": 95, "band_hi": 93},
        {"band_lo": 85, "band_hi": 100},
        {"size": 0.0},
    ],
)
def test_constructor_rejects_degenerate_parameters(kwargs):
    with pytest.raises(ValueError):
        KalshiFavouriteStrategy(SYMBOL, **kwargs)


def test_registered_defaults_match_the_manifest():
    """RULES-pre-registration drift alarm: these three numbers are quoted,
    not chosen — funnel.bindings._t0008 copies them from the manifest text."""
    assert DEFAULT_LEAD_MINUTES == 8
    assert DEFAULT_BAND_LO == 85
    assert DEFAULT_BAND_HI == 93
