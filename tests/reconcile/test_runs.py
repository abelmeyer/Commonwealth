"""The reconciliation run record: what it carries, and what it refuses.

The record is the artifact the whole persistence layer exists to produce, so
these tests are mostly about the ways a record could quietly become untrue —
a naive timestamp, a halt flag edited away from its own discrepancy list, a
count that disagrees with what was compared.
"""
import datetime as dt
from decimal import Decimal

import pytest

from reconcile import (
    Discrepancy,
    DiscrepancyCategory,
    FillRecord,
    ReconciliationRecordError,
    ReconciliationReport,
    ReconciliationRun,
    ReconciliationScope,
    RunCounts,
    RunTolerances,
    Tolerance,
)

UTC = dt.timezone.utc


def scope(venue="kraken", pod="pod-a"):
    return ReconciliationScope(
        venue=venue,
        pod=pod,
        window_start=dt.datetime(2026, 8, 10, 13, tzinfo=UTC),
        window_end=dt.datetime(2026, 8, 10, 14, tzinfo=UTC),
    )


def fill(venue_fill_id, symbol="BTC-USD", side="buy", qty="1", price="100"):
    return FillRecord(
        venue_fill_id=venue_fill_id,
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        price=Decimal(price),
    )


def discrepancy(detail="qty mismatch: ours=1 venue=2"):
    return Discrepancy(
        category=DiscrepancyCategory.QUANTITY_MISMATCH,
        symbol="BTC-USD",
        key="v1",
        detail=detail,
    )


def run(discrepancies=(), run_ts=None, scope_=None, counts=None, tolerances=None):
    return ReconciliationRun(
        run_ts=run_ts or dt.datetime(2026, 8, 10, 14, tzinfo=UTC),
        scope=scope_ or scope(),
        counts=counts or RunCounts(our_fills=1, venue_fills=1, our_positions=1, venue_positions=1),
        report=ReconciliationReport(fill_discrepancies=tuple(discrepancies)),
        tolerances=tolerances or RunTolerances(),
    )


# --------------------------------------------------------------------- scope


def test_scope_key_is_venue_and_pod_and_excludes_the_window():
    """Every run reconciles a different window; if the window were in the key,
    no halt would ever survive into the next hour."""
    early = ReconciliationScope(
        "kraken", "pod-a", dt.datetime(2026, 8, 10, 12, tzinfo=UTC), dt.datetime(2026, 8, 10, 13, tzinfo=UTC)
    )
    late = ReconciliationScope(
        "kraken", "pod-a", dt.datetime(2026, 8, 10, 13, tzinfo=UTC), dt.datetime(2026, 8, 10, 14, tzinfo=UTC)
    )

    assert early.key == late.key == "kraken/pod-a"


def test_scope_refuses_a_separator_in_venue_or_pod():
    with pytest.raises(ReconciliationRecordError):
        ReconciliationScope(
            "kraken/spot", "pod-a", dt.datetime(2026, 8, 10, tzinfo=UTC), dt.datetime(2026, 8, 10, tzinfo=UTC)
        )
    with pytest.raises(ReconciliationRecordError):
        ReconciliationScope(
            "kraken", "pod/a", dt.datetime(2026, 8, 10, tzinfo=UTC), dt.datetime(2026, 8, 10, tzinfo=UTC)
        )


def test_scope_refuses_a_backwards_window():
    with pytest.raises(ReconciliationRecordError):
        ReconciliationScope(
            "kraken",
            "pod-a",
            dt.datetime(2026, 8, 10, 14, tzinfo=UTC),
            dt.datetime(2026, 8, 10, 13, tzinfo=UTC),
        )


def test_scope_refuses_naive_window_timestamps():
    with pytest.raises(ReconciliationRecordError):
        ReconciliationScope(
            "kraken", "pod-a", dt.datetime(2026, 8, 10, 13), dt.datetime(2026, 8, 10, 14, tzinfo=UTC)
        )


# ----------------------------------------------------------------- timestamps


def test_a_naive_run_timestamp_is_refused():
    """An audit record whose timestamp means a different instant on every
    machine that reads it is not an audit record."""
    with pytest.raises(ReconciliationRecordError):
        run(run_ts=dt.datetime(2026, 8, 10, 14))


def test_a_non_utc_timestamp_is_normalised_not_rejected():
    plus_two = dt.timezone(dt.timedelta(hours=2))
    recorded = run(run_ts=dt.datetime(2026, 8, 10, 16, tzinfo=plus_two))

    assert recorded.run_ts == dt.datetime(2026, 8, 10, 14, tzinfo=UTC)
    assert recorded.as_record()["run_ts"].endswith("+00:00")


# --------------------------------------------------------------- the verdict


def test_halt_trading_comes_from_the_discrepancy_list_and_nowhere_else():
    assert run().halt_trading is False
    assert run().clean is True
    assert run([discrepancy()]).halt_trading is True
    assert run([discrepancy()]).clean is False


def test_a_record_that_stores_a_false_halt_next_to_a_discrepancy_is_rejected():
    """The single edit worth making, if you wanted a stored record to lie, is
    flipping this flag. It does not become a data point; it raises."""
    record = run([discrepancy()]).as_record()
    record["halt_trading"] = False

    with pytest.raises(ReconciliationRecordError) as excinfo:
        ReconciliationRun.from_record(record)

    assert "edited after it was written" in str(excinfo.value)


