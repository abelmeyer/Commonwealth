"""Lookahead audit #2 for the Arena strategy layer (SPEC §5/§18, Track K). LIVE.

Track F's ``tests/lookahead/test_shuffle.py`` proved the label-shuffle audit
against the reference PIT feature pipeline — a bare signal function called
directly on a dataframe. This file proves the same audit against the
Arena's actual strategy layer: a real ``Strategy`` callable driven through
``arena.engine.Engine`` one ``EventContext`` at a time, exactly as it runs
in production. This is the Phase 2 acceptance the charter calls for
(docs/parallel-tracks.md Track K) — completing, for ``arena/``, what Track F
already established for ``cornucopia/loaders``.

Method, reusing Track F's own shuffle/label/IC primitives
(``cornucopia.loaders.features``) rather than re-deriving them — D-067
specifically anticipated this ("Track G expected to import the PIT
primitives rather than duplicate them"):

1. Build one synthetic trades frame (``tools.synth_market_data``).
2. For each of ``N_SHUFFLES`` seeds, shuffle its per-trade returns
   (``F.shuffle_trade_returns``) — same timestamps/sides/sizes, prices
   reassembled from the same multiplicative returns in a random order, so
   the resulting path is serially independent.
3. Run a strategy through the real ``Engine`` on the event stream built from
   THAT shuffled frame, and read off the side (+1 buy / -1 sell) of every
   order it placed and the ``known_ts`` it placed it at — the "signal."
4. Label every decision point with the forward return of the SAME shuffled
   frame at ``known_ts + HORIZON`` (``F.forward_return``) — literally what a
   leaky strategy would need to read to "know" the answer.
5. Spearman IC (``F.spearman_ic``) between signal and label, across
   ``N_SHUFFLES`` rounds; verdict identical to Track F's:
   mean|IC| < 0.15 and every |IC| < 0.25.

An honestly causal strategy (``arena.strategies.MomentumStrategy``,
``MeanReversionStrategy``) only ever reacts to ``ctx.mid_prices`` — the
price path as delivered, past and present, through the one channel
``EventContext`` exposes (D-069's structural defense: there is no *other*
field on it to read). On a serially-independent shuffled series, whatever
either honestly decided has ~zero relationship to what comes next, shuffle
after shuffle — that is what "PASS" below verifies, not merely "the audit
did not crash."

A strategy wired to peek at the true future price of that same shuffled
series — bypassing ``EventContext`` entirely and closing over the dataframe
directly, since nothing in Python stops a callable from doing that — keeps
its edge regardless of how the price path was shuffled, because the label
leak travels with the peek. **Proof the audit can fail**, mirroring Track F
exactly: a full-peek leaky strategy (trades on the sign of the true
``HORIZON``-ahead forward return) and a subtler partial-peek leaky strategy
(trades on the sign of a much-shorter-horizon forward return — the
small-alignment-bug class of leak, much weaker than a full peek) are both
asserted to FAIL the verdict below. Both directions are proven in this one
file: honest strategies pass it, leaky ones — obvious and subtle — do not.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import features as F  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

from arena.engine import Engine, EventContext  # noqa: E402
from arena.events import build_event_stream  # noqa: E402
from arena.orders import Order, Side  # noqa: E402
from arena.strategies import MeanReversionStrategy, MomentumStrategy  # noqa: E402
from tests.arena.fakes import zero_cost_model  # noqa: E402

ASSET = M.DEFAULT_SYMBOL
HORIZON = pd.Timedelta(seconds=5)
N_SHUFFLES = 5
MEAN_ABS_IC_BOUND = 0.15
MAX_ABS_IC_BOUND = 0.25
MIN_OBS = 30


@pytest.fixture(scope="module")
def base_trades():
    # 2400 * 250ms = 10 minutes of synthetic trades (same size as Track F's
    # own fixture) — enough that even the slower-firing mean-reversion
    # strategy clears MIN_OBS by a wide margin on every shuffle, so the
    # honest-pass bound below isn't sample-starved.
    return M.generate_trades(periods=2400, freq="250ms", seed=42, symbol=ASSET)


def _signal_and_label(trades: pd.DataFrame, strategy) -> tuple[np.ndarray, np.ndarray]:
    """Drive `strategy` through the real Engine on `trades`'s event stream.

    Returns (signal, label): `signal` is the +1/-1 side of every order the
    strategy placed, `label` is the forward return of this SAME frame at
    that order's known_ts — the two arrays `F.spearman_ic` correlates.
    """
    events = build_event_stream({S.CHANNEL_TRADES: trades})
    result = Engine(events, strategy, zero_cost_model).run()
    if result.trade_log.empty:
        return np.array([]), np.array([])
    known_ts = pd.DatetimeIndex(result.trade_log["known_ts"])
    signal = np.where(result.trade_log["side"] == "buy", 1.0, -1.0)
    label = F.forward_return(trades, known_ts, HORIZON)
    return signal, label


def _shuffled_ics(base_trades: pd.DataFrame, strategy_factory) -> list[float]:
    """One IC per shuffle seed, for any zero-arg `strategy_factory` — a
    fresh strategy instance every round, since momentum/mean-reversion carry
    mutable trailing-window state that must not leak across shuffles."""
    ics = []
    for seed in range(N_SHUFFLES):
        shuffled = F.shuffle_trade_returns(base_trades, seed=seed)
        signal, label = _signal_and_label(shuffled, strategy_factory(shuffled))
        ics.append(F.spearman_ic(signal, label, min_obs=MIN_OBS))
    return ics


def _verdict(ics) -> bool:
    """The audit's pass rule; shared by the honest tests and the tripwires."""
    abs_ics = np.abs(ics)
    return bool(abs_ics.mean() < MEAN_ABS_IC_BOUND and abs_ics.max() < MAX_ABS_IC_BOUND)


