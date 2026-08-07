"""Arena: the event-driven backtester core (SPEC §6, Track G).

Owned exclusively by the ``arena/`` package and ``tests/arena/`` (see
CLAUDE.md worker-session boundaries: PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md,
``cornucopia/``, ``gamemaker/``, and ``costs/`` belong to other tracks).

Scope: an event loop over time-ordered market events (``arena.events``), a
reference-price tracker (``arena.pricing``), a portfolio/position ledger
(``arena.portfolio``), order/fill objects (``arena.orders``), and per-run
outputs — equity curve, per-trade log, turnover (``arena.results``).

Out of scope, by design: fee/slippage/impact modeling (Track H's
``costs/`` package — injected here via the ``CostModel`` protocol) and the
Gamemaker validation gauntlet (``gamemaker/``, consumes Arena output, never
reimplemented here).
"""
from arena.costs import AggregateCostModel, CostModel
from arena.engine import Engine, EventContext, Strategy, make_production_engine
from arena.events import MarketEvent, build_event_stream
from arena.orders import Fill, Order, Side
from arena.portfolio import Portfolio, Position
from arena.results import RunResult
from arena.strategies import MeanReversionStrategy, MomentumStrategy

__all__ = [
    "AggregateCostModel",
    "CostModel",
    "Engine",
    "EventContext",
    "Strategy",
    "make_production_engine",
    "MarketEvent",
    "build_event_stream",
    "Fill",
    "Order",
    "Side",
    "Portfolio",
    "Position",
    "RunResult",
    "MeanReversionStrategy",
    "MomentumStrategy",
]
