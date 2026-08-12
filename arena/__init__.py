"""Arena: the event-driven backtester core (SPEC §6, Track G).

Owned exclusively by the ``arena/`` package and ``tests/arena/`` (see
CLAUDE.md worker-session boundaries: PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md,
``cornucopia/``, ``gamemaker/``, and ``costs/`` belong to other tracks).

Scope: an event loop over time-ordered market events (``arena.events``), a
reference-price tracker (``arena.pricing``), an L2 depth reconstruction
(``arena.book``), a portfolio/position ledger (``arena.portfolio``),
order/fill objects (``arena.orders``), the fill models and latency model
that decide whether an order trades at all (``arena.fills``,
``arena.latency``, ``arena.spread``), recorder-gap detection and the policy
that keeps P&L from leaking across a blackout (``arena.gaps``), the L2 book
walk RULES §3 D1 binds taker slippage to (``arena.taker``), and per-run
outputs — equity curve, per-trade log, turnover (``arena.results``).

The fill models are shared code by design, not Arena-private (SPEC §6,
D-095): one implementation of queue position and latency, imported by live
execution rather than re-derived there.

Out of scope, by design: fee/slippage/impact modeling (Track H's
``costs/`` package — injected here via the ``CostModel`` protocol) and the
Gamemaker validation gauntlet (``gamemaker/``, consumes Arena output, never
reimplemented here).
"""
from arena.book import BookTracker, BookUpdate, LevelChange
from arena.costs import AggregateCostModel, CostModel
from arena.engine import Engine, EventContext, Strategy, make_production_engine
from arena.events import MarketEvent, build_event_stream
from arena.fills import (
    ExecutionContext,
    FillModel,
    ImmediateFillModel,
    QueueFillModel,
    RestingOrder,
    TouchFillModel,
)
from arena.gaps import (
    POLICY_FLATTEN,
    POLICY_IGNORE,
    POLICY_REFUSE,
    Gap,
    GapLeg,
    GapRefusedError,
    GapReport,
    find_stream_gaps,
)
from arena.latency import ZERO_LATENCY, LatencyModel
from arena.orders import (
    ORIGIN_GAP_FLATTEN,
    ORIGIN_GAP_REENTER,
    ORIGIN_STRATEGY,
    Fill,
    Order,
    OrderType,
    Side,
)
from arena.portfolio import Portfolio, Position
from arena.results import RunResult
from arena.spread import FillSpread, fill_assumption_spread, run_fill_spread
from arena.strategies import MeanReversionStrategy, MomentumStrategy
from arena.taker import BookWalkReport, BookWalkTaker, UnwalkableBookError, WalkResult

__all__ = [
    "AggregateCostModel",
    "CostModel",
    "Engine",
    "EventContext",
    "Strategy",
    "make_production_engine",
    "MarketEvent",
    "build_event_stream",
    "BookTracker",
    "BookUpdate",
    "LevelChange",
    "ExecutionContext",
    "FillModel",
    "ImmediateFillModel",
    "TouchFillModel",
    "QueueFillModel",
    "RestingOrder",
    "LatencyModel",
    "ZERO_LATENCY",
    "Fill",
    "Order",
    "OrderType",
    "Side",
    "ORIGIN_STRATEGY",
    "ORIGIN_GAP_FLATTEN",
    "ORIGIN_GAP_REENTER",
    "Gap",
    "GapLeg",
    "GapReport",
    "GapRefusedError",
    "find_stream_gaps",
    "POLICY_FLATTEN",
    "POLICY_IGNORE",
    "POLICY_REFUSE",
    "BookWalkTaker",
    "BookWalkReport",
    "WalkResult",
    "UnwalkableBookError",
    "Portfolio",
    "Position",
    "RunResult",
    "FillSpread",
    "fill_assumption_spread",
    "run_fill_spread",
    "MeanReversionStrategy",
    "MomentumStrategy",
]
