"""Shared fixtures for the sweep tests.

The fake MLflow client is the canonical one from
``tests/cornucopia/test_trials.py`` (imported, not copied — the Track J
charter says to use that pattern, and one shared fake cannot drift from the
counting semantics the registry's own tests pin down). Market data is
synthetic only (``tools.synth_market_data``); no live data anywhere.
"""
from __future__ import annotations

from arena.orders import Order, Side
from cornucopia.recorder import schemas as S
from cornucopia.trials import TrialRegistry, TrialsConfig
from tests.cornucopia.test_trials import FakeMlflowClient
from tools.synth_market_data import generate_book, generate_trades

SYMBOL = "BTC-USDT-PERP"  # tools.synth_market_data.DEFAULT_SYMBOL

SCOPE = dict(
    tribute_id="T-9001",
    family="momentum",
    district="D1",
    git_sha="deadbee",
)


def make_registry() -> tuple[TrialRegistry, FakeMlflowClient]:
    fake = FakeMlflowClient()
    return TrialRegistry(config=TrialsConfig(), client=fake), fake


def make_frames(periods: int = 120, seed: int = 11) -> dict:
    return {
        S.CHANNEL_BOOK: generate_book(periods=periods, seed=seed),
        S.CHANNEL_TRADES: generate_trades(periods=periods, seed=seed),
    }


def flat_cost_model(asset: str, size: float, urgency: float, tod: float):
    """Trivial arena CostModel: constant 5 bps expected, 1 bps std."""
    return 5.0, 1.0


def momentum_factory(params: dict):
    """Toy momentum strategy: hold +size when the mid rose over `lookback` mids.

    Deliberately simple but genuinely trading, so equity curves differ by
    cell and returns are non-degenerate. A ``"noop"`` param is ignored
    (used by tests that need distinct cells with identical behaviour).
    """
    lookback = int(params.get("lookback", 5))
    size = float(params.get("size", 0.5))
    mids: list = []

    def strategy(ctx):
        mid = ctx.mid_prices.get(SYMBOL)
        if mid is None:
            return []
        mids.append(mid)
        if len(mids) <= lookback:
            return []
        signal = 1.0 if mid > mids[-1 - lookback] else -1.0
        delta = signal * size - ctx.portfolio.position(SYMBOL).qty
        if abs(delta) < 1e-12:
            return []
        side = Side.BUY if delta > 0 else Side.SELL
        return [Order(asset=SYMBOL, side=side, size=abs(delta),
                      known_ts=ctx.known_ts, urgency=0.7)]

    return strategy


def raising_factory_for(bad_params: dict, inner=momentum_factory):
    """A factory that raises for one specific cell and delegates otherwise."""

    def factory(params: dict):
        if all(params.get(k) == v for k, v in bad_params.items()):
            raise RuntimeError(f"factory refused params {params}")
        return inner(params)

    return factory
