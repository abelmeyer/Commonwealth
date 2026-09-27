"""D-187: the 15-minute series' books are recorded only at T minus the entry lead.

Known-answer cases on a real ticker: ``KXBTC15M-26SEP151530-30`` closes at
15:30 US Eastern on 2026-09-15 = 19:30:00Z, so with T-0008's 8-minute lead the
decision time is D = 19:22:00Z and, at the default 120 s cadence + 30 s slack,
the recording window is (19:19:30Z, 19:22:00Z].
"""
from __future__ import annotations

import logging

import pandas as pd
import pytest
import yaml

from cornucopia.kalshi import lead_book as L
from cornucopia.kalshi.config import DEFAULT_UNIVERSE_PATH, KalshiPollerConfig
from cornucopia.kalshi.poller import KalshiPoller
from cornucopia.recorder import schemas as S

TICKER = "KXBTC15M-26SEP151530-30"
CLOSE = pd.Timestamp("2026-09-15T19:30:00Z")
D = CLOSE.timestamp() - 480.0
WINDOW = 150.0


def ts(s: str) -> float:
    return pd.Timestamp(s).timestamp()


# -- the close instant ----------------------------------------------------------

def test_close_from_real_ticker_is_eastern_converted_to_utc():
    assert L.close_from_ticker(TICKER) == CLOSE
    assert L.close_from_ticker("KXETH15M-26DEC011200-00") == pd.Timestamp("2026-12-01T17:00:00Z")  # EST
    assert L.close_from_ticker("KXBTC15M-26SEP15-1200") is None       # the old fixture form
    assert L.close_from_ticker("KXBTC15M-26SEP151530-45") is None     # inconsistent minute
    assert L.close_from_ticker("KXCPIYOY-26AUG-T3.0") is None


def test_recorder_and_strategy_agree_on_T():
    """The snapshot and T-0008's strategy must mean the same instant by "T"."""
    from tributes.calibration import kalshi_15m_favourite as K

    assert L.KALSHI_CLOCK == K.KALSHI_CLOCK
    for t in (TICKER, "KXETH15M-26DEC011200-00", "KXSOL15M-27MAR141745-45", "KXBTC15M-26SEP15-1200", "junk"):
        assert L.close_from_ticker(t) == K.parse_settlement_time(t)


def test_payload_close_time_is_the_fallback_only():
    assert L.close_instant({"ticker": "WEIRD", "close_time": "2026-09-15T19:30:00Z"}) == CLOSE
    # ticker wins when both are present
    assert L.close_instant({"ticker": TICKER, "close_time": "2030-01-01T00:00:00Z"}) == CLOSE
    assert L.close_instant({"ticker": "WEIRD"}) is None
    assert L.close_instant({"ticker": "WEIRD", "close_time": "not a time"}) is None


def test_versioned_config_matches_t0008_registration():
    from tributes.calibration.kalshi_15m_favourite import DEFAULT_LEAD_MINUTES

    data = yaml.safe_load(DEFAULT_UNIVERSE_PATH.read_text())
    lead = data["book_at_lead"]
    assert lead["lead_minutes"] == DEFAULT_LEAD_MINUTES == 8
    assert sorted(lead["series"]) == ["KXBTC15M", "KXETH15M", "KXSOL15M"]
    KalshiPollerConfig().load_universe()  # validates


def test_config_refuses_a_lead_series_it_does_not_track(tmp_path):
    bad = tmp_path / "u.yaml"
    bad.write_text("series: [A]\nbook_at_lead:\n  lead_minutes: 8\n  series: [B]\n")
    with pytest.raises(ValueError, match="not tracked"):
        KalshiPollerConfig(universe_path=bad).load_universe()


# -- the window, known answers --------------------------------------------------

@pytest.mark.parametrize("when, expected", [
    ("2026-09-15T19:15:00Z", L.EARLY),
    ("2026-09-15T19:19:30Z", L.EARLY),         # D - window: excluded
    ("2026-09-15T19:19:30.001Z", L.RECORD),
    ("2026-09-15T19:21:59Z", L.RECORD),
    ("2026-09-15T19:22:00Z", L.RECORD),        # exactly D: "at or before"
    ("2026-09-15T19:22:00.001Z", L.LATE),      # never after the decision time
    ("2026-09-15T19:29:00Z", L.LATE),
])
def test_classify_known_answers(when, expected):
    assert L.classify(ts(when), CLOSE, 480.0, WINDOW) == expected


