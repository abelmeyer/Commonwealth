"""H1 funding carry: fires when crowded funding is planted, silent otherwise."""
from __future__ import annotations

import pytest

from arena.orders import Side
from tests.tributes.helpers import funding_ctx, trade_ctx, ts
from tributes.carry.funding_carry import FundingCarryStrategy

BTC, ETH, SOL = "BTC-USD-PERP", "ETH-USD-PERP", "SOL-USD-PERP"


def test_planted_crowded_funding_shorts_the_crowded_side_and_longs_the_cheap():
    """The mechanism's condition: one symbol's longs are paying heavily,
    another's are not. The strategy must SELL the crowded symbol and BUY the
    cheap one — the registered predicted sign."""
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4, size=2.0)
    assert strat(funding_ctx(ETH, rate=0.0, known_ts=ts(0))) is None  # universe of 1
    orders = strat(funding_ctx(BTC, rate=0.001, known_ts=ts(1)))  # crowded longs on BTC
    assert orders is not None
    by_symbol = {o.asset: o for o in orders}
    assert set(by_symbol) == {BTC, ETH}
    assert by_symbol[BTC].side is Side.SELL  # short the crowded-funding side
    assert by_symbol[ETH].side is Side.BUY
    assert all(o.size == 2.0 for o in orders)


def test_silent_when_no_dispersion_is_planted():
    """Identical funding everywhere = no crowded side = no trade, ever."""
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4)
    for i, (sym, rate) in enumerate([(BTC, 1e-5), (ETH, 1e-5), (SOL, 1e-5)] * 3):
        assert strat(funding_ctx(sym, rate=rate, known_ts=ts(i))) is None


def test_silent_below_the_dispersion_threshold():
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4)
    strat(funding_ctx(BTC, rate=0.0, known_ts=ts(0)))
    # dispersion 5e-5 < 1e-4: real but too small to act on
    assert strat(funding_ctx(ETH, rate=5e-5, known_ts=ts(1))) is None


def test_ignores_non_funding_events():
    """Trade prints are not funding information; the strategy must not react."""
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4)
    assert strat(trade_ctx(BTC, side="buy", price=100.0, size=1.0)) is None


def test_does_not_resignal_while_the_pair_holds():
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4)
    strat(funding_ctx(ETH, rate=0.0, known_ts=ts(0)))
    assert strat(funding_ctx(BTC, rate=0.001, known_ts=ts(1))) is not None
    # Same ranking on the next observation: no churn.
    assert strat(funding_ctx(BTC, rate=0.002, known_ts=ts(2))) is None


def test_pair_change_unwinds_old_pair_then_establishes_new():
    strat = FundingCarryStrategy(min_universe=2, min_dispersion=1e-4, size=1.0)
    strat(funding_ctx(ETH, rate=0.0, known_ts=ts(0)))
    strat(funding_ctx(SOL, rate=1e-5, known_ts=ts(1)))
    first = strat(funding_ctx(BTC, rate=0.001, known_ts=ts(2)))
    assert {(o.asset, o.side) for o in first} == {(BTC, Side.SELL), (ETH, Side.BUY)}
    # Crowding rotates: SOL now the most crowded, BTC normalizes.
    orders = strat(funding_ctx(SOL, rate=0.005, known_ts=ts(3)))
    assert orders is not None
    pairs = [(o.asset, o.side) for o in orders]
    # Unwind comes first (reverse of the old pair), then the new pair.
    assert pairs[:2] == [(BTC, Side.BUY), (ETH, Side.SELL)]
    assert set(pairs[2:]) == {(SOL, Side.SELL), (ETH, Side.BUY)}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_universe": 1},
        {"min_dispersion": 0.0},
        {"min_dispersion": -1e-4},
    ],
)
def test_constructor_rejects_degenerate_parameters(kwargs):
    with pytest.raises(ValueError):
        FundingCarryStrategy(**kwargs)
