"""Venue-setup isolation: one unreachable venue must not kill the recorder.

Regression coverage for the failure seen on 2026-08-02 (D-032): Binance answered
HTTP 451 to a US-resident IP, the exception propagated out of the venue loop, and
the whole process died — including the Bybit feed that had nothing wrong with it.
The 72h zero-gap acceptance is per venue, so a reachable venue must keep
recording when a sibling is unavailable.

These tests use fake exchange classes: no cryptofeed, no network.
"""
from __future__ import annotations

import pytest

from cornucopia.recorder.config import RecorderConfig
from cornucopia.recorder.feed import RecorderEngine, venue_failure_hint

DEFINE_BY_KEY = {"l2_book": "L2", "trades": "TRADES", "funding": "FUNDING", "open_interest": "OI"}


class FakeExchange:
    """Stands in for a cryptofeed exchange class that constructs successfully."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs


class BlockedExchange:
    """Stands in for a venue that geo-blocks us, exactly as cryptofeed surfaces it."""

    def __init__(self, **kwargs):
        raise RuntimeError("451 Client Error:  for url: https://fapi.example.com/v1/exchangeInfo")


@pytest.fixture()
def engine(tmp_path):
    universe = tmp_path / "universe.yaml"
    universe.write_text(
        "venues:\n"
        "  binance_futures:\n"
        "    channels: [l2_book, trades]\n"
        "    symbols: [BTC-USDT-PERP]\n"
        "  bybit:\n"
        "    channels: [l2_book, trades]\n"
        "    symbols: [BTC-USDT-PERP, ETH-USDT-PERP]\n"
    )
    return RecorderEngine(RecorderConfig(universe_path=universe, arctic_uri="lmdb:///tmp/unused"))


def test_blocked_venue_does_not_prevent_the_other_from_recording(engine):
    feeds, failures = engine.build_feeds(
        {"binance_futures": BlockedExchange, "bybit": FakeExchange}, DEFINE_BY_KEY
    )

    assert [name for name, _ in feeds] == ["bybit"]
    assert [name for name, _ in failures] == ["binance_futures"]


def test_all_venues_reachable_yields_no_failures(engine):
    feeds, failures = engine.build_feeds(
        {"binance_futures": FakeExchange, "bybit": FakeExchange}, DEFINE_BY_KEY
    )

    assert [name for name, _ in feeds] == ["binance_futures", "bybit"]
    assert failures == []


def test_every_venue_blocked_reports_all_failures_and_no_feeds(engine):
    feeds, failures = engine.build_feeds(
        {"binance_futures": BlockedExchange, "bybit": BlockedExchange}, DEFINE_BY_KEY
    )

    assert feeds == []
    assert [name for name, _ in failures] == ["binance_futures", "bybit"]


def test_unsupported_venue_name_is_a_hard_error_not_a_skip(engine):
    """A typo in the universe file is a config bug — surface it, don't degrade past it."""
    with pytest.raises(ValueError, match="unsupported venue"):
        engine.build_feeds({"bybit": FakeExchange}, DEFINE_BY_KEY)


def test_book_depth_cap_is_passed_through_when_set(tmp_path):
    universe = tmp_path / "universe.yaml"
    universe.write_text(
        "venues:\n  bybit:\n    channels: [l2_book]\n    symbols: [BTC-USDT-PERP]\n"
    )
    engine = RecorderEngine(
        RecorderConfig(universe_path=universe, arctic_uri="lmdb:///tmp/unused", book_max_depth=10)
    )

    feeds, _ = engine.build_feeds({"bybit": FakeExchange}, DEFINE_BY_KEY)

    assert feeds[0][1].kwargs["max_depth"] == 10


def test_full_depth_is_the_default_and_passes_no_cap(engine):
    """Absent an explicit cap we record every level the venue publishes."""
    feeds, _ = engine.build_feeds(
        {"binance_futures": FakeExchange, "bybit": FakeExchange}, DEFINE_BY_KEY
    )

    assert "max_depth" not in feeds[0][1].kwargs


def test_geo_block_hint_names_the_cause_rather_than_echoing_the_traceback():
    hint = venue_failure_hint(RuntimeError("451 Client Error:  for url: https://fapi.example.com"))

    assert "geo-blocks" in hint
    assert "VPS" in hint


def test_unrecognised_failure_still_produces_a_hint():
    assert venue_failure_hint(RuntimeError("something odd")) != ""


class UnsupportedChannelExchange:
    """Stands in for a spot venue asked for a perp-only channel (funding / OI)."""

    def __init__(self, **kwargs):
        raise RuntimeError("funding is not supported by KRAKEN")


def test_spot_venue_asked_for_a_perp_channel_gets_an_actionable_hint():
    """Kraken spot has no funding/OI. That misconfiguration must read as a config
    mistake, not as a recorder bug — D-034 makes a spot venue a live option, so
    this is now a reachable path rather than a hypothetical one."""
    hint = venue_failure_hint(RuntimeError("funding is not supported by KRAKEN"))
    assert "funding or open_interest" in hint
    assert "d1_universe.yaml" in hint


def test_unsupported_channel_is_isolated_like_any_other_venue_failure(tmp_path):
    """A spot venue misconfigured for funding must not take down a healthy venue."""
    universe = tmp_path / "universe.yaml"
    universe.write_text(
        "venues:\n"
        "  kraken:\n"
        "    channels: [l2_book, funding]\n"
        "    symbols: [BTC-USD]\n"
        "  bybit:\n"
        "    channels: [l2_book, trades]\n"
        "    symbols: [BTC-USDT-PERP]\n"
    )
    engine = RecorderEngine(RecorderConfig(universe_path=universe, arctic_uri="lmdb:///tmp/unused"))
    feeds, failures = engine.build_feeds(
        {"kraken": UnsupportedChannelExchange, "bybit": FakeExchange}, DEFINE_BY_KEY
    )
    assert [name for name, _ in feeds] == ["bybit"]
    assert [name for name, _ in failures] == ["kraken"]


def test_ensure_event_loop_creates_one_when_none_is_current():
    """Regression for the first live Kraken run (2026-08-03): uvloop's policy
    (installed by cryptofeed) raises where stock asyncio would create a loop,
    killing the recorder after venue setup but before recording one row."""
    import asyncio

    from cornucopia.recorder.feed import ensure_event_loop

    previous = asyncio.set_event_loop(None) or None
    try:
        loop = ensure_event_loop()
        assert not loop.is_closed()
        assert asyncio.get_event_loop() is loop
        loop.close()
    finally:
        asyncio.set_event_loop(previous)