# -- the poller, end to end over a fake venue ------------------------------------

class SetClock:
    def __init__(self, now: float):
        self.now = now
        self.fetch_latency = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeClient:
    """Two series: one 15-minute market and one economic market, both always open."""

    def __init__(self, clock: SetClock, ticker: str = TICKER, close_time=None):
        self.clock = clock
        self.ticker = ticker
        self.close_time = close_time
        self.book_calls: "list[str]" = []

    def open_markets(self, series):
        if series == "KXBTC15M":
            m = {"ticker": self.ticker}
            if self.close_time:
                m["close_time"] = self.close_time
            return [m]
        return [{"ticker": "KXCPIYOY-26AUG-T3.0"}]

    def orderbook(self, ticker):
        self.book_calls.append(ticker)
        if ticker == self.ticker:
            self.clock.now += self.clock.fetch_latency
        return {"yes": [[88, 10], [87, 5]], "no": [[11, 7]]}

    def trades(self, ticker, min_ts=None):
        return []

    def settled_markets(self, series, min_close_ts=None):
        return []


class FakeWriter:
    def __init__(self):
        self.batches = []

    def write(self, channel, df):
        S.validate(channel, df)
        self.batches.append((channel, df))

    def books(self, symbol):
        out = [df for c, df in self.batches if c == S.CHANNEL_KALSHI_BOOK]
        if not out:
            return pd.DataFrame()
        df = pd.concat(out)
        return df[df[S.SYMBOL] == symbol]


def make(tmp_path, start: float, **client_kw):
    universe = tmp_path / "d3.yaml"
    universe.write_text(
        "series: [KXCPIYOY, KXBTC15M]\n"
        "book_at_lead:\n  lead_minutes: 8\n  series: [KXBTC15M]\n"
    )
    clock = SetClock(start)
    client = FakeClient(clock, **client_kw)
    poller = KalshiPoller(KalshiPollerConfig(universe_path=universe), client=client,
                          writer=FakeWriter(), clock=clock)
    return poller, clock, client


def symbol_of(ticker: str) -> str:
    from cornucopia.kalshi.normalize import normalize_book

    return normalize_book(ticker, {"yes": [[1, 1]]}, 0.0)[0][S.SYMBOL]


def run_at(poller, clock, instants):
    stats = []
    for t in instants:
        clock.now = t
        stats.append(poller.run_cycle())
    return stats


def test_exact_cadence_records_exactly_one_snapshot_the_last_at_or_before_D(tmp_path):
    # Market opens 19:15Z; polls every 120 s from 19:15:10Z through close.
    start = ts("2026-09-15T19:15:10Z")
    instants = [start + 120.0 * k for k in range(8)]  # 19:15:10 … 19:29:10
    poller, clock, client = make(tmp_path, start)
    stats = run_at(poller, clock, instants)

    books = poller.writer.books(symbol_of(TICKER))
    stamps = sorted(set(books[S.KNOWN_TS]))
    assert stamps == [pd.Timestamp("2026-09-15T19:21:10Z")], stamps
    assert stamps[0].timestamp() <= D
    # the full-cadence tape's "last at or before D" is the same instant
    assert max(t for t in instants if t <= D) == stamps[0].timestamp()
    # the orderbook was only requested for the 15-minute market in its window
    assert client.book_calls.count(TICKER) == 1
    # every other series keeps its full cadence; every cycle still polls all markets
    assert client.book_calls.count("KXCPIYOY-26AUG-T3.0") == len(instants)
    assert all(s.markets_polled == 2 for s in stats)
    assert sum(s.lead_books for s in stats) == 1
    assert sum(s.lead_books_missed for s in stats) == 0


