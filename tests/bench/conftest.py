"""Shared fixtures for the Bench tests.

Same discipline as ``tests/execution/conftest.py``: the default fixtures build a
shadow stack whose every input is valid and permissive, so each test breaks
exactly one thing and the outcome can only be attributed to that thing.

Everything is synthetic and everything goes through the production path. In
particular the synthetic book is not a second simulator: ``synthetic_book_frame``
builds a ``BOOK_SCHEMA``-valid frame and the same frame feeds BOTH the event
stream the strategy sees (via ``arena.events.build_event_stream``) and the
``RecordedBookSource`` the adapter walks. One source of truth for "what the
market was", read by the two halves of the system exactly as it would be in
production.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import yaml

from arena.events import build_event_stream
from arena.orders import Order, Side
from bench.clock import EventClock
from bench.journal import ShadowJournal
from bench.shadow import MarketablePricing, ShadowRunner
from cornucopia.recorder import schemas as S
from execution.books import RecordedBookSource, synthetic_book_frame
from execution.paper import PaperExecutionAdapter
from execution.positions import PositionBook
from village.gate import PreTradeGate
from village.killswitch import KillSwitch
from village.ledger import AuditLedger

TRIBUTE = "T-0002-order-flow-imbalance"
POD = "bench-shadow"
INSTRUMENT = "BTC-USD-PERP"
OTHER = "ETH-USD-PERP"

#: Day 1 of every fixture window. Ticks land inside the day, so a day boundary
#: is crossed only where a test asks for one.
DAY_ONE = datetime(2026, 8, 3, 9, 0, 0, tzinfo=timezone.utc)

#: One tick every ten minutes: far enough apart that the gate's staleness check
#: is meaningful, close enough that a day holds several.
TICK = timedelta(minutes=10)

MID = 50_000.0
HALF_SPREAD = 50.0  # 20 bps round trip on a 50k asset — a real crypto perp spread

VALID_MANDATE = {
    "pod_id": POD,
    "instruments": [INSTRUMENT, OTHER],
    "max_order_size": 5.0,
    "max_order_notional": 400_000.0,
    "max_position": 10.0,
    "max_gross_notional": 900_000.0,
    "max_net_notional": 900_000.0,
    "max_daily_loss": 50_000.0,
}

VALID_RISK_LIMITS = {
    "max_order_notional": 500_000.0,
    "max_position_notional": 900_000.0,
    "max_gross_notional": 1_000_000.0,
    "max_net_notional": 1_000_000.0,
    "max_daily_loss": 100_000.0,
    # Generous because the fixture clock is the event clock: an order decided at
    # a tick is judged at that same tick, so the age under test is ~0 unless a
    # test deliberately makes it otherwise.
    "max_snapshot_age_seconds": 3_600.0,
}


# ------------------------------------------------------------- synthetic data


def book_frame(
    mids,
    *,
    instrument: str = INSTRUMENT,
    start: datetime = DAY_ONE,
    step: timedelta = TICK,
    half_spread: float = HALF_SPREAD,
    size: float = 5.0,
    levels: int = 2,
    tick_size: float = 1.0,
    timestamps=None,
) -> pd.DataFrame:
    """A multi-tick ``BOOK_SCHEMA`` frame from a sequence of mid prices.

    Each tick is a full snapshot, which is how ``costs.book.book_state``
    reconstructs it: a snapshot batch replaces the book wholesale, so tick *i*
    is the book as of its own ``known_ts`` and nothing leaks between ticks.
    """
    stamps = list(timestamps) if timestamps is not None else [start + i * step for i in range(len(mids))]
    if len(stamps) != len(mids):
        raise AssertionError("timestamps and mids must be the same length")
    frames = []
    for known_ts, mid in zip(stamps, mids):
        frames.append(
            synthetic_book_frame(
                instrument,
                bids=[(mid - half_spread - j * tick_size, size) for j in range(levels)],
                asks=[(mid + half_spread + j * tick_size, size) for j in range(levels)],
                known_ts=known_ts,
            )
        )
    return pd.concat(frames, ignore_index=True)


def events_from(frame: pd.DataFrame):
    return build_event_stream({S.CHANNEL_BOOK: frame})


def flat_mids(count: int, mid: float = MID):
    return [mid] * count


def daily_timestamps(days: int, ticks_per_day: int, *, start: datetime = DAY_ONE, step=TICK):
    """``days * ticks_per_day`` timestamps, ``ticks_per_day`` inside each UTC day."""
    return [
        start + timedelta(days=day) + i * step
        for day in range(days)
        for i in range(ticks_per_day)
    ]


# ---------------------------------------------------------------- the stack


def write_yaml(path, payload) -> None:
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")


@pytest.fixture
def mandate_path(tmp_path):
    path = tmp_path / "mandate.yaml"
    write_yaml(path, VALID_MANDATE)
    return path


@pytest.fixture
def risk_path(tmp_path):
    path = tmp_path / "risk.yaml"
    write_yaml(path, VALID_RISK_LIMITS)
    return path


@pytest.fixture
def kill_switch_path(tmp_path):
    """A path that does NOT exist — the switch is clear until a test touches it."""
    return tmp_path / "HALT_TRADING"


@pytest.fixture
def ledger_path(tmp_path):
    return tmp_path / "audit" / "bench.jsonl"


@pytest.fixture
def ledger(ledger_path):
    return AuditLedger(ledger_path)


@pytest.fixture
def journal_path(tmp_path):
    return tmp_path / "audit" / "shadow.jsonl"


@pytest.fixture
def journal(journal_path):
    return ShadowJournal(journal_path)


@pytest.fixture
def clock():
    return EventClock(DAY_ONE - TICK)


@pytest.fixture
def position_book():
    return PositionBook(POD)


@pytest.fixture
def frame():
    """Twelve flat ticks inside one UTC day — a market that does nothing."""
    return book_frame(flat_mids(12))


@pytest.fixture
def book(frame):
    return RecordedBookSource({INSTRUMENT: frame}, validate=False)


@pytest.fixture
def gate(mandate_path, risk_path, kill_switch_path, ledger, position_book, clock):
    return PreTradeGate(
        mandate_path=mandate_path,
        risk_limits_path=risk_path,
        kill_switch=KillSwitch(kill_switch_path),
        ledger=ledger,
        positions=position_book,
        clock=clock,
    )


@pytest.fixture
def adapter_factory(gate, book, position_book, ledger, clock):
    def build(*, book_override=None, fee_model=None, gate_override=None):
        return PaperExecutionAdapter(
            gate_override or gate,
            book if book_override is None else book_override,
            position_book,
            ledger,
            fee_model=fee_model,
            clock=clock,
        )

    return build


@pytest.fixture
def adapter(adapter_factory):
    return adapter_factory()


@pytest.fixture
def pricing():
    """25 bps of permitted concession — enough to walk past the touch level."""
    return MarketablePricing(slippage_cap_bps=25.0)


@pytest.fixture
def runner_factory(adapter, position_book, journal, pricing, clock):
    def build(strategy, *, tribute_id=TRIBUTE, adapter_override=None, pricing_override=None):
        return ShadowRunner(
            tribute_id=tribute_id,
            strategy=strategy,
            adapter=adapter_override or adapter,
            position_book=position_book,
            journal=journal,
            pricing=pricing_override or pricing,
            clock=clock,
        )

    return build


# -------------------------------------------------------------- test doubles


class ScriptedStrategy:
    """Emits a pre-set order on nominated event indices, and nothing otherwise.

    A test double, not a strategy: it exists so a test can place exactly one
    order at exactly one point in the stream and attribute the result to it.
    The strategies that matter — the ones the acceptance test drives — are the
    real, shared ``arena.strategies`` ones.
    """

    def __init__(self, script):
        self.script = dict(script)
        self.calls = 0
        self.contexts = []

    def __call__(self, ctx):
        index = self.calls
        self.calls += 1
        self.contexts.append(ctx)
        spec = self.script.get(index)
        if spec is None:
            return None
        return [_order_from(spec, ctx)]


def _order_from(spec, ctx):
    if isinstance(spec, Order):
        return spec
    kwargs = dict(spec)
    known_ts = kwargs.pop("known_ts", ctx.known_ts)
    return Order(
        asset=kwargs.pop("asset", INSTRUMENT),
        side=Side(kwargs.pop("side", "buy")),
        size=kwargs.pop("size", 1.0),
        known_ts=known_ts,
        **kwargs,
    )


class AlwaysBuy:
    """One buy order on every event. Used where order VOLUME is the point."""

    def __init__(self, *, asset=INSTRUMENT, size=1.0):
        self.asset = asset
        self.size = size

    def __call__(self, ctx):
        return [Order(asset=self.asset, side=Side.BUY, size=self.size, known_ts=ctx.known_ts)]


def make_day(
    date: str,
    *,
    tribute_id: str = TRIBUTE,
    pod_id: str = POD,
    realized_pnl: float = 0.0,
    fees: float = 0.0,
    unrealized_open: float = 0.0,
    unrealized_close: float = 0.0,
    orders_offered: int = 1,
    orders_unpriceable: int = 0,
    orders_filled: int = 1,
    orders_unfilled: int = 0,
    orders_rejected: int = 0,
    gate_denials: int = 0,
    positions=(),
    marks=(),
    unmarked_instruments=(),
    fees_modelled: bool = True,
    events_observed: int = 4,
    filled_quantity: float = 1.0,
    filled_notional: float = 50_000.0,
    venue: str = "paper",
    reject_codes=(),
    gate_codes=(),
):
    """A valid :class:`~bench.records.ShadowDay` with one thing changed per test.

    Defaults describe an ordinary day: one order offered, one filled, flat P&L,
    nothing held. ``orders_offered``/``orders_submitted`` are kept consistent by
    construction so a test that does not care about order accounting cannot
    accidentally trip the record's own consistency checks.
    """
    from bench.records import MARKS_FROM_EVENT_STREAM, ShadowDay

    submitted = orders_filled + orders_unfilled + orders_rejected
    offered = max(orders_offered, submitted + orders_unpriceable)
    return ShadowDay(
        tribute_id=tribute_id,
        pod_id=pod_id,
        date=date,
        venue=venue,
        first_known_ts=f"{date}T09:00:00+00:00",
        last_known_ts=f"{date}T21:00:00+00:00",
        events_observed=events_observed,
        orders_offered=offered,
        orders_unpriceable=orders_unpriceable,
        orders_submitted=submitted,
        orders_filled=orders_filled,
        orders_unfilled=orders_unfilled,
        orders_rejected=orders_rejected,
        gate_denials=gate_denials,
        reject_codes=tuple(reject_codes),
        gate_codes=tuple(gate_codes),
        filled_quantity=filled_quantity,
        filled_notional=filled_notional,
        realized_pnl=realized_pnl,
        fees=fees,
        fees_modelled=fees_modelled,
        unrealized_open=unrealized_open,
        unrealized_close=unrealized_close,
        positions=tuple(positions),
        marks=tuple(marks),
        marks_source=MARKS_FROM_EVENT_STREAM,
        unmarked_instruments=tuple(unmarked_instruments),
    )


def losing_days(count: int, *, per_day: float = -100.0, start_day: int = 3, **kwargs):
    """``count`` consecutive days each losing ``per_day``, starting 2026-08-<start_day>."""
    from datetime import date as _date

    first = _date(2026, 8, start_day)
    return [
        make_day((first + timedelta(days=index)).isoformat(), realized_pnl=per_day, **kwargs)
        for index in range(count)
    ]


def a_policy(**overrides):
    """An ExitPolicy with every field stated. Tests override one at a time.

    Deliberately a function in the tests rather than a constant in the package:
    ``bench.exit`` ships no default policy (D-098), and a fixture that looked
    like one would be the first step towards the package acquiring it.
    """
    from bench.exit import ExitPolicy

    fields = dict(
        min_shadow_days=5,
        net_pnl_ceiling=-500.0,
        repromotion_net_pnl_floor=500.0,
        max_blocked_rate=0.2,
        max_missing_days=0,
        require_complete_marks=True,
        set_by="operator (test fixture)",
        set_on="2026-08-09",
        note="synthetic thresholds for tests only — not a calibrated policy",
    )
    fields.update(overrides)
    return ExitPolicy(**fields)


def flat_fee(rate_bps: float = 5.0):
    """A taker fee model in the shape ``execution.paper`` expects."""

    def fee(instrument, side, quantity, price):
        return abs(quantity * price) * rate_bps / 1e4

    return fee
