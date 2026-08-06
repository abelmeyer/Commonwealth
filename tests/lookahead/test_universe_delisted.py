"""Lookahead audit #3 — universe / survivorship test (SPEC §5). LIVE as of Track F.

``universe(asof)`` for a historical ``asof`` must contain names that have
since delisted. A universe filtered to today's survivors hands every backtest
the winners by construction — the quietest and one of the deadliest lookahead
biases. The dual bias is also audited: a name must never appear before the
moment we could have known it existed (listing lookahead).

Runs against ``cornucopia.loaders.universe.PITUniverse`` both from an explicit
membership table and derived from recorded (synthetic) data via the real
MemoryStore path — no live data (D-031).

**Proof the audit can fail**: a deliberately survivorship-biased universe
implementation (returns only currently-listed names — the natural naive bug)
is asserted to FAIL the same check the honest implementation passes.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import Listing, MemoryStore, PITUniverse  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

UTC = "UTC"
TODAY = pd.Timestamp("2026-08-01", tz=UTC)

# A membership history with both failure modes represented: names dead today
# (the survivorship trap) and a name born late (the listing-lookahead trap).
LISTINGS = [
    Listing("kraken", "BTC-USD", pd.Timestamp("2020-01-01", tz=UTC)),
    Listing("kraken", "ETH-USD", pd.Timestamp("2020-01-01", tz=UTC)),
    Listing("kraken", "LUNA-USD", pd.Timestamp("2021-01-01", tz=UTC),
            delisted_ts=pd.Timestamp("2022-05-13", tz=UTC)),
    Listing("kraken", "FTT-USD", pd.Timestamp("2021-06-01", tz=UTC),
            delisted_ts=pd.Timestamp("2022-11-12", tz=UTC)),
    Listing("kraken", "NEWCOIN-USD", pd.Timestamp("2026-01-01", tz=UTC)),
]
HISTORICAL_ASOF = pd.Timestamp("2022-01-01", tz=UTC)  # LUNA and FTT alive, dead today
SINCE_DELISTED = {"LUNA-USD", "FTT-USD"}


def _delisted_names_present(universe_fn, asof: pd.Timestamp, expected: set) -> set:
    """The audit's core check: which since-delisted names does the universe
    still report for a historical asof? Must equal ``expected`` in full."""
    return expected & set(universe_fn(asof))


def test_historical_universe_contains_since_delisted_names():
    uni = PITUniverse(LISTINGS)
    present = _delisted_names_present(uni.universe, HISTORICAL_ASOF, SINCE_DELISTED)
    assert present == SINCE_DELISTED, (
        f"universe({HISTORICAL_ASOF:%Y-%m-%d}) is survivorship-biased: "
        f"missing since-delisted names {SINCE_DELISTED - present}"
    )
    # and the fixture is not vacuous: those names really are gone today
    assert _delisted_names_present(uni.universe, TODAY, SINCE_DELISTED) == set()


def test_no_listing_lookahead():
    uni = PITUniverse(LISTINGS)
    assert "NEWCOIN-USD" not in uni.universe(HISTORICAL_ASOF), (
        "universe(asof) contains a name listed after asof — listing lookahead"
    )
    assert "NEWCOIN-USD" in uni.universe(TODAY)


def test_membership_flips_exactly_at_the_known_delisting_moment():
    uni = PITUniverse(LISTINGS)
    delist = pd.Timestamp("2022-05-13", tz=UTC)
    assert "LUNA-USD" in uni.universe(delist - pd.Timedelta(seconds=1))
    assert "LUNA-USD" not in uni.universe(delist)


def test_universe_derived_from_recorded_data_keeps_dead_feeds():
    """Same audit against membership derived from the recorded store: a feed
    that went silent long ago must still appear for an asof when it traded."""
    t0 = pd.Timestamp("2026-01-01T00:00:00Z")
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(
        periods=400, freq="250ms", seed=1, symbol="BTC-USD", start=t0))
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(
        periods=100, freq="250ms", seed=2, symbol="DEADCOIN-USD", start=t0))
    uni = PITUniverse.from_store(store, stale_after=pd.Timedelta(seconds=30))

    historical = t0 + pd.Timedelta(seconds=10)   # DEADCOIN still printing
    latest = t0 + pd.Timedelta(seconds=99)       # long silent by now
    assert _delisted_names_present(uni.universe, historical, {"DEADCOIN-USD"}) == {"DEADCOIN-USD"}
    assert "DEADCOIN-USD" not in uni.universe(latest)
    assert "BTC-USD" in uni.universe(latest)


# --- proof the audit can fail: a planted survivorship-biased universe -------

def _biased_universe(asof: pd.Timestamp) -> list:
    """PLANTED VIOLATION: the naive implementation — take today's listings
    and pretend they were the universe at every historical asof."""
    survivors = [l for l in LISTINGS if l.delisted_ts is None]
    return sorted(l.symbol for l in survivors if l.listed_ts <= asof)


def test_audit_catches_survivorship_biased_universe():
    present = _delisted_names_present(_biased_universe, HISTORICAL_ASOF, SINCE_DELISTED)
    assert present != SINCE_DELISTED, (
        "the audit failed to catch a deliberately survivorship-biased "
        "universe — it would also miss a real one"
    )
    # specifically: the biased universe silently dropped every dead name
    assert present == set()
