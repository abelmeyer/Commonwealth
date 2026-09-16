"""D3 Kalshi poller: normalization, dedup, and fault-isolation behavior.

All tests use an injected fake fetch (canned API payloads) and a fake writer —
no network, no ArcticDB.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.kalshi import normalize as N
from cornucopia.kalshi.client import KalshiClient
from cornucopia.kalshi.config import KalshiPollerConfig
from cornucopia.kalshi.poller import KalshiPoller
from cornucopia.recorder import schemas as S

RECEIPT = 1_785_715_200.0  # 2026-08-03T00:00:00Z


# -- normalization ------------------------------------------------------------

def test_book_snapshot_rows_are_imputed_and_schema_valid():
    book = {"yes": [[43, 120], [42, 50]], "no": [[56, 80]]}
    rows = N.normalize_book("KXCPIYOY-26AUG-T3.0", book, RECEIPT)
    assert len(rows) == 3
    df = S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    assert df[S.EVENT_TS_IMPUTED].all(), "poll snapshots have no exchange ts; imputation must be explicit"
    assert (df[S.EVENT_TS] == df[S.KNOWN_TS]).all()


def test_one_sided_or_empty_book_is_legitimate():
    assert len(N.normalize_book("T", {"yes": [[50, 1]]}, RECEIPT)) == 1
    assert N.normalize_book("T", {}, RECEIPT) == []


def test_trade_rows_keep_venue_event_time_and_polling_latency():
    trades = [{"trade_id": "abc", "taker_side": "yes", "yes_price": 43, "count": 7,
               "created_time": "2026-08-02T23:59:00Z"}]
    rows = N.normalize_trades("T", trades, RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_TRADES, pd.DataFrame(rows))
    assert not df[S.EVENT_TS_IMPUTED].any()
    latency = (df[S.KNOWN_TS] - df[S.EVENT_TS]).iloc[0]
    assert latency == pd.Timedelta(seconds=60), "known_ts must carry the honest polling delay"


def test_trade_without_id_is_dropped_not_stored():
    rows = N.normalize_trades("T", [{"taker_side": "no", "yes_price": 10, "count": 1}], RECEIPT)
    assert rows == []


# -- poller wiring ------------------------------------------------------------

PAYLOADS = {
    "/markets?series_ticker=GOODSERIES&status=open": {
        "markets": [{"ticker": "GOOD-M1"}], "cursor": None},
    "/markets/GOOD-M1/orderbook": {
        "orderbook": {"yes": [[43, 120]], "no": [[56, 80]]}},
    "/markets/trades?ticker=GOOD-M1": {
        "trades": [
            {"trade_id": "t1", "taker_side": "yes", "yes_price": 43, "count": 7,
             "created_time": "2026-08-02T23:59:00Z"},
            {"trade_id": "t2", "taker_side": "no", "yes_price": 42, "count": 3,
             "created_time": "2026-08-02T23:59:30Z"},
        ]},
    # Ended markets. Only `settled` is canned; any other status raises out of
    # `fake_fetch`, which is what the live API does to `status=finalized`
    # (HTTP 400) and what the old fixture hid by mocking it as valid (D-167).
    "/markets?series_ticker=GOODSERIES&status=settled": {
        "markets": [{"ticker": "GOOD-M0", "result": "yes",
                     "close_time": "2026-08-01T18:00:00Z"}], "cursor": None},
}


def fake_fetch(url: str, timeout: float) -> dict:
    path = url.split("/trade-api/v2", 1)[1]
    # strip pagination/min_ts noise so canned keys stay readable
    path = path.replace("&cursor=", "").split("&min_ts=")[0].split("&min_close_ts=")[0]
    if "BADSERIES" in path:
        raise RuntimeError("HTTP 404: series not found")
    if path not in PAYLOADS:
        raise AssertionError(f"unexpected request {path}")
    return PAYLOADS[path]


class FakeWriter:
    def __init__(self):
        self.batches = []

    def write(self, channel, df):
        # storage re-validates on write; the fake preserves that contract
        S.validate(channel, df)
        self.batches.append((channel, df))
        return len(df)


class FakeClock:
    def __init__(self, start=RECEIPT):
        self.now = start

    def time(self):
        self.now += 1.0
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def make_poller(tmp_path, series):
    universe = tmp_path / "d3.yaml"
    universe.write_text("series:\n" + "".join(f"  - {s}\n" for s in series))
    config = KalshiPollerConfig(universe_path=universe)
    client = KalshiClient(config.api_base, config.request_timeout, fetch=fake_fetch)
    return KalshiPoller(config, client=client, writer=FakeWriter(), clock=FakeClock())


def test_cycle_polls_writes_and_validates(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])
    stats = poller.run_cycle()
    assert stats.ok and stats.markets_polled == 1
    channels = [c for c, _ in poller.writer.batches]
    assert channels == [S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES,
                        S.CHANNEL_KALSHI_RESOLUTIONS]
    assert stats.book_rows == 2 and stats.trade_rows == 2
    assert stats.resolution_rows == 1, "how a market ended is the D3 outcome (D-151)"


def test_bad_series_degrades_cycle_instead_of_killing_it(tmp_path):
    poller = make_poller(tmp_path, ["BADSERIES", "GOODSERIES"])
    stats = poller.run_cycle()
    assert stats.markets_polled == 1, "the good series must still be polled"
    assert [name for name, _ in stats.failures] == ["BADSERIES"]
    assert not stats.ok


def test_overlapping_polls_do_not_double_count_trades(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])
    first = poller.run_cycle()
    second = poller.run_cycle()  # same canned trades come back inside the overlap
    assert first.trade_rows == 2
    assert second.trade_rows == 0, "trade ids seen last cycle must be deduplicated"
    assert second.book_rows == 2, "book snapshots are per-cycle and must keep flowing"


def test_failed_cycles_alert_once_then_recovery_alerts(tmp_path):
    poller = make_poller(tmp_path, ["BADSERIES"])
    sent = []
    poller.alerter.send = lambda title, message, severity="info": sent.append((title, severity))
    for _ in range(poller.config.alert_after_failed_cycles + 1):
        poller.run_cycle()
    assert sent == [("Kalshi poller failing", "warn")], "alert exactly once, not every cycle"

    poller.universe = {"series": ["GOODSERIES"]}
    poller.run_cycle()
    assert sent[-1] == ("Kalshi poller recovered", "info")


def test_universe_file_must_be_non_empty(tmp_path):
    empty = tmp_path / "d3.yaml"
    empty.write_text("series: []\n")
    with pytest.raises(ValueError, match="non-empty"):
        KalshiPollerConfig(universe_path=empty).load_universe()


# -- venue field-shape robustness (D-049; live incident 2026-08-04) -----------
#
# The first live --once run failed EVERY market with KeyError 'yes_price' while
# the series tickers themselves were valid: the venue's trade payload did not
# match our first guess at its field names, and the exception raised past the
# book write, so a trades-shape problem cost the books too. Trades are now
# parsed defensively and counted when unreadable; books are written first.

def test_trade_price_derived_from_no_price_when_yes_price_absent():
    trades = [{"trade_id": "t1", "taker_side": "no", "no_price": 57, "count": 4}]
    rows = N.normalize_trades("T", trades, RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_TRADES, pd.DataFrame(rows))
    assert df[S.PRICE].iloc[0] == 43, "YES + NO = 100c on a Kalshi binary"


def test_alternate_field_spellings_are_accepted():
    trades = [{"trade_id": "t1", "side": "YES", "price": 43, "size": 7}]
    rows = N.normalize_trades("T", trades, RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_TRADES, pd.DataFrame(rows))
    assert df[S.SIDE].iloc[0] == "yes" and df[S.SIZE].iloc[0] == 7


def test_unreadable_trade_is_skipped_not_raised(caplog):
    trades = [
        {"trade_id": "t1", "taker_side": "yes", "count": 7},          # no price at all
        {"trade_id": "t2", "taker_side": "yes", "yes_price": 43, "count": 7},
    ]
    rows = N.normalize_trades("T", trades, RECEIPT)
    assert len(rows) == 1, "the readable trade must survive its unreadable neighbour"


def test_out_of_range_prices_are_skipped_before_the_schema_rejects_them():
    trades = [{"trade_id": "t1", "taker_side": "yes", "yes_price": 0, "count": 1}]
    assert N.normalize_trades("T", trades, RECEIPT) == []


def test_malformed_book_levels_are_skipped_not_raised():
    book = {"yes": [[43, 120], [], [999, 5], ["x", "y"]], "no": [[56, 80]]}
    rows = N.normalize_book("T", book, RECEIPT)
    S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    assert len(rows) == 2, "only the two well-formed, in-range levels survive"


def test_book_is_written_even_when_the_trades_leg_fails(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])

    def exploding_trades(ticker, min_ts=None):
        raise RuntimeError("HTTP 500 from /markets/trades")

    poller.client.trades = exploding_trades
    stats = poller.run_cycle()
    channels = [c for c, _ in poller.writer.batches]
    assert S.CHANNEL_KALSHI_BOOK in channels, "the book snapshot must survive a trades failure"
    assert stats.book_rows == 2


def test_unparseable_trades_are_counted_in_cycle_stats(tmp_path):
    poller = make_poller(tmp_path, ["GOODSERIES"])
    poller.client.trades = lambda ticker, min_ts=None: [
        {"trade_id": "t9", "taker_side": "yes", "count": 1}  # priceless
    ]
    stats = poller.run_cycle()
    assert stats.dropped_unparseable == 1
    assert "dropped_unparseable=1" in stats.summary(), "silent data loss is the thing we refuse"


def test_sub_one_contract_count_is_reported_not_silently_dropped(caplog):
    """D-066: the last silent `continue` in normalize_trades now reports.

    A readable trade whose count rounds below one contract was dropped with no
    log line at all, so a 4%-of-trades loss looked identical to a clean run.
    The raw count has to reach the operator: it is the one fact that decides
    whether fractional counts mean the rounding is wrong.
    """
    import logging
    N._seen_shapes.clear()
    trade = {"trade_id": "t1", "taker_side": "yes", "yes_price_dollars": 0.43, "count_fp": 0.4}
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        rows = N.normalize_trades("KXTEST", [trade], RECEIPT)
    assert rows == [], "a sub-one-contract trade is still not storable"
    assert "0.4" in caplog.text, "the RAW count must reach the operator, not just the verdict"
    assert "DROPPED" in caplog.text


def test_sub_one_contract_report_is_latched_per_distinct_value(caplog):
    """One warning per distinct raw count — a 347-market cycle must not spam."""
    import logging
    N._seen_shapes.clear()
    trades = [
        {"trade_id": f"t{i}", "taker_side": "yes", "yes_price_dollars": 0.43, "count_fp": 0.0}
        for i in range(50)
    ]
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        N.normalize_trades("KXTEST", trades, RECEIPT)
    assert caplog.text.count("trade-size") == 1


# -- the venue's REAL payload shape (D-051; captured live 2026-08-04) ---------
#
# The D-049 diagnostic logged Kalshi's actual trade keys:
#   count_fp, created_time, is_block_trade, no_price_dollars, taker_book_side,
#   taker_outcome_side, taker_side, ticker, trade_id, yes_price_dollars
# i.e. prices in DOLLARS and a float count. These tests pin that shape so a
# future refactor cannot quietly break D3 recording again.

LIVE_TRADE = {
    "trade_id": "6f1c0b3a-1111-2222-3333-444455556666",
    "ticker": "KXCPIYOY-26AUG-T2.5",
    "created_time": "2026-08-04T18:15:00Z",
    "taker_side": "yes",
    "taker_outcome_side": "yes",
    "taker_book_side": "no",
    "yes_price_dollars": 0.43,
    "no_price_dollars": 0.57,
    "count_fp": 7.0,
    "is_block_trade": False,
}


def test_live_payload_shape_parses_to_canonical_cents():
    rows = N.normalize_trades("KXCPIYOY-26AUG-T2.5", [LIVE_TRADE], RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_TRADES, pd.DataFrame(rows))
    assert len(df) == 1
    assert df[S.PRICE].iloc[0] == 43, "yes_price_dollars 0.43 -> 43 cents"
    assert df[S.SIZE].iloc[0] == 7, "count_fp 7.0 -> 7 contracts"
    assert df[S.SIDE].iloc[0] == "yes"
    assert not df[S.EVENT_TS_IMPUTED].any(), "created_time is a real venue timestamp"


def test_live_payload_without_yes_price_falls_back_to_no_price_dollars():
    trade = {k: v for k, v in LIVE_TRADE.items() if k != "yes_price_dollars"}
    rows = N.normalize_trades("T", [trade], RECEIPT)
    assert rows[0][S.PRICE] == 43, "100c - 57c = 43c"


def test_string_prices_and_counts_are_accepted():
    trade = dict(LIVE_TRADE, yes_price_dollars="0.43", count_fp="7")
    rows = N.normalize_trades("T", [trade], RECEIPT)
    assert rows[0][S.PRICE] == 43 and rows[0][S.SIZE] == 7


def test_book_levels_parse_in_either_denomination():
    cents = N.normalize_book("T", {"yes": [[43, 120]]}, RECEIPT)
    dollars = N.normalize_book("T", {"yes": [[0.43, 120.0]]}, RECEIPT)
    assert cents[0][S.PRICE] == dollars[0][S.PRICE] == 43
    assert cents[0][S.SIZE] == dollars[0][S.SIZE] == 120
    S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(cents + dollars))


def test_subcent_price_is_rounded_and_announced(caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        N._logged_subcent = False  # the warn-once latch, reset for this test
        rows = N.normalize_trades("T", [dict(LIVE_TRADE, yes_price_dollars=0.435)], RECEIPT)
    assert rows[0][S.PRICE] == 44, "rounded to the nearest storable cent"
    assert "sub-cent" in caplog.text, "fidelity loss must be announced, not absorbed"


# -- book container diagnostics (D-052; live book_rows=0 across 347 markets) --
#
# The post-D-051 run parsed 34,809 trades but produced ZERO book rows, and the
# diagnostic stayed silent because trades and books shared one warn-once latch.
# Latches are now per-kind and report every distinct shape, and levels parse in
# object form as well as pair form.

def test_object_form_levels_parse():
    book = {"yes": [{"price_dollars": 0.43, "count_fp": 120.0}]}
    rows = N.normalize_book("T", book, RECEIPT)
    S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    assert rows[0][S.PRICE] == 43 and rows[0][S.SIZE] == 120


def test_renamed_side_arrays_are_found():
    rows = N.normalize_book("T", {"yes_levels": [[43, 10]], "no_levels": [[56, 5]]}, RECEIPT)
    assert len(rows) == 2


def test_unknown_container_shape_is_reported_with_its_keys(caplog):
    import logging
    N._seen_shapes.clear()
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        rows = N.normalize_book("T", {"levels": {"yes": [[43, 10]]}}, RECEIPT)
    assert rows == []
    assert "observed keys=['levels']" in caplog.text, "the venue's real keys must reach the operator"


def test_book_and_trade_diagnostics_do_not_silence_each_other(caplog):
    """The exact instrumentation bug that hid book_rows=0 behind a trade warning."""
    import logging
    N._seen_shapes.clear()
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        N.normalize_trades("T", [{"trade_id": "t1", "taker_side": "yes"}], RECEIPT)
        N.normalize_book("T", {"mystery": []}, RECEIPT)
    assert "trade payload" in caplog.text
    assert "orderbook payload" in caplog.text


def test_distinct_shapes_each_reported_up_to_the_cap(caplog):
    import logging
    N._seen_shapes.clear()
    with caplog.at_level(logging.WARNING, logger="kalshi.normalize"):
        for i in range(6):
            N.normalize_trades("T", [{"trade_id": f"t{i}", f"weird_{i}": 1}], RECEIPT)
    assert caplog.text.count("trade payload") == N._MAX_SHAPES_PER_KIND


# -- orderbook envelope diagnostics (D-058; book_rows=0 with NO warning) ------
#
# The 2026-08-05 run: 347 markets, 35,806 trades, book_rows=0, and not one
# diagnostic line. Cause: KalshiClient.orderbook did `.get("orderbook") or {}`,
# collapsing an unrecognised envelope to {} before the normalizer could see it
# — and normalize_book only warns on a NON-empty dict, so an empty one was
# silence. The client now reports the envelope and tries the payload itself.

def _client_with(payload):
    from cornucopia.kalshi.client import KalshiClient
    return KalshiClient("https://x/trade-api/v2", 5.0, fetch=lambda url, timeout: payload)


def test_missing_orderbook_key_is_reported_with_real_keys(caplog):
    import logging
    from cornucopia.kalshi import client as C
    C._seen_envelopes.clear()
    with caplog.at_level(logging.WARNING, logger="kalshi.client"):
        book = _client_with({"market_orderbook": {"yes": [[43, 10]]}}).orderbook("T")
    assert book == {}
    assert "observed keys=['market_orderbook']" in caplog.text


def test_envelope_rename_falls_back_to_the_payload_itself():
    from cornucopia.kalshi import client as C
    C._seen_envelopes.clear()
    book = _client_with({"yes": [[43, 10]], "no": [[56, 5]]}).orderbook("T")
    assert N.normalize_book("T", book, RECEIPT), "a renamed envelope must still yield rows"


def test_envelope_warning_fires_once_per_shape(caplog):
    import logging
    from cornucopia.kalshi import client as C
    C._seen_envelopes.clear()
    cl = _client_with({"unknown": 1})
    with caplog.at_level(logging.WARNING, logger="kalshi.client"):
        for _ in range(5):
            cl.orderbook("T")
    assert caplog.text.count("no usable") == 1, "347 markets must not log 347 times"


# -- the venue's REAL orderbook shape (D-059; captured live 2026-08-05) -------
#
# The D-058 envelope diagnostic returned it in full:
#   observed keys=['orderbook_fp']
#   sample={'orderbook_fp': {'no_dollars': [],
#                            'yes_dollars': [['0.0100','50.00'], ...]}}
# Three renames at once — envelope orderbook->orderbook_fp, sides yes->
# yes_dollars, and levels as DOLLAR STRING pairs with float counts.

LIVE_ORDERBOOK = {
    "orderbook_fp": {
        "no_dollars": [],
        "yes_dollars": [
            ["0.0100", "50.00"], ["0.0200", "51.00"],
            ["0.7900", "17.00"], ["0.8800", "16.00"],
        ],
    }
}


def test_live_orderbook_envelope_and_sides_parse_to_cents():
    from cornucopia.kalshi.client import KalshiClient
    book = KalshiClient("https://x/trade-api/v2", 5.0,
                        fetch=lambda u, t: LIVE_ORDERBOOK).orderbook("KXCPIYOY-26AUG-T2.5")
    rows = N.normalize_book("KXCPIYOY-26AUG-T2.5", book, RECEIPT)
    df = S.validate(S.CHANNEL_KALSHI_BOOK, pd.DataFrame(rows))
    assert list(df[S.PRICE]) == [1, 2, 79, 88], "dollar strings -> integer cents"
    assert list(df[S.SIZE]) == [50, 51, 17, 16], "float-string counts -> ints"
    assert (df[S.SIDE] == "yes").all(), "an empty no_dollars side contributes no rows"
    assert df[S.EVENT_TS_IMPUTED].all(), "poll snapshots impute event_ts"


def test_live_orderbook_produces_no_diagnostic():
    """The whole point: the shape is understood now, so nothing should warn."""
    import logging
    from cornucopia.kalshi import client as C
    C._seen_envelopes.clear()
    N._seen_shapes.clear()
    import pytest as _pytest
    from _pytest.logging import caplog as _  # noqa: F401 - marker for intent
    from cornucopia.kalshi.client import KalshiClient
    book = KalshiClient("https://x/trade-api/v2", 5.0,
                        fetch=lambda u, t: LIVE_ORDERBOOK).orderbook("T")
    assert not C._seen_envelopes, "a recognised envelope must not be reported"
    N.normalize_book("T", book, RECEIPT)
    assert not N._seen_shapes, "a recognised level shape must not be reported"


# -- resolutions (D-151) ------------------------------------------------------


def test_a_resolution_is_recorded_once_per_ticker(tmp_path):
    """A settled market keeps answering the same way; a second row would
    double-count a single outcome."""
    poller = make_poller(tmp_path, ["GOODSERIES"])
    first = poller.run_cycle()
    second = poller.run_cycle()
    assert first.resolution_rows == 1
    assert second.resolution_rows == 0
    rows = [df for channel, df in poller.writer.batches if channel == S.CHANNEL_KALSHI_RESOLUTIONS]
    assert len(rows) == 1
    row = rows[0].iloc[0]
    assert row[S.SYMBOL] == "GOOD-M0"
    assert row[S.RESULT] == "yes"
    assert row[S.SETTLEMENT_PRICE] == 100, "a YES resolution pays the YES contract 100c"
    assert row[S.KNOWN_TS] >= row[S.EVENT_TS], "the outcome is known no earlier than we polled"


def test_a_resolution_failure_does_not_cost_the_books(tmp_path):
    """The settled-markets call is made after the open-market loop and is
    isolated: an outcome failure must not discard good book snapshots."""
    poller = make_poller(tmp_path, ["GOODSERIES"])

    def blow_up(series, min_close_ts=None):
        raise RuntimeError("HTTP 500")

    poller.client.settled_markets = blow_up
    stats = poller.run_cycle()
    assert stats.book_rows == 2 and stats.trade_rows == 2
    assert stats.resolution_rows == 0
    assert [name for name, _ in stats.failures] == ["GOODSERIES:resolutions"]
    assert not stats.ok, "a missed outcome is a failed cycle, not a quiet one"


def test_an_unreadable_resolution_is_retried_not_retired(tmp_path):
    """Only tickers actually recorded are marked seen — a payload the
    normalizer could not read must be tried again, not silently dropped."""
    poller = make_poller(tmp_path, ["GOODSERIES"])
    unreadable = [{"ticker": "GOOD-M9", "result": "perhaps"}]
    poller.client.settled_markets = lambda series, min_close_ts=None: unreadable
    assert poller.run_cycle().resolution_rows == 0
    assert "GOOD-M9" not in poller._seen_resolutions
    poller.client.settled_markets = lambda series, min_close_ts=None: [
        {"ticker": "GOOD-M9", "result": "no", "close_time": "2026-08-02T12:00:00Z"}
    ]
    assert poller.run_cycle().resolution_rows == 1


def test_the_first_cycle_looks_back_further_than_later_ones(tmp_path):
    """A poller that was stopped for weeks must still catch what settled while
    it was down; a running one only asks for what closed since last cycle."""
    poller = make_poller(tmp_path, ["GOODSERIES"])
    asked = []
    poller.client.settled_markets = lambda series, min_close_ts=None: asked.append(min_close_ts) or []
    poller.run_cycle()
    poller.run_cycle()
    assert len(asked) == 2
    lookback = poller.config.resolution_lookback_seconds
    assert asked[0] < asked[1], "the first cycle reaches back, the second does not"
    assert asked[1] - asked[0] > lookback / 2


def test_a_settlement_stamped_after_our_poll_is_clamped_not_stored_as_a_leak():
    """known_ts < event_ts is what the lookahead audit refuses; a venue clock
    ahead of ours must not write a row the loader would reject."""
    rows = N.normalize_resolutions(
        [{"ticker": "T", "result": "yes", "settlement_timestamp": RECEIPT + 3600}], RECEIPT
    )
    assert len(rows) == 1
    assert rows[0][S.EVENT_TS] == rows[0][S.KNOWN_TS]
    assert rows[0][S.EVENT_TS_IMPUTED] is True


def test_a_void_market_carries_no_settlement_price():
    """A refund is not a loss: 0 would make a voided market read as a NO."""
    rows = N.normalize_resolutions([{"ticker": "T", "result": "", "close_time": "2026-08-02T12:00:00Z"}], RECEIPT)
    assert rows[0][S.RESULT] == "void"
    assert rows[0][S.SETTLEMENT_PRICE] is None


def test_a_batch_with_a_void_market_survives_the_schema_and_the_store():
    """The void row above only checked the normalizer's dict. Downstream, the
    schema declared settlement_price as `int` with coerce=True, and pandera
    cannot coerce a null into int64 — so the whole batch failed validation
    and the poller's per-series isolation dropped every resolution in it,
    settled markets included. Because `_seen_resolutions` is updated after
    the write, nothing was marked seen; on a running poller the window slides
    forward and the dropped settled markets age out with the void and are
    never written. This pins the fix (a nullable float column the store can actually hold) end to end."""
    import pandas as pd
    from cornucopia.loaders.store import MemoryStore

    rows = N.normalize_resolutions(
        [
            {"ticker": "KXBTC15M-VOID", "result": "", "close_time": "2026-08-02T12:00:00Z"},
            {"ticker": "KXBTC15M-YES", "result": "yes", "close_time": "2026-08-02T12:00:00Z"},
            {"ticker": "KXBTC15M-NO", "result": "no", "close_time": "2026-08-02T12:00:00Z"},
        ],
        RECEIPT,
    )
    assert [r[S.RESULT] for r in rows] == ["void", "yes", "no"]
    df = S.validate(S.CHANNEL_KALSHI_RESOLUTIONS, pd.DataFrame(rows))
    # float64, not a pandas extension dtype: ArcticDB stores numpy dtypes only
    # (D-181 — the nullable Int64 of D-165 could be validated but never written).
    assert str(df[S.SETTLEMENT_PRICE].dtype) == "float64"
    assert df[S.SETTLEMENT_PRICE].isna().tolist() == [True, False, False]
    assert df[S.SETTLEMENT_PRICE].dropna().tolist() == [100, 0]

    store = MemoryStore()
    assert store.ingest(S.CHANNEL_KALSHI_RESOLUTIONS, pd.DataFrame(rows)) == 3
    assert sorted(s for _, s in store.list_feeds(S.CHANNEL_KALSHI_RESOLUTIONS)) == [
        "KXBTC15M-NO", "KXBTC15M-VOID", "KXBTC15M-YES",
    ]


# ---------------------------------------------------------------------------
# D-167: one invalid status must not discard another status's results
# ---------------------------------------------------------------------------


def _status_client(responses, statuses=None):
    """A KalshiClient whose fetch answers from `responses`, raising otherwise."""
    from cornucopia.kalshi.client import KalshiClient

    def fetch(url, timeout):
        path = url.split("/trade-api/v2", 1)[1].replace("&cursor=", "")
        if path not in responses:
            raise RuntimeError(f"HTTP Error 400: Bad Request ({path})")
        return responses[path]

    client = KalshiClient("https://api.elections.kalshi.com/trade-api/v2", 5.0, fetch=fetch)
    if statuses is not None:
        client.SETTLED_STATUSES = statuses
    return client


def test_finalized_is_not_a_status_this_client_asks_for():
    """The live API answers status=finalized with HTTP 400. D-151 assumed it
    was a synonym for settled and the fixture mocked it as valid, so every
    resolution poll in production failed while CI stayed green."""
    from cornucopia.kalshi.client import KalshiClient

    assert "finalized" not in KalshiClient.SETTLED_STATUSES


def test_a_failing_status_does_not_discard_the_results_already_collected():
    """The actual defect: `settled` succeeded, the next status raised, and the
    markets already merged were thrown away with it — resolutions=0 forever."""
    client = _status_client(
        {"/markets?series_ticker=S&status=settled": {
            "markets": [{"ticker": "M0", "result": "yes"}], "cursor": None}},
        statuses=("settled", "bogus"),
    )
    out = client.settled_markets("S")
    assert [m["ticker"] for m in out] == ["M0"], "the good status's markets must survive"


def test_all_statuses_failing_raises_rather_than_reporting_nothing_settled():
    """An empty list would claim the series settled nothing. Absence of data
    and inability to read it are never the same answer."""
    client = _status_client({}, statuses=("settled", "closed"))
    with pytest.raises(RuntimeError, match="400"):
        client.settled_markets("S")


def test_results_from_several_statuses_merge_by_ticker_without_duplicating():
    client = _status_client(
        {
            "/markets?series_ticker=S&status=settled": {
                "markets": [{"ticker": "M0", "result": "yes"}], "cursor": None},
            "/markets?series_ticker=S&status=closed": {
                "markets": [{"ticker": "M0", "result": "yes"},
                            {"ticker": "M1", "result": "no"}], "cursor": None},
        },
        statuses=("settled", "closed"),
    )
    out = client.settled_markets("S")
    assert sorted(m["ticker"] for m in out) == ["M0", "M1"]


def test_closed_is_not_asked_for_because_an_unsettled_result_reads_as_void():
    """A closed market has stopped trading but may not have paid out, so its
    `result` is empty — and normalize_resolutions reads an empty result as
    `void`. Asking for `closed` would file every market that merely stopped
    trading as refunded, in the one channel a D3 tribute is judged on."""
    from cornucopia.kalshi.client import KalshiClient

    assert KalshiClient.SETTLED_STATUSES == ("settled",)
    rows = N.normalize_resolutions(
        [{"ticker": "STILL-OPEN", "result": "", "close_time": "2026-08-02T12:00:00Z"}], RECEIPT
    )
    assert rows[0][S.RESULT] == "void", "this is why `closed` must not be polled"


# ---------------------------------------------------------------------------
# D-168: pacing and 429 backoff
# ---------------------------------------------------------------------------


def _paced_client(responses, **kw):
    """A client over a fake clock, so pacing is asserted without spending time."""
    from cornucopia.kalshi.client import KalshiClient

    now = {"t": 0.0}
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        now["t"] += seconds

    def fetch(url, timeout):
        now["t"] += 0.001  # every request costs a little wall clock
        path = url.split("/trade-api/v2", 1)[1].replace("&cursor=", "")
        value = responses.get(path)
        if value is None:
            raise RuntimeError(f"HTTP Error 400: Bad Request ({path})")
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value()
        return value

    client = KalshiClient(
        "https://api.elections.kalshi.com/trade-api/v2", 5.0, fetch=fetch,
        sleep=sleep, monotonic=lambda: now["t"], **kw
    )
    return client, slept


def test_requests_are_paced_so_a_big_cycle_does_not_burst():
    """249 markets is ~500 requests. Released back-to-back they drew a 429."""
    page = {"markets": [], "cursor": None}
    client, slept = _paced_client(
        {"/markets?series_ticker=S&status=open": page}, min_request_interval=0.05
    )
    for _ in range(4):
        client.open_markets("S")
    # First request is free; each subsequent one waits out the floor.
    assert len(slept) == 3
    assert all(abs(s - 0.049) < 0.002 for s in slept), slept


def test_no_pacing_when_the_interval_is_zero():
    client, slept = _paced_client(
        {"/markets?series_ticker=S&status=open": {"markets": [], "cursor": None}},
        min_request_interval=0.0,
    )
    for _ in range(3):
        client.open_markets("S")
    assert slept == []


def test_a_429_is_retried_with_exponential_backoff_then_succeeds():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] <= 2:
            raise RuntimeError("HTTP Error 429: Too Many Requests")
        return {"markets": [{"ticker": "M0"}], "cursor": None}

    client, slept = _paced_client(
        {"/markets?series_ticker=S&status=open": flaky},
        max_retries=3, retry_backoff_seconds=1.0,
    )
    assert [m["ticker"] for m in client.open_markets("S")] == ["M0"]
    assert slept == [1.0, 2.0], "exponential, not flat"


def test_a_429_that_outlasts_the_retries_still_raises():
    """A rate-limited poll must never be indistinguishable from one that
    found nothing — the failure has to reach the per-series handler."""
    client, _ = _paced_client(
        {"/markets?series_ticker=S&status=open": RuntimeError("HTTP Error 429: Too Many Requests")},
        max_retries=2, retry_backoff_seconds=0.5,
    )
    with pytest.raises(RuntimeError, match="429"):
        client.open_markets("S")


def test_a_400_is_not_retried_because_backing_off_will_not_fix_it():
    attempts = {"n": 0}

    def counted():
        attempts["n"] += 1
        raise RuntimeError("HTTP Error 400: Bad Request")

    client, slept = _paced_client(
        {"/markets?series_ticker=S&status=open": counted}, max_retries=3
    )
    with pytest.raises(RuntimeError, match="400"):
        client.open_markets("S")
    assert attempts["n"] == 1 and slept == []
