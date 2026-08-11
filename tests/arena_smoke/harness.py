"""Plumbing rehearsal for T-0002 -> Arena -> costs over ``fixtures/real/``.

Why this exists
---------------
Every piece of the path is merged and unit-tested; the *assembly* had never
been executed. Unit tests prove the parts. This drives the real
``tributes.OrderFlowImbalanceStrategy`` (imported, never reimplemented —
SPEC §6's one-shared-package rule) through the real ``arena`` engine over
the committed real recorded fixtures, with the real ``costs.aggregate``
stack wired in by ``arena.engine.make_production_engine``, and then attacks
its own result with checks that a silently-disconnected pipeline would fail.

What it deliberately does NOT do
--------------------------------
No registration, no intake, no MLflow, no Supabase, no writes of any kind.
Nothing is imported from ``intake``, ``funnel``, ``mlflow`` or
``cornucopia.loaders``; the only I/O is ``pandas.read_parquet`` on the
committed fixture files.

The standing caveat, stated rather than buried
----------------------------------------------
T-0002 is a RULES §4 slate hypothesis (H2). The Round 10 charter's rule is
that evaluating a slate hypothesis against real data is the funnel's job,
spends a real MLflow trial, and is operator-gated
(``tests/tributes/test_no_contamination.py`` enforces the structural half of
that: no module under ``tributes/`` may name a fixture path — and none does,
the fixture path is named *here*, outside that boundary). This module is a
plumbing rehearsal requested explicitly to de-risk trial #1, but it does
produce a P&L number for H2 on data that will be in-sample at registration,
and an operator who reads that number has had a look the pre-registration
was designed to charge for. Treat the numbers as a property of the *wiring*,
not as evidence about the hypothesis, and record the look if T-0002 is
registered afterwards.

Nothing in this module may be tuned to make a result look better. The cost
model, the strategy parameters and the window are taken as committed
(RULES §3: costs are fixed so they cannot be tuned to rescue strategies).

The counterfactuals
-------------------
Every counterfactual replays a *tape* — the exact (event-index, side)
decisions the real strategy produced — through the same engine, so the
signal implementation is never duplicated:

* ``shift=0``           : must reproduce the live run bit-for-bit.
* inverted tape         : sides flipped; gross P&L must be the exact mirror.
* empty tape            : zero orders, zero turnover, zero cost.
* time-shifted tape     : act on the signal Δ *earlier* than it was known,
  i.e. deliberate lookahead. Gross P&L must improve, and improve a lot, or
  the engine is not actually responding to the signal's timing.
* delayed tape          : the control — act Δ *later*; should not improve.
* perfect-foresight oracle : the decisive wiring test. Same trade *times* as
  the live run, but the direction is read off the future price. If a run
  that knows the answer does not make money in this engine, the P&L is not a
  function of the strategy's direction and nothing else in this file means
  anything. Its mirror (the anti-oracle) must lose the same amount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from arena.costs import CostModel  # noqa: F401  (documents the injected shape)
from arena.engine import Engine, EventContext, make_production_engine
from arena.events import MarketEvent, build_event_stream
from arena.fills import FillModel
from arena.orders import Order, Side
from arena.results import RunResult
from costs.calibrate_io import DEFAULT_FIXTURES_DIR, load_recorded_frames
from cornucopia.recorder import schemas as S
from tributes import OrderFlowImbalanceStrategy

__all__ = [
    "FIXTURE_DIR",
    "SMOKE_SYMBOLS",
    "Decision",
    "RecordingStrategy",
    "TapeStrategy",
    "TargetExposureTapeStrategy",
    "ZeroCostModel",
    "GAP_THRESHOLD",
    "build_stream",
    "event_gaps",
    "event_reference_prices",
    "gap_attribution",
    "recorded_coverage",
    "interval_pnl",
    "invert_tape",
    "oracle_targets",
    "recompute_decisions_from_frame",
    "run_live",
    "run_tape",
    "run_targets",
    "run_metrics",
    "shift_tape",
    "summarize",
]

FIXTURE_DIR = DEFAULT_FIXTURES_DIR
SMOKE_SYMBOLS: Tuple[str, ...] = ("BTC-USD", "ETH-USD", "SOL-USD")

#: T-0002's registered parameters, verbatim from
#: ``tributes/microstructure/T-0002-order-flow-imbalance.md`` (window 20,
#: threshold 0.6) and the implementation's own defaults for size/urgency
#: (1.0 asset unit, pure taker). Not tunable here — see the module docstring.
WINDOW = 20
THRESHOLD = 0.6
SIZE = 1.0
URGENCY = 1.0
STARTING_CASH = 1_000_000.0


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------


def build_stream(
    symbol: str,
    *,
    window: Optional[pd.Timedelta] = None,
    channels: Sequence[str] = (S.CHANNEL_BOOK, S.CHANNEL_TRADES),
) -> Tuple[List[MarketEvent], Mapping[str, pd.DataFrame]]:
    """The committed fixture for ``symbol`` as one known_ts-ordered stream.

    ``window`` trims to the first ``window`` of *trade* data (the tests use a
    short window for speed; ``run_smoke.py`` uses the whole fixture).
    """
    book_df, trades_df = load_recorded_frames(symbol)
    if window is not None:
        start = trades_df[S.KNOWN_TS].min()
        end = start + window
        book_df = book_df[(book_df[S.KNOWN_TS] >= start) & (book_df[S.KNOWN_TS] <= end)]
        trades_df = trades_df[
            (trades_df[S.KNOWN_TS] >= start) & (trades_df[S.KNOWN_TS] <= end)
        ]
    frames = {}
    if S.CHANNEL_BOOK in channels:
        frames[S.CHANNEL_BOOK] = book_df
    if S.CHANNEL_TRADES in channels:
        frames[S.CHANNEL_TRADES] = trades_df
    return build_event_stream(frames), frames


# --------------------------------------------------------------------------
# Strategy wrappers (the signal itself is never reimplemented)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    """One order the real strategy emitted, tagged with its event index."""

    index: int
    known_ts: pd.Timestamp
    side: Side


class RecordingStrategy:
    """Passes every context to the real strategy and tapes what came back.

    The engine calls a strategy exactly once per event, in stream order, so
    a call counter is a faithful event index. Orders are returned unchanged:
    this wrapper is transparent to the run it is observing.
    """

    def __init__(self, inner) -> None:
        self.inner = inner
        self.index = -1
        self.decisions: List[Decision] = []
        self.event_ts_seen: List[pd.Timestamp] = []

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        self.index += 1
        orders = self.inner(ctx)
        if not orders:
            return orders
        orders = list(orders)
        for order in orders:
            self.decisions.append(
                Decision(index=self.index, known_ts=ctx.known_ts, side=order.side)
            )
            # Two-timestamp check, at the point where it can actually be
            # made: the order the strategy just built must be stamped with
            # the context's known_ts, not with anything else.
            assert order.known_ts == ctx.known_ts, (
                f"order known_ts {order.known_ts} != context known_ts {ctx.known_ts}"
            )
            assert ctx.known_ts == ctx.event.known_ts
            assert ctx.event.known_ts >= ctx.event.event_ts, (
                "event delivered with known_ts before event_ts — impossible causally"
            )
        return orders


class TapeStrategy:
    """Replays a fixed tape of decisions; contains no signal logic at all.

    That is the point: every counterfactual below differs from the live run
    ONLY in the tape, so any P&L difference is attributable to the signal's
    content or timing and to nothing else in the stack.
    """

    def __init__(
        self,
        asset: str,
        tape: Mapping[int, Side],
        *,
        size: float = SIZE,
        urgency: float = URGENCY,
    ) -> None:
        self.asset = asset
        self.tape = dict(tape)
        self.size = size
        self.urgency = urgency
        self.index = -1

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        self.index += 1
        side = self.tape.get(self.index)
        if side is None:
            return None
        return [
            Order(
                asset=self.asset,
                side=side,
                size=self.size,
                known_ts=ctx.known_ts,
                urgency=self.urgency,
            )
        ]


class TargetExposureTapeStrategy:
    """Replays a tape of *target exposures* rather than raw sides.

    Needed for the oracle counterfactual only: T-0002's own convention is
    fixed-size alternating orders, which (see the exposure finding in the
    smoke report) can only ever produce one signed exposure over a whole
    run. An oracle has to be able to hold both signs, so it states the
    exposure it wants and this wrapper sizes the order from the live
    portfolio — the same read-only ``ctx.portfolio`` access the Engine
    documents for sizing.
    """

    def __init__(
        self,
        asset: str,
        targets: Mapping[int, float],
        *,
        urgency: float = URGENCY,
    ) -> None:
        self.asset = asset
        self.targets = dict(targets)
        self.urgency = urgency
        self.index = -1

    def __call__(self, ctx: EventContext) -> Optional[Iterable[Order]]:
        self.index += 1
        target = self.targets.get(self.index)
        if target is None:
            return None
        current = ctx.portfolio.position(self.asset).qty
        delta = target - current
        if delta == 0:
            return None
        return [
            Order(
                asset=self.asset,
                side=Side.BUY if delta > 0 else Side.SELL,
                size=abs(delta),
                known_ts=ctx.known_ts,
                urgency=self.urgency,
            )
        ]


class ZeroCostModel:
    """The zero-cost counterfactual: (0 bps, 0 bps) for every trade.

    Used to separate gross P&L from cost, and — run against the same tape as
    the real cost model — to prove the cost model is actually being applied
    rather than quietly bypassed.
    """

    calls = 0

    def __call__(self, asset: str, size: float, urgency: float, tod: float):
        type(self).calls += 1
        return 0.0, 0.0


# --------------------------------------------------------------------------
# Tape transforms
# --------------------------------------------------------------------------


def tape_of(decisions: Sequence[Decision]) -> Mapping[int, Side]:
    return {d.index: d.side for d in decisions}


def invert_tape(tape: Mapping[int, Side]) -> Mapping[int, Side]:
    return {i: (Side.SELL if s is Side.BUY else Side.BUY) for i, s in tape.items()}


def shift_tape(
    decisions: Sequence[Decision],
    known_ts: np.ndarray,
    delta: pd.Timedelta,
) -> Mapping[int, Side]:
    """Act on each decision ``delta`` earlier (positive) or later (negative).

    A positive ``delta`` is deliberate lookahead: the order lands at the last
    event at or before ``decision_ts - delta``, so the strategy trades on
    information it does not yet have. Collisions (two decisions landing on
    the same event) keep the first; decisions that fall off the start of the
    stream are dropped.
    """
    out: dict[int, Side] = {}
    for d in decisions:
        target_ts = d.known_ts - delta
        idx = int(np.searchsorted(known_ts, np.datetime64(target_ts.value, "ns"), side="right")) - 1
        if idx < 0 or idx >= len(known_ts):
            continue
        out.setdefault(idx, d.side)
    return out


def event_reference_prices(events: Sequence[MarketEvent], asset: str) -> np.ndarray:
    """The Engine's own reference price after each event, as an array.

    Built by replaying ``arena.pricing.MidPriceTracker`` over the same
    stream, so it is the identical series the Engine marks positions with —
    not an independently-derived price that could disagree. NaN until the
    first price is known. Used ONLY to construct the deliberately-cheating
    oracle counterfactual, which is why looking forward in it is legitimate.
    """
    from arena.pricing import MidPriceTracker

    tracker = MidPriceTracker()
    out = np.full(len(events), np.nan)
    for i, e in enumerate(events):
        tracker.observe(e)
        p = tracker.price(asset)
        if p is not None:
            out[i] = p
    return out


def oracle_targets(
    decisions: Sequence[Decision],
    prices: np.ndarray,
    *,
    sign: float = 1.0,
) -> Mapping[int, float]:
    """Perfect-foresight exposure targets on the live run's own trade times.

    At decision *j* the target is the sign of the reference-price change
    between decision *j* and decision *j+1* — the answer, read from the
    future. ``sign=-1`` builds the anti-oracle (the exact mirror).
    """
    idx = [d.index for d in decisions]
    targets: dict[int, float] = {}
    for j in range(len(idx) - 1):
        p0, p1 = prices[idx[j]], prices[idx[j + 1]]
        if not np.isfinite(p0) or not np.isfinite(p1) or p1 == p0:
            continue
        targets[idx[j]] = sign * (1.0 if p1 > p0 else -1.0)
    if idx:
        targets[idx[-1]] = 0.0  # flatten at the end so the run closes out
    return targets


def run_targets(
    events: Sequence[MarketEvent],
    symbol: str,
    targets: Mapping[int, float],
    *,
    zero_cost: bool = False,
) -> RunResult:
    strategy = TargetExposureTapeStrategy(symbol, targets)
    engine = _engine(list(events), strategy, zero_cost=zero_cost, fill_model=None)
    return engine.run()


def interval_pnl(result: RunResult) -> np.ndarray:
    """Equity change between consecutive fills — one number per holding leg.

    The unit of independent-ish observation for a "is this P&L distinguishable
    from zero?" t-stat. It is not a claim of independence (overlapping
    microstructure is autocorrelated); it is the crudest honest error bar,
    and it is here because a headline P&L with no error bar is the thing
    that makes a rehearsal look like a result.

    The final mark is the end of the run, not the last fill, so the legs sum
    to the whole P&L from the first trade onward — an open position at the
    end is a leg like any other.
    """
    if result.trade_log.empty or result.equity_curve.empty:
        return np.array([])
    eq = result.equity_curve.set_index("known_ts")["equity"]
    eq = eq[~eq.index.duplicated(keep="last")]
    stamps = pd.DatetimeIndex(result.trade_log["known_ts"].unique())
    marks = eq.reindex(stamps, method="ffill").to_numpy(float)
    marks = np.append(marks, float(result.ending_equity))
    return np.diff(marks)


# --------------------------------------------------------------------------
# Runners
# --------------------------------------------------------------------------


def run_live(
    events: Sequence[MarketEvent],
    symbol: str,
    *,
    fill_model: Optional[FillModel] = None,
    zero_cost: bool = False,
) -> Tuple[RunResult, RecordingStrategy]:
    """One run of the REAL T-0002 strategy, taped as it goes."""
    strategy = RecordingStrategy(
        OrderFlowImbalanceStrategy(
            symbol, window=WINDOW, threshold=THRESHOLD, size=SIZE, urgency=URGENCY
        )
    )
    engine = _engine(list(events), strategy, zero_cost=zero_cost, fill_model=fill_model)
    return engine.run(), strategy


def run_tape(
    events: Sequence[MarketEvent],
    symbol: str,
    tape: Mapping[int, Side],
    *,
    fill_model: Optional[FillModel] = None,
    zero_cost: bool = False,
) -> RunResult:
    strategy = TapeStrategy(symbol, tape)
    engine = _engine(list(events), strategy, zero_cost=zero_cost, fill_model=fill_model)
    return engine.run()


def _engine(events, strategy, *, zero_cost: bool, fill_model) -> Engine:
    if zero_cost:
        return Engine(
            events,
            strategy,
            ZeroCostModel(),
            starting_cash=STARTING_CASH,
            fill_model=fill_model,
        )
    return make_production_engine(
        events, strategy, starting_cash=STARTING_CASH, fill_model=fill_model
    )


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Metrics:
    label: str
    n_events: int
    n_orders: int
    n_fills: int
    fill_rate: float
    pnl_usd: float
    total_notional: float
    turnover: float
    cost_usd: float
    mean_bps_expected: float
    max_abs_position: float
    min_position: float
    max_position: float
    n_position_flat: int
    equity_min: float
    equity_max: float
    max_drawdown_usd: float
    sharpe_1min_annualized: float
    first_ts: Optional[pd.Timestamp] = None
    last_ts: Optional[pd.Timestamp] = None
    extra: dict = field(default_factory=dict)

    def row(self) -> dict:
        d = {k: getattr(self, k) for k in self.__dataclass_fields__ if k != "extra"}
        d.update(self.extra)
        return d


def _position_series(trade_log: pd.DataFrame) -> pd.Series:
    if trade_log.empty:
        return pd.Series(dtype=float)
    signed = trade_log["size"] * trade_log["side"].map({"buy": 1.0, "sell": -1.0})
    return signed.cumsum()


def _sharpe_1min_annualized(equity: pd.DataFrame) -> float:
    """Sharpe of 1-minute equity returns, annualized at 525,600 min/yr.

    The fixture is ~3.4 days long, so this number is a plumbing readout, not
    a performance claim: no Sharpe over three days means anything, and the
    Gamemaker's DSR (SPEC §8) is what would have to judge it.
    """
    if equity.empty or len(equity) < 3:
        return float("nan")
    e = equity.set_index("known_ts")["equity"].resample("1min").last().dropna()
    r = e.pct_change().dropna()
    if len(r) < 3 or r.std() == 0:
        return float("nan")
    return float(r.mean() / r.std() * np.sqrt(525_600.0))


def run_metrics(label: str, result: RunResult, n_events: int) -> Metrics:
    tl = result.trade_log
    pos = _position_series(tl)
    eq = result.equity_curve
    running_max = eq["equity"].cummax() if not eq.empty else pd.Series(dtype=float)
    dd = (eq["equity"] - running_max) if not eq.empty else pd.Series(dtype=float)
    return Metrics(
        label=label,
        n_events=n_events,
        n_orders=result.submitted_orders,
        n_fills=len(tl),
        fill_rate=result.fill_rate,
        pnl_usd=result.ending_equity - result.starting_cash,
        total_notional=result.total_notional,
        turnover=result.turnover,
        cost_usd=float(tl["cost_usd"].sum()) if not tl.empty else 0.0,
        mean_bps_expected=float(tl["bps_expected"].mean()) if not tl.empty else 0.0,
        max_abs_position=float(pos.abs().max()) if not pos.empty else 0.0,
        min_position=float(pos.min()) if not pos.empty else 0.0,
        max_position=float(pos.max()) if not pos.empty else 0.0,
        n_position_flat=int((pos == 0).sum()) if not pos.empty else 0,
        equity_min=float(eq["equity"].min()) if not eq.empty else float("nan"),
        equity_max=float(eq["equity"].max()) if not eq.empty else float("nan"),
        max_drawdown_usd=float(dd.min()) if not dd.empty else 0.0,
        sharpe_1min_annualized=_sharpe_1min_annualized(eq),
        first_ts=eq["known_ts"].iloc[0] if not eq.empty else None,
        last_ts=eq["known_ts"].iloc[-1] if not eq.empty else None,
    )


def summarize(rows: Sequence[Metrics]) -> pd.DataFrame:
    return pd.DataFrame([m.row() for m in rows])


# --------------------------------------------------------------------------
# Recorder-gap accounting
# --------------------------------------------------------------------------

#: Any inter-event interval longer than this is treated as a recorder outage
#: rather than a quiet market. 5 minutes is well beyond the fixture's normal
#: inter-trade spacing on all three symbols and well inside its outages
#: (the largest is ~50.6h), so the classification is not delicate.
GAP_THRESHOLD = pd.Timedelta(minutes=5)


def event_gaps(events: Sequence[MarketEvent], threshold: pd.Timedelta = GAP_THRESHOLD):
    """(start, end) of every interval in which the recorder delivered nothing.

    The Engine has no notion of a data gap: it marks equity at whatever the
    next event is, so a position open across an outage is credited with the
    entire price move across it. That is not a tradeable P&L — nobody holds
    an unmonitored position through a data blackout, and no exit could have
    fired inside one — so any run over ``fixtures/real/`` has to know how
    much of its result came from those legs.
    """
    out = []
    for a, b in zip(events, events[1:]):
        if b.known_ts - a.known_ts > threshold:
            out.append((a.known_ts, b.known_ts))
    return out


def gap_attribution(result: RunResult, gaps: Sequence[Tuple[pd.Timestamp, pd.Timestamp]]):
    """Split a run's P&L into legs that cross a recorder gap and legs that don't.

    Returns ``(total, gap_pnl, clean_pnl, n_gap_legs, n_legs)``.
    """
    legs = interval_pnl(result)
    if legs.size == 0:
        return 0.0, 0.0, 0.0, 0, 0
    stamps = list(pd.DatetimeIndex(result.trade_log["known_ts"].unique()))
    edges = stamps + [result.equity_curve["known_ts"].iloc[-1]]
    flags = np.array(
        [
            any(edges[i] <= gs and ge <= edges[i + 1] for gs, ge in gaps)
            for i in range(len(legs))
        ]
    )
    return (
        float(legs.sum()),
        float(legs[flags].sum()),
        float(legs[~flags].sum()),
        int(flags.sum()),
        int(len(legs)),
    )


def recorded_coverage(
    events: Sequence[MarketEvent], threshold: pd.Timedelta = GAP_THRESHOLD
) -> Tuple[pd.Timedelta, pd.Timedelta]:
    """(actually-recorded time, wall-clock span) for a stream."""
    span = events[-1].known_ts - events[0].known_ts
    lost = sum(
        (b.known_ts - a.known_ts for a, b in zip(events, events[1:])
         if b.known_ts - a.known_ts > threshold),
        pd.Timedelta(0),
    )
    return span - lost, span


# --------------------------------------------------------------------------
# Independent (non-Arena) recomputation of the signal — the two-timestamp proof
# --------------------------------------------------------------------------


def recompute_decisions_from_frame(
    trades_df: pd.DataFrame,
    *,
    window: int = WINDOW,
    threshold: float = THRESHOLD,
) -> List[Tuple[pd.Timestamp, Side]]:
    """Re-derive T-0002's decisions from the raw frame, known_ts-ordered only.

    Deliberately written against the *dataframe* rather than the event
    stream, using nothing but rows ordered by ``known_ts`` — no ``event_ts``
    anywhere. If this reproduces the engine run's orders exactly (timestamps
    and sides), then every feature the strategy computed inside the engine
    was a function of known_ts-ordered history and nothing else.
    """
    df = trades_df.sort_values([S.KNOWN_TS, S.EVENT_TS], kind="mergesort")
    signed = np.where(df[S.SIDE].to_numpy() == "buy", 1.0, -1.0) * df[S.SIZE].to_numpy(float)
    ts = df[S.KNOWN_TS].to_numpy()

    out: List[Tuple[pd.Timestamp, Side]] = []
    held: Optional[Side] = None
    for i in range(window - 1, len(signed)):
        w = signed[i - window + 1 : i + 1]
        gross = np.abs(w).sum()
        if gross == 0:
            continue
        ofi = w.sum() / gross
        if ofi > threshold:
            desired = Side.BUY
        elif ofi < -threshold:
            desired = Side.SELL
        else:
            continue
        if desired == held:
            continue
        held = desired
        out.append((pd.Timestamp(ts[i]), desired))
    return out