def test_a_record_that_stores_a_true_clean_next_to_a_discrepancy_is_rejected():
    record = run([discrepancy()]).as_record()
    record["clean"] = True

    with pytest.raises(ReconciliationRecordError):
        ReconciliationRun.from_record(record)


def test_a_record_whose_discrepancy_count_disagrees_with_its_list_is_rejected():
    record = run([discrepancy()]).as_record()
    record["discrepancy_count"] = 0

    with pytest.raises(ReconciliationRecordError):
        ReconciliationRun.from_record(record)


def test_a_discrepancy_stripped_of_its_detail_is_rejected():
    """``reconcile.report`` refuses to say "mismatch" without saying what the
    numbers were; the record preserves that rather than storing a bare
    category."""
    record = run([discrepancy()]).as_record()
    record["fill_discrepancies"][0]["detail"] = ""

    with pytest.raises(ReconciliationRecordError) as excinfo:
        ReconciliationRun.from_record(record)

    assert "what the numbers were" in str(excinfo.value)


# -------------------------------------------------------------- round-tripping


def test_a_run_round_trips_losslessly_through_its_stored_form():
    original = ReconciliationRun(
        run_ts=dt.datetime(2026, 8, 10, 14, tzinfo=UTC),
        scope=scope(),
        counts=RunCounts(our_fills=3, venue_fills=2, our_positions=1, venue_positions=1),
        report=ReconciliationReport(
            fill_discrepancies=(discrepancy("ours=1 venue=2"),),
            position_discrepancies=(
                Discrepancy(
                    category=DiscrepancyCategory.MISSING_ON_THEIR_SIDE,
                    symbol="ETH-USD",
                    key="ETH-USD",
                    detail="our record shows a position of 4 in ETH-USD that the venue has no record of",
                ),
            ),
        ),
        tolerances=RunTolerances.of(
            position=Tolerance(Decimal("0.00000001"), reason="venue rounds to the 1e-8 tick")
        ),
    )

    restored = ReconciliationRun.from_record(original.as_record())

    assert restored.run_id == original.run_id
    assert restored.run_ts == original.run_ts
    assert restored.scope == original.scope
    assert restored.counts == original.counts
    assert restored.tolerances == original.tolerances
    assert restored.discrepancies == original.discrepancies
    assert restored.halt_trading is True


def test_the_stored_form_is_plain_json_with_no_decimals_left_in_it():
    import json

    record = run(
        [discrepancy()],
        tolerances=RunTolerances.of(qty=Tolerance(Decimal("0.5"), reason="documented")),
    ).as_record()

    round_tripped = json.loads(json.dumps(record))

    assert round_tripped == record
    assert round_tripped["tolerances"]["qty"]["value"] == "0.5"
    assert round_tripped["tolerances"]["qty"]["reason"] == "documented"


# ------------------------------------------------------------------ identity


def test_the_run_id_is_content_addressed_so_an_identical_rerun_collides():
    assert run().run_id == run().run_id
    assert run([discrepancy()]).run_id != run().run_id
    assert run(run_ts=dt.datetime(2026, 8, 10, 15, tzinfo=UTC)).run_id != run().run_id
    assert run(scope_=scope(pod="pod-b")).run_id != run().run_id


def test_the_run_id_changes_when_only_the_tolerance_changes():
    """A run that matched exactly and a run that matched only because someone
    widened the tolerance are different facts and must not share an id."""
    loose = RunTolerances.of(
        position=Tolerance(Decimal("1"), reason="documented for this test")
    )

    assert run(tolerances=loose).run_id != run().run_id


# -------------------------------------------------------------------- counts


def test_counts_are_derived_from_what_was_actually_compared():
    ours = (fill("v1"), fill("v2"))
    theirs = (fill("v1"),)

    counts = RunCounts.observed(ours, theirs, {"BTC-USD": Decimal("2")}, {"BTC-USD": Decimal("1")})

    assert counts.our_fills == 2
    assert counts.venue_fills == 1
    assert counts.our_positions == counts.venue_positions == 1
    assert counts.sides_agree_on_size is False


def test_an_empty_reconciliation_is_clean_and_says_so_in_its_counts():
    """A clean run over zero fills is the signature of a statement fetch that
    silently returned nothing. It reads identically to a real clean run in a
    boolean and differently in the counts."""
    empty = run(counts=RunCounts())

    assert empty.clean is True
    assert empty.counts.our_fills == empty.counts.venue_fills == 0
    assert "0 vs 0 fills" in empty.summary()


def test_a_negative_count_is_refused():
    with pytest.raises(ReconciliationRecordError):
        RunCounts(our_fills=-1)


# ------------------------------------------------------------------- summary


def test_the_summary_names_the_scope_the_time_and_the_categories():
    line = run([discrepancy()]).summary()

    assert "kraken/pod-a" in line
    assert "HALTED" in line
    assert "2026-08-10T14:00:00+00:00" in line
    assert "quantity_mismatch x1" in line


def test_a_record_of_another_kind_is_not_read_as_a_run():
    with pytest.raises(ReconciliationRecordError):
        ReconciliationRun.from_record({"kind": "village_gate_decision", "run_ts": "x"})
