"""The daily record: what it refuses, and what it round-trips.

Everything downstream — the journal, every statistic, every exit proposal —
reads these. A record that can be constructed inconsistently is a record that
can put a wrong number in a memo that kills a strategy, so the consistency
checks are tested for *biting*, not just for existing.
"""
from __future__ import annotations

import math

import pytest

from bench.errors import ShadowRecordError
from bench.records import SHADOW_DAY_KIND, ShadowDay, as_pairs, sort_days

from tests.bench.conftest import INSTRUMENT, OTHER, make_day


def test_net_pnl_is_realized_plus_the_change_in_unrealized():
    day = make_day("2026-08-03", realized_pnl=120.0, unrealized_open=50.0, unrealized_close=80.0)

    assert day.unrealized_change == pytest.approx(30.0)
    assert day.net_pnl == pytest.approx(150.0)


def test_fees_are_not_subtracted_twice():
    """``realized_pnl`` arrives already net of fees from the position book. If
    ``net_pnl`` subtracted them again the record would understate every day it
    traded — and understating is not 'conservative' when the number decides
    whether a tribute is killed."""
    day = make_day("2026-08-03", realized_pnl=-25.0, fees=25.0)

    assert day.net_pnl == pytest.approx(-25.0)


def test_a_day_that_could_not_value_a_holding_is_not_a_flat_day():
    day = make_day(
        "2026-08-03",
        positions=((INSTRUMENT, 1.0),),
        marks=(),
        unmarked_instruments=(INSTRUMENT,),
    )

    assert day.mark_complete is False
    assert day.net_pnl == pytest.approx(0.0)  # the number exists...
    assert day.unmarked_instruments == (INSTRUMENT,)  # ...and so does the reason not to use it


def test_a_fully_marked_day_is_complete():
    day = make_day("2026-08-03", positions=((INSTRUMENT, 1.0),), marks=((INSTRUMENT, 50_000.0),))

    assert day.mark_complete is True


def test_unmarked_instruments_must_match_the_positions_that_have_no_mark():
    """The flag is derived from the data elsewhere; here it is checked against
    it. A record claiming completeness while holding an unpriced position is
    the one shape of lie this field exists to prevent."""
    with pytest.raises(ShadowRecordError, match="unmarked_instruments must be exactly"):
        make_day(
            "2026-08-03",
            positions=((INSTRUMENT, 1.0),),
            marks=(),
            unmarked_instruments=(),
        )


def test_a_flat_position_needs_no_mark():
    day = make_day("2026-08-03", positions=((INSTRUMENT, 0.0),), marks=())

    assert day.mark_complete is True


@pytest.mark.parametrize(
    "kwargs,message",
    [
        pytest.param(
            {"orders_offered": 9, "orders_filled": 1, "orders_unpriceable": 0},
            "order accounting does not close",
            id="offered_does_not_match",
        ),
        pytest.param({"fees": -1.0}, "fees must be >= 0", id="rebate"),
        pytest.param({"realized_pnl": float("nan")}, "must be a finite number", id="nan_pnl"),
        pytest.param({"realized_pnl": float("inf")}, "must be a finite number", id="inf_pnl"),
        pytest.param({"orders_filled": -1}, "non-negative integer", id="negative_count"),
    ],
)
def test_a_record_that_does_not_add_up_is_refused(kwargs, message):
    with pytest.raises(ShadowRecordError, match=message):
        make_day("2026-08-03", **kwargs)


def test_a_denial_that_is_not_a_rejection_is_refused():
    with pytest.raises(ShadowRecordError, match="exceeds orders_rejected"):
        make_day("2026-08-03", orders_filled=0, orders_rejected=1, gate_denials=2)


def test_the_date_must_be_a_date():
    with pytest.raises(ShadowRecordError, match="ISO date"):
        make_day("last tuesday")


def test_the_record_round_trips_through_json_shape():
    day = make_day(
        "2026-08-03",
        realized_pnl=-40.0,
        fees=12.5,
        unrealized_open=10.0,
        unrealized_close=-5.0,
        positions=((INSTRUMENT, -2.0), (OTHER, 3.0)),
        marks=((INSTRUMENT, 50_100.0), (OTHER, 3_000.0)),
        reject_codes=(("gate_denied", 2),),
        gate_codes=(("gross_limit_exceeded", 2),),
        orders_filled=1,
        orders_rejected=2,
        gate_denials=2,
    )

    record = day.as_record()
    assert record["kind"] == SHADOW_DAY_KIND
    assert ShadowDay.from_record(record) == day


def test_a_record_whose_stored_pnl_was_edited_is_refused_on_read():
    """The journal's hash chain makes tampering evident at the file level; this
    makes an inconsistent record evident at the value level, which is what
    catches a hand-assembled or partially-migrated record."""
    record = make_day("2026-08-03", realized_pnl=-100.0).as_record()
    record["net_pnl"] = 999.0

    with pytest.raises(ShadowRecordError, match="altered after it was written"):
        ShadowDay.from_record(record)


def test_a_record_missing_a_field_is_refused_on_read():
    record = make_day("2026-08-03").as_record()
    del record["realized_pnl"]

    with pytest.raises(ShadowRecordError, match="missing field"):
        ShadowDay.from_record(record)


def test_pairs_are_sorted_so_two_equal_records_serialise_identically():
    first = as_pairs({OTHER: 1.0, INSTRUMENT: 2.0})
    second = as_pairs({INSTRUMENT: 2.0, OTHER: 1.0})

    assert first == second
    assert [name for name, _ in first] == sorted(name for name, _ in first)


def test_blocked_orders_counts_the_two_ways_an_order_never_reaches_the_market():
    day = make_day(
        "2026-08-03",
        orders_unpriceable=3,
        orders_filled=1,
        orders_rejected=2,
        gate_denials=2,
    )

    assert day.blocked_orders == 5
    assert day.orders_offered == 6


def test_sort_days_orders_by_date_without_deduplicating():
    days = [make_day("2026-08-05"), make_day("2026-08-03"), make_day("2026-08-03")]

    ordered = sort_days(days)

    assert [day.date for day in ordered] == ["2026-08-03", "2026-08-03", "2026-08-05"]


def test_every_float_on_a_valid_record_is_json_writable():
    """The audit ledger refuses NaN and infinity (``allow_nan=False``). A record
    that validated but could not be written would fail at the one moment it
    matters — closing the day."""
    record = make_day("2026-08-03", realized_pnl=-1.5, unrealized_close=2.5).as_record()

    floats = [value for value in record.values() if isinstance(value, float)]
    assert floats and all(math.isfinite(value) for value in floats)
