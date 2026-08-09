"""H4 lead-lag: fires when the leader has moved and the follower lags."""
from __future__ import annotations

import pytest

from arena.orders import Side
from tests.tributes.helpers import trade_ctx, ts
from tributes.momentum.cross_venue_lead_lag import CrossVenueLeadLagStrategy

ASSET = "BTC-USD"
DEEP, THIN = "DEEP-VENUE", "THIN-VENUE"


def _strategy(**overrides):
    kwargs = dict(leader_venue=DEEP, follower_venue=THIN, gap_threshold=0.001, size=1.0)
    kwargs.update(overrides)
    return CrossVenueLeadLagStrategy(ASSET, **kwargs)


def test_planted_leader_move_buys_the_lagging_follower():
    """The mechanism's condition: the deep venue repriced up, the thin venue
    has not. The follower is predicted to follow -> BUY."""
    strat = _strategy()
    assert strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, venue=THIN, known_ts=ts(0))) is None
    orders = strat(trade_ctx(ASSET, side="buy", price=100.5, size=1.0, venue=DEEP, known_ts=ts(1)))
    assert orders is not None
    [order] = orders
    assert order.side is Side.BUY
    assert order.asset == ASSET


def test_planted_leader_drop_sells_the_lagging_follower():
    strat = _strategy()
    strat(trade_ctx(ASSET, side="sell", price=100.0, size=1.0, venue=THIN, known_ts=ts(0)))
    orders = strat(trade_ctx(ASSET, side="sell", price=99.5, size=1.0, venue=DEEP, known_ts=ts(1)))
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_silent_when_venues_agree():
    """Both venues print the same path: no gap ever opens, no trade ever."""
    strat = _strategy()
    fired = False
    for i, price in enumerate([100.0, 100.02, 100.05, 100.03, 100.06]):
        for venue in (DEEP, THIN):
            out = strat(trade_ctx(ASSET, side="buy", price=price, size=1.0, venue=venue, known_ts=ts(2 * i + (venue == THIN))))
            fired = fired or out is not None
    assert not fired


def test_silent_until_both_venues_have_printed():
    strat = _strategy()
    # Only the leader has printed — there is no follower price to compare.
    for i in range(5):
        assert strat(trade_ctx(ASSET, side="buy", price=100.0 + i, size=1.0, venue=DEEP, known_ts=ts(i))) is None


def test_silent_inside_the_gap_band():
    strat = _strategy(gap_threshold=0.001)
    strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, venue=THIN, known_ts=ts(0)))
    # 0.05% gap < 0.1% threshold
    assert strat(trade_ctx(ASSET, side="buy", price=100.05, size=1.0, venue=DEEP, known_ts=ts(1))) is None


def test_ignores_third_venues_and_other_assets():
    strat = _strategy()
    strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, venue=THIN, known_ts=ts(0)))
    # A wild print on an unrelated venue must not move the leader price...
    assert strat(trade_ctx(ASSET, side="buy", price=200.0, size=1.0, venue="OTHER", known_ts=ts(1))) is None
    # ...nor a different asset on the leader venue.
    assert strat(trade_ctx("ETH-USD", side="buy", price=200.0, size=1.0, venue=DEEP, known_ts=ts(2))) is None
    # The real leader printing flat keeps the strategy silent.
    assert strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, venue=DEEP, known_ts=ts(3))) is None


def test_does_not_resignal_while_the_view_holds_and_flips_cleanly():
    strat = _strategy()
    strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, venue=THIN, known_ts=ts(0)))
    first = strat(trade_ctx(ASSET, side="buy", price=100.5, size=1.0, venue=DEEP, known_ts=ts(1)))
    assert first is not None and first[0].side is Side.BUY
    # Gap persists: same view, no churn.
    assert strat(trade_ctx(ASSET, side="buy", price=100.6, size=1.0, venue=DEEP, known_ts=ts(2))) is None
    # Leader crashes through the follower: view flips to SELL.
    flipped = strat(trade_ctx(ASSET, side="sell", price=99.0, size=1.0, venue=DEEP, known_ts=ts(3)))
    assert flipped is not None
    assert flipped[0].side is Side.SELL


@pytest.mark.parametrize(
    "kwargs",
    [
        {"leader_venue": DEEP, "follower_venue": DEEP},
        {"gap_threshold": 0.0},
        {"gap_threshold": -0.1},
    ],
)
def test_constructor_rejects_degenerate_parameters(kwargs):
    base = dict(leader_venue=DEEP, follower_venue=THIN)
    base.update(kwargs)
    with pytest.raises(ValueError):
        CrossVenueLeadLagStrategy(ASSET, **base)
