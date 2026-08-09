"""The acceptance test: a planted deteriorating strategy, end to end.

The charter's bar: *"a planted deteriorating strategy must generate a shadow
record that supports (not triggers) ``shadow_refuted``."* Both halves matter,
and the second is the one worth attacking — a package that killed the tribute
here would have failed, not passed.

**What is planted, and what is not.** The strategy is
``arena.strategies.MomentumStrategy``, imported unmodified from the shared
package the Arena scores (CLAUDE.md: one strategy package, no reimplementation).
Nothing about it is rigged. What is planted is the *market*: twelve days in
which a clean trend gives way to a whipsaw. Momentum earns in the first regime
and, in the second, does the only thing it can do — flip on every reversal and
pay the round-trip cost each time. That is what a deteriorating edge looks like
from the inside, and it is why the loss here is *mechanical* rather than
assumed: every dollar of it is a spread crossed and a fee paid through the real
paper adapter, at prices from a schema-valid book.

**Nothing in the path is a stub.** Real ``PreTradeGate`` over a real mandate
and risk file, real ``PaperExecutionAdapter``, real ``costs.taker`` book walk,
real append-only hash-chained journal. The only synthetic thing is the data,
which is the charter's instruction.

The test would fail if the package quietly did any of: read the strategy's
backtest instead of its shadow days; treat the gate-denied or unmarked days as
flat; apply the exit; or produce a proposal without evidence attached.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from arena.strategies import MomentumStrategy
from bench.clock import EventClock
from bench.exit import RECOMMEND_EXIT, SHADOW_REFUTED, ConditionalExplanation, review_bench
from bench.journal import ShadowJournal
from bench.performance import shadow_performance
from bench.report import render_review
from bench.shadow import MarketablePricing, ShadowRunner
from execution.books import RecordedBookSource
from execution.paper import PaperExecutionAdapter
from execution.positions import PositionBook
from lifecycle.predicates import RevivalPredicate
from lifecycle.states import STATUSES
from village.gate import PreTradeGate
from village.killswitch import KillSwitch
from village.ledger import AuditLedger

from tests.bench.conftest import (
    INSTRUMENT,
    POD,
    TICK,
    TRIBUTE,
    VALID_MANDATE,
    VALID_RISK_LIMITS,
    a_policy,
    book_frame,
    daily_timestamps,
    events_from,
    flat_fee,
    write_yaml,
)

DAYS = 12
TICKS_PER_DAY = 8
HEALTHY_DAYS = 4

#: Where the trend ends and the whipsaw oscillates: the last trending mid, so
#: the regime change is a change in *character*, not a price gap the strategy
#: could be said to have been ambushed by.
BASE = 50_000.0 + (HEALTHY_DAYS * TICKS_PER_DAY - 1) * 40.0

#: The whipsaw amplitude drifts day by day so no two deteriorating days are
#: identical — a perfectly periodic path gives a zero-variance tail and a
#: Sharpe that is an artefact of the fixture rather than of the strategy.
#: It stays well inside the pricing cap on purpose: an order that goes UNFILLED
#: because the market ran away from a stale touch is a fill-model artefact, and
#: this test is about a strategy paying costs, not about one that could not
#: trade. The whole loss therefore comes from crossing the 100-wide spread and
#: paying the fee, which is what a dead edge looks like.
def _amplitude(day: int) -> float:
    return 20.0 + 2.0 * (day - HEALTHY_DAYS)


def deteriorating_mids():
    """Four days of clean trend, then eight of whipsaw around the same level."""
    mids = []
    for day in range(DAYS):
        for tick in range(TICKS_PER_DAY):
            if day < HEALTHY_DAYS:
                mids.append(50_000.0 + (day * TICKS_PER_DAY + tick) * 40.0)
            else:
                swing = _amplitude(day)
                mids.append(BASE + (swing if tick % 2 == 0 else -swing))
    return mids


@pytest.fixture
def shadow_stack(tmp_path):
    """The whole production path over twelve synthetic days."""
    write_yaml(tmp_path / "mandate.yaml", VALID_MANDATE)
    write_yaml(tmp_path / "risk.yaml", VALID_RISK_LIMITS)

    stamps = daily_timestamps(DAYS, TICKS_PER_DAY)
    frame = book_frame(deteriorating_mids(), timestamps=stamps)

    clock = EventClock(stamps[0] - TICK)
    positions = PositionBook(POD)
    ledger = AuditLedger(tmp_path / "audit.jsonl")
    gate = PreTradeGate(
        mandate_path=tmp_path / "mandate.yaml",
        risk_limits_path=tmp_path / "risk.yaml",
        kill_switch=KillSwitch(tmp_path / "HALT_TRADING"),
        ledger=ledger,
        positions=positions,
        clock=clock,
    )
    adapter = PaperExecutionAdapter(
        gate,
        RecordedBookSource({INSTRUMENT: frame}, validate=False),
        positions,
        ledger,
        fee_model=flat_fee(5.0),
        clock=clock,
    )
    journal = ShadowJournal(tmp_path / "shadow.jsonl")
    runner = ShadowRunner(
        tribute_id=TRIBUTE,
        # The shared strategy, imported not rewritten.
        strategy=MomentumStrategy(INSTRUMENT, window=4, size=1.0),
        adapter=adapter,
        position_book=positions,
        journal=journal,
        pricing=MarketablePricing(slippage_cap_bps=25.0),
        clock=clock,
    )

    runner.run(events_from(frame))
    runner.finalize()
    return {
        "journal": journal,
        "ledger": ledger,
        "adapter": adapter,
        "runner": runner,
        "days": journal.days(TRIBUTE),
    }


# ------------------------------------------------------- the record itself


def test_the_bench_produced_a_daily_record_for_every_day(shadow_stack):
    """SPEC §18 Phase 6 acceptance, verbatim: 'Bench pod produces daily shadow
    P&L'."""
    days = shadow_stack["days"]

    assert len(days) == DAYS
    assert [day.date for day in days] == sorted(day.date for day in days)
    assert all(day.tribute_id == TRIBUTE for day in days)
    assert shadow_stack["journal"].verify().ok