# --- honest strategies: must PASS -------------------------------------------

@pytest.mark.parametrize(
    "strategy_factory",
    [
        lambda _shuffled: MomentumStrategy(ASSET, window=10, size=1.0),
        lambda _shuffled: MeanReversionStrategy(ASSET, window=20, z_threshold=1.0, size=1.0),
    ],
    ids=["momentum", "mean_reversion"],
)
def test_honest_strategy_has_no_ic_on_shuffled_labels(base_trades, strategy_factory):
    ics = _shuffled_ics(base_trades, strategy_factory)
    assert _verdict(ics), (
        f"shuffle audit FAILED an honest strategy: ICs {np.round(ics, 4).tolist()} "
        "— it retains predictive power on serially-independent shuffled "
        "returns, which an honestly causal strategy (reacting only to "
        "EventContext.mid_prices) should not"
    )


def test_honest_strategy_ics_are_deterministic(base_trades):
    """The audit is reproducible — a flaky leak detector protects nothing."""
    factory = lambda _shuffled: MomentumStrategy(ASSET, window=10, size=1.0)  # noqa: E731
    a = _shuffled_ics(base_trades, factory)
    b = _shuffled_ics(base_trades, factory)
    assert a == b


# --- planted leak: must FAIL ------------------------------------------------

class _LeakyOracleStrategy:
    """PLANTED VIOLATION (test fixture only — never imported by arena/).

    Bypasses ``EventContext.mid_prices`` entirely and reads the true future
    price of ``trades`` directly out of a closed-over dataframe — the label
    this whole audit exists to catch a strategy for reading. There is no
    channel on ``EventContext`` that could do this (D-069); the leak here is
    Python letting any callable close over whatever it wants, which is
    exactly the class of bug (a strategy author reaching for a global
    dataframe instead of ``ctx.mid_prices``) the shuffle audit is the
    backstop for.

    ``horizon`` shorter than ``HORIZON`` makes this the "subtle" variant —
    still a leak, just a partial one (mirrors ``test_shuffle.py``'s
    ``_leaky_subtle_peek``): it peeks less far ahead than the label it will
    be scored against, so it should score a real but weaker IC, not ~1.0.
    """

    def __init__(self, asset: str, trades: pd.DataFrame, *, horizon: pd.Timedelta, size: float = 1.0):
        self.asset = asset
        self._trades = trades  # THE LEAK: the full frame, future rows included
        self.horizon = horizon
        self.size = size
        self._position_side: Side | None = None

    def __call__(self, ctx: EventContext):
        current = ctx.mid_prices.get(self.asset)
        if current is None:
            return None
        future_ts = pd.DatetimeIndex([ctx.known_ts + self.horizon])
        future_price = F.price_asof(self._trades, future_ts)[0]
        if np.isnan(future_price):
            return None
        desired = Side.BUY if future_price > current else Side.SELL
        if desired == self._position_side:
            return None
        self._position_side = desired
        return [Order(asset=self.asset, side=desired, size=self.size, known_ts=ctx.known_ts)]


def test_full_peek_leaky_strategy_is_caught_by_the_audit(base_trades):
    factory = lambda shuffled: _LeakyOracleStrategy(ASSET, shuffled, horizon=HORIZON)  # noqa: E731
    ics = _shuffled_ics(base_trades, factory)
    assert not _verdict(ics), (
        f"the shuffle audit PASSED a strategy that reads the label directly "
        f"(ICs {np.round(ics, 4).tolist()}) — it would also pass a real leak"
    )
    assert min(ics) > 0.8, "sanity: a full future-price peek should score close to a perfect IC"


def test_subtle_partial_peek_leaky_strategy_is_also_caught(base_trades):
    """A weaker leak — deciding off the true 1s-ahead price instead of the
    full 5s HORIZON it's scored against, the small-alignment-bug class of
    leak — is still caught, not just an obvious full peek (mirrors
    test_shuffle.py's dual-leak proof that the detector discriminates on
    leakage, not just on the loudest possible violation)."""
    factory = lambda shuffled: _LeakyOracleStrategy(  # noqa: E731
        ASSET, shuffled, horizon=pd.Timedelta(seconds=1)
    )
    ics = _shuffled_ics(base_trades, factory)
    assert not _verdict(ics), (
        f"the shuffle audit PASSED a subtle partial-peek strategy (ICs "
        f"{np.round(ics, 4).tolist()}) — a weaker real leak would also pass"
    )
