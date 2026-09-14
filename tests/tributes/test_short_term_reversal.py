"""H7 — short-term reversal, volume-conditioned, on planted synthetic bars.

Every case here has an answer known before the code runs: a large move on
ordinary volume must fade, the same move on heavy volume must not, and neither
leg alone is H7. Nothing reads recorded data — evaluating a slate hypothesis on
real data is the funnel's job, spends a trial, and is operator-gated.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.orders import Side
from tributes.reversal.short_term_reversal import ShortTermReversalStrategy

from .helpers import bar_ctx

ASSET = "AAPL"
BASELINE = 10
LOOKBACK = 5
NORMAL_VOLUME = 1_000.0


def _strategy(**kwargs):
    defaults = dict(
        lookback=LOOKBACK,
        baseline_window=BASELINE,
        move_threshold=0.05,
        volume_ratio_max=1.0,
        hold=3,
    )
    defaults.update(kwargs)
    return ShortTermReversalStrategy(ASSET, **defaults)


def _feed(strategy, closes, volumes, start_session=0):
    """Push (close, volume) pairs as consecutive sessions; return every order."""
    orders = []
    for i, (close, volume) in enumerate(zip(closes, volumes)):
        out = strategy(bar_ctx(ASSET, close=close, volume=volume, session=start_session + i))
        orders.extend(list(out or []))
    return orders


def _flat_baseline(price=100.0, volume=NORMAL_VOLUME, n=BASELINE):
    return [price] * n, [volume] * n


# ---------------------------------------------------------------------------
# The two legs, together and apart
# ---------------------------------------------------------------------------


def test_a_large_fall_on_ordinary_volume_is_bought():
    """The registered case: liquidity demand, unaccompanied by participation."""
    closes, volumes = _flat_baseline()
    # -10% over the formation window, on exactly baseline volume.
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK

    orders = _feed(_strategy(), closes, volumes)
    assert len(orders) == 1
    assert orders[0].side is Side.BUY
    assert orders[0].asset == ASSET


def test_a_large_rise_on_ordinary_volume_is_sold():
    closes, volumes = _flat_baseline()
    closes += [100.0, 102.5, 105.0, 107.5, 110.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK

    orders = _feed(_strategy(), closes, volumes)
    assert len(orders) == 1
    assert orders[0].side is Side.SELL


def test_the_same_fall_on_heavy_volume_is_refused():
    """Information arrives with participation. This is the leg that makes H7
    a hypothesis rather than a generic reversal strategy, so it is the leg
    whose failure would be silent and profitable-looking."""
    closes, volumes = _flat_baseline()
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME * 3] * LOOKBACK  # ratio 3.0 > volume_ratio_max 1.0

    assert _feed(_strategy(), closes, volumes) == []


def test_a_quiet_market_with_no_move_does_nothing():
    """The volume condition alone is not a signal."""
    closes, volumes = _flat_baseline()
    closes += [100.0, 100.1, 99.9, 100.2, 100.0]
    volumes += [NORMAL_VOLUME * 0.2] * LOOKBACK  # very quiet, but no move

    assert _feed(_strategy(), closes, volumes) == []


def test_a_move_just_below_the_threshold_does_not_fire():
    closes, volumes = _flat_baseline()
    closes += [100.0, 99.0, 98.0, 97.0, 95.5]  # -4.5%, under the 5% threshold
    volumes += [NORMAL_VOLUME] * LOOKBACK

    assert _feed(_strategy(), closes, volumes) == []


def test_the_volume_ratio_boundary_is_inclusive():
    """At exactly the registered ratio the move still counts as unconfirmed —
    the condition is 'no more than', and a boundary that flipped silently
    would make the registered number mean something other than it says."""
    closes, volumes = _flat_baseline()
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK  # ratio exactly 1.0

    assert len(_feed(_strategy(), closes, volumes)) == 1

    closes2, volumes2 = _flat_baseline()
    closes2 += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes2 += [NORMAL_VOLUME * 1.01] * LOOKBACK  # a hair over
    assert _feed(_strategy(), closes2, volumes2) == []


# ---------------------------------------------------------------------------
# The holding period
# ---------------------------------------------------------------------------


def test_the_position_flattens_after_the_registered_number_of_sessions():
    strategy = _strategy(hold=3)
    closes, volumes = _flat_baseline()
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK
    entry = _feed(strategy, closes, volumes)
    assert len(entry) == 1 and entry[0].side is Side.BUY

    n = len(closes)
    # Two more sessions: still holding.
    assert _feed(strategy, [90.0, 90.0], [NORMAL_VOLUME] * 2, start_session=n) == []
    # The third: flatten.
    exit_orders = _feed(strategy, [90.0], [NORMAL_VOLUME], start_session=n + 2)
    assert len(exit_orders) == 1
    assert exit_orders[0].side is Side.SELL, "flattening a long is a sell"


def test_the_hold_is_counted_in_sessions_not_wall_clock():
    """A three-day weekend must not end the hold early, and a dense midweek
    stretch must not end it late: the count is this asset's own bars."""
    strategy = _strategy(hold=3)
    closes, volumes = _flat_baseline()
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK
    _feed(strategy, closes, volumes)

    n = len(closes)
    # Sessions spaced ten calendar days apart — far past any timedelta hold.
    out = []
    for i in range(2):
        out += list(strategy(bar_ctx(ASSET, close=90.0, volume=NORMAL_VOLUME, session=n + i * 10)) or [])
    assert out == [], "two bars is not three, however much calendar time passed"


def test_one_move_cannot_double_trigger():
    """Re-entry needs the formation window to refill after the exit."""
    strategy = _strategy(hold=1)
    closes, volumes = _flat_baseline()
    closes += [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes += [NORMAL_VOLUME] * LOOKBACK
    assert len(_feed(strategy, closes, volumes)) == 1

    n = len(closes)
    # The very next bar flattens; the one after cannot immediately re-enter
    # on the same move, because history was cleared at the exit.
    after = _feed(strategy, [90.0, 90.0], [NORMAL_VOLUME] * 2, start_session=n)
    assert [o.side for o in after] == [Side.SELL]


# ---------------------------------------------------------------------------
# Refusals and hygiene
# ---------------------------------------------------------------------------


def test_nothing_fires_before_the_windows_are_full():
    strategy = _strategy()
    closes = [100.0] * (BASELINE + LOOKBACK - 1)
    assert _feed(strategy, closes, [NORMAL_VOLUME] * len(closes)) == []


def test_another_symbols_bars_are_ignored():
    strategy = _strategy()
    for i in range(BASELINE + LOOKBACK + 5):
        assert strategy(bar_ctx("MSFT", close=100.0 - i, volume=NORMAL_VOLUME, session=i)) is None


def test_a_zero_baseline_volume_is_not_an_unconfirmed_move():
    """'Was it volume-confirmed?' has no answer against zero trailing volume,
    and an unanswerable condition must not read as a satisfied one."""
    closes = [100.0] * BASELINE + [100.0, 97.5, 95.0, 92.5, 90.0]
    volumes = [0.0] * BASELINE + [0.0] * LOOKBACK
    assert _feed(_strategy(), closes, volumes) == []


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"lookback": 1}, "lookback"),
        ({"baseline_window": 0}, "baseline_window"),
        ({"move_threshold": 0.0}, "move_threshold"),
        ({"volume_ratio_max": 0.0}, "volume_ratio_max"),
        ({"hold": 0}, "hold"),
    ],
)
def test_unusable_parameters_are_refused_at_construction(kwargs, match):
    with pytest.raises(ValueError, match=match):
        _strategy(**kwargs)
