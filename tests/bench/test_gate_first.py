"""Every shadow order goes through the village gate, and a denial is final.

The charter's phrase is "every order still through the village gate". That is
not a property of ``bench/`` — the gate-first ordering lives in
``execution.paper`` and is enforced there. What IS this package's property is
that there is **no other path**: the runner has one way to reach the market and
it is ``PaperExecutionAdapter.submit``, so anything the gate refuses simply
does not happen, and the shadow record says so instead of quietly showing a
flat day.

Both halves are tested here:

* the market is never *consulted* for an order the gate denied (tripwire book);
* a record built while the gate was denying everything is recognisable as such,
  because that record measures the environment rather than the tribute.
"""
from __future__ import annotations

import pytest

from bench.exit import RECOMMEND_INSUFFICIENT, review_bench
from bench.performance import shadow_performance

from tests.bench.conftest import (
    INSTRUMENT,
    OTHER,
    TRIBUTE,
    VALID_MANDATE,
    AlwaysBuy,
    ScriptedStrategy,
    a_policy,
    book_frame,
    daily_timestamps,
    events_from,
    flat_mids,
    write_yaml,
)

FIRST_PRICEABLE = 4


class TripwireBookSource:
    """Records every touch and refuses to be walked.

    Marks and walks are recorded separately, and only the second is a safety
    property. Marking is read-only valuation the gate's exposure checks need in
    order to be computable at all, and it necessarily happens before the gate;
    walking is *working the order*. Conflating them would make this test assert
    something the design does not claim.
    """

    def __init__(self, mid_price: float = 50_000.0) -> None:
        self.touched = []
        self._mid_price = mid_price

    @property
    def walks(self):
        return [name for kind, name in self.touched if kind == "fill"]

    def mid(self, instrument, asof):
        self.touched.append(("mid", instrument))
        return self._mid_price

    def marketable_fill(self, instrument, side, size, asof, limit_price=None):
        self.touched.append(("fill", instrument))
        raise AssertionError("the book was walked — the gate should have stopped this")


def test_a_denied_order_never_reaches_the_market(
    runner_factory, adapter_factory, frame, kill_switch_path
):
    """Not "the fill was discarded" — the walk never happens. Proven by the
    market being unreachable rather than by counting fills afterwards."""
    kill_switch_path.write_text("halted for the test", encoding="utf-8")
    tripwire = TripwireBookSource()
    runner = runner_factory(AlwaysBuy(), adapter_override=adapter_factory(book_override=tripwire))

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert day.orders_submitted > 0
    assert day.gate_denials == day.orders_submitted
    assert tripwire.walks == []


def test_the_kill_switch_stops_the_bench_like_it_stops_everything_else(
    runner_factory, frame, kill_switch_path, adapter
):
    kill_switch_path.write_text("halt", encoding="utf-8")
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert dict(day.gate_codes) == {"kill_switch_engaged": day.gate_denials}
    assert adapter.fills() == ()
    assert adapter.positions() == {}


def test_an_instrument_outside_the_mandate_is_denied_not_traded(
    runner_factory, adapter, mandate_path, frame
):
    narrowed = dict(VALID_MANDATE, instruments=[OTHER])
    write_yaml(mandate_path, narrowed)
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert dict(day.gate_codes) == {"instrument_not_in_mandate": day.gate_denials}
    assert adapter.fills() == ()


def test_a_denied_order_moves_no_position_and_no_pnl(
    runner_factory, adapter, kill_switch_path, frame
):
    kill_switch_path.write_text("halt", encoding="utf-8")
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert day.positions == ()
    assert day.realized_pnl == 0.0
    assert day.net_pnl == 0.0
    assert day.filled_quantity == 0.0


def test_a_record_built_while_the_gate_denied_everything_is_not_evidence(
    runner_factory, journal, kill_switch_path
):
    """The whole reason denials are counted. A halted week produces a shadow
    record full of zeros; without the denial count it is indistinguishable from
    a week the strategy declined to trade, and a tribute could be killed for the
    operator's own kill switch."""
    kill_switch_path.write_text("halt", encoding="utf-8")
    frame = book_frame(flat_mids(24), timestamps=daily_timestamps(6, 4))
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))
    runner.finalize()

    performance = shadow_performance(journal.days(TRIBUTE))
    assert performance.days == 6
    assert performance.cumulative_net_pnl == pytest.approx(0.0)
    assert performance.blocked_rate == pytest.approx(1.0)

    review = review_bench(performance, a_policy(net_pnl_ceiling=-0.5), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_INSUFFICIENT
    assert review.proposal is None
    assert any("never reached the market" in finding for finding in review.findings)


def test_the_gate_records_every_shadow_decision_in_the_audit_ledger(
    runner_factory, frame, ledger, kill_switch_path
):
    """D-030 primitive 4 applies to shadow orders too: a denial that was not
    written down is a denial nobody can audit."""
    kill_switch_path.write_text("halt", encoding="utf-8")
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))

    decisions = [r for r in ledger.read_records() if "checks" in r or r.get("kind") is None]
    assert decisions, "the gate wrote no decision record"
    assert ledger.verify().ok