def test_jitter_puts_two_polls_in_the_window_both_at_or_before_D(tmp_path):
    instants = [D - 400, D - 130, D - 10, D + 110]
    poller, clock, _ = make(tmp_path, instants[0])
    run_at(poller, clock, instants)
    stamps = sorted(set(poller.writer.books(symbol_of(TICKER))[S.KNOWN_TS]))
    assert [s.timestamp() for s in stamps] == [D - 130, D - 10]
    # T-0008's rule (last at or before D) reads D-10 — what the full tape would give
    assert max(s.timestamp() for s in stamps if s.timestamp() <= D) == D - 10


def test_never_more_than_two_snapshots(tmp_path):
    instants = [D - 140, D - 100, D - 60, D - 20, D]
    poller, clock, _ = make(tmp_path, instants[0] - 500)
    run_at(poller, clock, [instants[0] - 500] + instants)
    stamps = sorted(set(poller.writer.books(symbol_of(TICKER))[S.KNOWN_TS]))
    assert len(stamps) == L.MAX_SNAPSHOTS_PER_MARKET


def test_a_book_that_returns_after_D_is_discarded_and_counted(tmp_path, caplog):
    instants = [D - 300, D - 0.5]
    poller, clock, _ = make(tmp_path, instants[0])
    clock.fetch_latency = 1.0  # sent at D-0.5, received at D+0.5
    with caplog.at_level(logging.WARNING, logger="kalshi.poller"):
        stats = run_at(poller, clock, instants)
    assert poller.writer.books(symbol_of(TICKER)).empty
    assert stats[1].lead_books_late == 1 and stats[1].lead_books_missed == 1
    assert "D-187" in caplog.text


def test_a_window_skipped_by_a_long_gap_is_missed_once_not_silently(tmp_path):
    instants = [D - 200, D + 50, D + 170]  # 250 s gap straddles the 150 s window
    poller, clock, _ = make(tmp_path, instants[0])
    stats = run_at(poller, clock, instants)
    assert poller.writer.books(symbol_of(TICKER)).empty
    assert [s.lead_books_missed for s in stats] == [0, 1, 0]


def test_a_market_first_seen_after_D_is_not_called_missed(tmp_path):
    # a poller (re)started mid-window had no chance at it
    poller, clock, _ = make(tmp_path, D + 30)
    stats = run_at(poller, clock, [D + 30])
    assert stats[0].lead_books_missed == 0


def test_unreadable_close_records_no_book_and_counts_it(tmp_path):
    poller, clock, client = make(tmp_path, D - 60, ticker="KXBTC15M-GARBLED")
    stats = run_at(poller, clock, [D - 60])
    assert TICKER not in client.book_calls and "KXBTC15M-GARBLED" not in client.book_calls
    assert stats[0].lead_books_no_close == 1
    assert stats[0].markets_polled == 2  # its trades are still polled


def test_payload_close_time_drives_the_rule_when_the_ticker_cannot(tmp_path):
    poller, clock, client = make(tmp_path, D - 60, ticker="KXBTC15M-NEWFORMAT",
                                 close_time="2026-09-15T19:30:00Z")
    stats = run_at(poller, clock, [D - 60])
    assert client.book_calls.count("KXBTC15M-NEWFORMAT") == 1 and stats[0].lead_books == 1


def test_without_book_at_lead_every_book_is_recorded_as_before(tmp_path):
    universe = tmp_path / "d3.yaml"
    universe.write_text("series: [KXBTC15M]\n")
    clock = SetClock(D - 400)
    client = FakeClient(clock)
    poller = KalshiPoller(KalshiPollerConfig(universe_path=universe), client=client,
                          writer=FakeWriter(), clock=clock)
    run_at(poller, clock, [D - 400, D - 280, D + 200])
    assert client.book_calls.count(TICKER) == 3


def test_slack_must_stay_below_the_cadence(tmp_path):
    universe = tmp_path / "d3.yaml"
    universe.write_text("series: [KXBTC15M]\nbook_at_lead:\n  lead_minutes: 8\n  series: [KXBTC15M]\n")
    cfg = KalshiPollerConfig(universe_path=universe, poll_seconds=60, lead_book_slack_seconds=60)
    with pytest.raises(ValueError, match="slack"):
        KalshiPoller(cfg, client=FakeClient(SetClock(0.0)), writer=FakeWriter(), clock=SetClock(0.0))
