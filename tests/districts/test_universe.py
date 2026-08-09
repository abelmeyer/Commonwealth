"""D2 PIT universe — SPEC §5 audit #3 applied to District 2 (the test that matters).

Survivorship bias is the single most common way equity backtests lie: a
universe filtered to today's survivors hands every backtest the winners by
construction. This module proves ``D2Universe.universe(asof)`` for a
HISTORICAL ``asof`` includes names that have since delisted, proves it does
NOT include names not yet listed at that ``asof`` (the dual "listing
lookahead" bias), and — the part that makes the first two claims meaningful —
proves the check itself is capable of failing by running it against a
deliberately survivorship-biased implementation.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.loaders import Listing
from districts.d2.universe import DEFAULT_CONFIG_PATH, D2Universe, load_listings

UTC = "UTC"

# Mirrors the shape of config/d2_universe.yaml: two survivors, three names
# since delisted at well-separated historical dates, plus one name born late
# (to exercise the listing-lookahead side of the same audit).
LISTINGS = [
    Listing("ALPACA", "AAPL", pd.Timestamp("1980-12-12", tz=UTC)),
    Listing("ALPACA", "MSFT", pd.Timestamp("1986-03-13", tz=UTC)),
    Listing("ALPACA", "ENE", pd.Timestamp("1985-07-01", tz=UTC),
            delisted_ts=pd.Timestamp("2002-01-16", tz=UTC)),
    Listing("ALPACA", "WCOM", pd.Timestamp("1989-01-01", tz=UTC),
            delisted_ts=pd.Timestamp("2002-07-22", tz=UTC)),
    Listing("ALPACA", "LEH", pd.Timestamp("1994-05-01", tz=UTC),
            delisted_ts=pd.Timestamp("2008-09-17", tz=UTC)),
    Listing("ALPACA", "NEWCO", pd.Timestamp("2026-01-01", tz=UTC)),
]
TODAY = pd.Timestamp("2026-08-01", tz=UTC)
# LEH is alive at this historical asof, dead today — the fixture the PR
# description calls out: "a name delists mid-history".
HISTORICAL_ASOF = pd.Timestamp("2008-01-01", tz=UTC)
SINCE_DELISTED_AT_HISTORICAL_ASOF = {"LEH"}


def _uni():
    return D2Universe.from_listings("ALPACA", LISTINGS)


def test_universe_before_delisting_contains_the_delisted_name():
    """The core claim: universe(asof) BEFORE the delisting contains it."""
    uni = _uni()
    symbols = {i.symbol for i in uni.universe(HISTORICAL_ASOF)}
    assert SINCE_DELISTED_AT_HISTORICAL_ASOF <= symbols, (
        f"universe({HISTORICAL_ASOF:%Y-%m-%d}) is survivorship-biased: "
        f"missing {SINCE_DELISTED_AT_HISTORICAL_ASOF - symbols}"
    )
    # and the fixture is not vacuous: LEH really is gone by today
    assert "LEH" not in {i.symbol for i in uni.universe(TODAY)}


def test_membership_flips_exactly_at_the_known_delisting_moment():
    uni = _uni()
    delist = pd.Timestamp("2008-09-17", tz=UTC)
    before = {i.symbol for i in uni.universe(delist - pd.Timedelta(seconds=1))}
    at = {i.symbol for i in uni.universe(delist)}
    assert "LEH" in before
    assert "LEH" not in at


def test_multiple_delisted_names_all_present_at_a_wide_historical_asof():
    uni = _uni()
    # 2001-01-01: ENE still alive (delists 2002-01-16), WCOM alive, LEH alive.
    symbols = {i.symbol for i in uni.universe(pd.Timestamp("2001-01-01", tz=UTC))}
    assert {"ENE", "WCOM", "LEH"} <= symbols


def test_no_listing_lookahead():
    uni = _uni()
    assert "NEWCO" not in {i.symbol for i in uni.universe(HISTORICAL_ASOF)}
    assert "NEWCO" in {i.symbol for i in uni.universe(TODAY)}


def test_instrument_carries_the_listing_interval():
    uni = _uni()
    (leh,) = [i for i in uni.universe(HISTORICAL_ASOF) if i.symbol == "LEH"]
    assert leh.venue == "ALPACA"
    assert leh.listed_ts == pd.Timestamp("1994-05-01", tz=UTC)
    assert leh.delisted_ts == pd.Timestamp("2008-09-17", tz=UTC)


# --- proof the audit can fail: a planted survivorship-biased universe -------

def _biased_universe(listings, asof: pd.Timestamp) -> "set[str]":
    """PLANTED VIOLATION: the naive bug — today's survivors only, applied
    retroactively to every historical asof."""
    survivors = [l for l in listings if l.delisted_ts is None]
    return {l.symbol for l in survivors if l.listed_ts <= asof}


def test_audit_catches_survivorship_biased_universe():
    biased = _biased_universe(LISTINGS, HISTORICAL_ASOF)
    assert not (SINCE_DELISTED_AT_HISTORICAL_ASOF <= biased), (
        "the audit failed to catch a deliberately survivorship-biased "
        "universe — it would also miss a real one"
    )
    assert biased.isdisjoint(SINCE_DELISTED_AT_HISTORICAL_ASOF)


# --- config/d2_universe.yaml itself -----------------------------------------

def test_committed_config_parses_and_matches_the_fixture_shape():
    assert DEFAULT_CONFIG_PATH.exists(), "config/d2_universe.yaml is missing"
    venue, listings = load_listings()
    assert venue == "ALPACA"
    symbols = {l.symbol for l in listings}
    assert {"AAPL", "MSFT", "ENE", "WCOM", "LEH"} <= symbols
    delisted = {l.symbol for l in listings if l.delisted_ts is not None}
    assert {"ENE", "WCOM", "LEH"} <= delisted
    survivors = {l.symbol for l in listings if l.delisted_ts is None}
    assert {"AAPL", "MSFT"} <= survivors


def test_committed_config_universe_is_survivorship_safe_at_a_historical_asof():
    uni = D2Universe.from_config()
    # 2001-06-01: WCOM (delists 2002-07-22) and ENE (delists 2002-01-16) are
    # both still alive. A survivorship-biased loader (today's survivors only,
    # applied retroactively) would drop them here even though they legitimately
    # traded on this date — that is exactly the bug this universe must not have.
    historical_asof = pd.Timestamp("2001-06-01", tz=UTC)
    symbols = {i.symbol for i in uni.universe(historical_asof)}
    assert {"WCOM", "ENE"} <= symbols
    # and both are gone by today — the fixture is not vacuous
    assert {"WCOM", "ENE"}.isdisjoint({i.symbol for i in uni.universe(TODAY)})


def test_load_listings_rejects_malformed_entry(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("venue: ALPACA\nlistings:\n  - symbol: AAPL\n")  # missing listed_ts
    with pytest.raises(ValueError):
        load_listings(bad)


def test_load_listings_rejects_missing_venue(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("listings: []\n")
    with pytest.raises(ValueError):
        load_listings(bad)