def test_the_record_is_whole(shadow_stack):
    performance = shadow_performance(shadow_stack["days"])

    assert performance.complete
    assert performance.missing_days == 0
    assert performance.unmarked_days == 0


def test_every_fill_went_through_the_gate_and_none_was_denied(shadow_stack):
    """The mandate and the limits were permissive, so the strategy's own
    behaviour is what the record measures — not the gate's. A denial here would
    make the whole test measure the fixture."""
    performance = shadow_performance(shadow_stack["days"])

    assert performance.gate_denials == 0
    assert performance.orders_unpriceable == 0
    assert performance.blocked_rate == pytest.approx(0.0)
    assert performance.orders_filled > 40


def test_the_strategy_earned_before_it_deteriorated(shadow_stack):
    """Without this the test would prove nothing: a strategy that lost money
    from day one is not a *deteriorating* one, and a package that flagged it
    would not have detected anything."""
    days = shadow_stack["days"]
    healthy = sum(day.net_pnl for day in days[:HEALTHY_DAYS])

    assert healthy > 0


def test_the_deterioration_is_in_the_record_not_in_the_assertion(shadow_stack):
    days = shadow_stack["days"]
    healthy = sum(day.net_pnl for day in days[:HEALTHY_DAYS])
    deteriorated = sum(day.net_pnl for day in days[HEALTHY_DAYS:])

    assert deteriorated < 0
    assert deteriorated < -abs(healthy)  # the second regime more than gave it all back
    assert all(day.net_pnl < 0 for day in days[HEALTHY_DAYS + 1 :])


def test_the_losses_are_mechanical_costs_not_an_assumed_number(shadow_stack):
    """Every dollar lost in the whipsaw is a spread crossed and a fee paid
    through the real adapter. Fees alone do not explain it — the round-trip
    spread does the rest — and both are on the record."""
    performance = shadow_performance(shadow_stack["days"])

    assert performance.cumulative_fees > 0
    assert performance.cumulative_net_pnl < -performance.cumulative_fees
    assert performance.traded_days == performance.fee_modelled_traded_days


def test_the_accounting_closes_over_the_whole_record(shadow_stack):
    days = shadow_stack["days"]
    final_unrealized = days[-1].unrealized_close

    assert sum(day.net_pnl for day in days) == pytest.approx(
        sum(day.realized_pnl for day in days) + final_unrealized
    )


# ------------------------------------------------- what the record supports


def test_the_record_supports_shadow_refuted(shadow_stack):
    """The charter's bar. 'Supports' means: an operator's stated policy, read
    against this record, produces an evidenced Graveyard proposal with cause
    ``shadow_refuted``."""
    performance = shadow_performance(shadow_stack["days"])
    policy = a_policy(min_shadow_days=10, net_pnl_ceiling=-1_000.0, repromotion_net_pnl_floor=0.0)

    review = review_bench(performance, policy, reviewed_on="2026-08-16")

    assert review.recommendation == RECOMMEND_EXIT
    assert review.proposal.to_status == "graveyard"
    assert review.proposal.cause == SHADOW_REFUTED
    assert review.proposal.performance is performance


def test_it_supports_and_does_not_trigger(shadow_stack):
    """The other half of the charter's sentence, and the one that would be easy
    to fail silently. Nothing moved: no status, no capital, no manifest — and
    the proposal says so on its own record."""
    performance = shadow_performance(shadow_stack["days"])
    review = review_bench(performance, a_policy(min_shadow_days=10), reviewed_on="2026-08-16")

    assert review.action_taken.startswith("none")
    assert review.proposal.requires_human_decision is True
    assert review.proposal.as_record()["applied"] is False
    # The tribute's status is not this package's to hold, and it holds none.
    assert not any(hasattr(review.proposal, name) for name in ("status", "applied", "apply"))
    assert "bench" == review.proposal.from_status
    assert review.proposal.to_status in STATUSES


def test_the_same_record_becomes_a_cryo_proposal_when_somebody_states_a_condition(
    shadow_stack,
):
    """The evidence does not change. A human writing down what would make the
    tribute worth running again does — and that, not a P&L threshold, is what
    SPEC §9 uses to separate conditional death from permanent death."""
    performance = shadow_performance(shadow_stack["days"])
    explanation = ConditionalExplanation(
        reason="costs_exceed_edge",
        predicates=(RevivalPredicate(metric="taker_fee_bps", op="<=", value=2.0),),
        stated_by="operator",
        note="the whipsaw regime is survivable at a lower fee tier",
    )

    review = review_bench(
        performance, a_policy(min_shadow_days=10), reviewed_on="2026-08-16", explanation=explanation
    )

    assert review.proposal.to_status == "cryo"
    assert review.proposal.cause == "costs_exceed_edge"
    record = review.proposal.to_cryo_record(approved_by="operator", frozen="2026-08-16")
    assert record.predicates == explanation.predicates


def test_a_stricter_policy_would_not_have_acted_on_this_record(shadow_stack):
    """The verdict belongs to the operator's numbers, not to the package. Same
    record, a policy that wants a bigger loss before acting, no proposal."""
    performance = shadow_performance(shadow_stack["days"])

    review = review_bench(
        performance,
        a_policy(min_shadow_days=10, net_pnl_ceiling=-1_000_000.0, repromotion_net_pnl_floor=0.0),
        reviewed_on="2026-08-16",
    )

    assert review.proposal is None


def test_the_memo_an_operator_would_read_carries_the_case_and_the_caveats(shadow_stack):
    performance = shadow_performance(shadow_stack["days"])
    review = review_bench(performance, a_policy(min_shadow_days=10), reviewed_on="2026-08-16")

    memo = render_review(review, shadow_stack["days"])

    assert "EXIT PROPOSED" in memo
    assert "shadow_refuted" in memo
    assert "still benched" in memo
    assert "UNANNUALISED, n=12" in memo
    for day in shadow_stack["days"]:
        assert day.date in memo


def test_the_proposal_can_be_filed_into_the_same_chain_as_its_evidence(shadow_stack):
    journal = shadow_stack["journal"]
    performance = shadow_performance(shadow_stack["days"])
    review = review_bench(performance, a_policy(min_shadow_days=10), reviewed_on="2026-08-16")

    entry = journal.record_proposal(review.proposal)

    assert entry.seq == DAYS  # after all twelve days, before anything later
    assert journal.verify().ok
    assert journal.proposals(TRIBUTE)[0]["cause"] == SHADOW_REFUTED
