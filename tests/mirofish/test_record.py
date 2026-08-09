"""The record's mechanics: what it demands at registration, and what it stores.

``test_append_only.py`` proves the invariant. This file covers the rest of the
contract — the completeness rules that make a stored forecast scorable at all,
and the round-trip that makes the file the system of record rather than a log
of one.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from mirofish import (
    Category,
    ContractRef,
    Forecast,
    ForecastRecord,
    IncompleteRegistration,
    Outcome,
    UnusableMarketQuote,
    read_entries,
)
from mirofish.record import GENESIS_HASH, iso
from tests.mirofish.fixtures import (
    CPI_TICKER,
    FED_TICKER,
    T0,
    FrozenClock,
    StepClock,
    base_rate,
    contract,
    forecast,
    simple_book,
)


def record_at(tmp_path, clock=None):
    return ForecastRecord(tmp_path / "forecasts.jsonl", clock=clock or StepClock())


def quote_now(record):
    from mirofish.seam import quote_at

    return quote_at(simple_book(), CPI_TICKER, record.now())


# --- what registration demands ----------------------------------------------------


def test_a_registration_without_a_market_price_is_refused(tmp_path):
    """Captured at registration, not reconstructed at scoring time — otherwise
    the benchmark is chosen after the outcome is known, which is the same
    defect as the forecast being chosen then."""
    record = record_at(tmp_path)
    with pytest.raises(IncompleteRegistration) as excinfo:
        record.register(contract(), forecast(), market=None, base_rate=base_rate())
    assert "market price" in str(excinfo.value)
    assert len(record) == 0


def test_a_registration_without_a_base_rate_is_refused(tmp_path):
    record = record_at(tmp_path)
    with pytest.raises(IncompleteRegistration) as excinfo:
        record.register(contract(), forecast(), market=quote_now(record), base_rate=None)
    assert "base rate" in str(excinfo.value)


def test_a_market_quote_from_the_future_is_refused(tmp_path):
    """Reading the book from after the registration is the two-timestamp
    violation this whole layer exists to prevent."""
    from mirofish.seam import quote_at

    clock = FrozenClock(T0 + timedelta(hours=2))
    record = record_at(tmp_path, clock)
    future_quote = quote_at(
        simple_book(known_ts=T0 + timedelta(hours=3)), CPI_TICKER, T0 + timedelta(hours=3)
    )
    with pytest.raises(UnusableMarketQuote) as excinfo:
        record.register(contract(), forecast(), market=future_quote, base_rate=base_rate())
    assert "after the registration time" in str(excinfo.value)


def test_a_bare_dict_is_not_a_contract(tmp_path):
    """The SPEC §4 economic door is a type, so it cannot be walked around."""
    record = record_at(tmp_path)
    with pytest.raises(TypeError):
        record.register(
            {"event_ticker": CPI_TICKER},  # type: ignore[arg-type]
            forecast(), market=quote_now(record), base_rate=base_rate(),
        )


def test_a_naive_resolution_time_is_refused(tmp_path):
    record = record_at(tmp_path)
    with pytest.raises(ValueError):
        record.resolve(CPI_TICKER, Outcome.YES, resolved_at=datetime(2026, 8, 9, 12, 0))


def test_an_outcome_must_be_an_outcome(tmp_path):
    record = record_at(tmp_path)
    with pytest.raises(TypeError):
        record.resolve(CPI_TICKER, "yes", resolved_at=T0)  # type: ignore[arg-type]


# --- what it stores -----------------------------------------------------------------


def test_a_forecast_round_trips_through_the_file(tmp_path):
    path = tmp_path / "forecasts.jsonl"
    clock = FrozenClock()
    written = ForecastRecord(path, clock=clock)
    quote = quote_now(written)
    original = written.register(
        contract(), forecast(0.63, "nowcasts run hot"),
        market=quote, base_rate=base_rate(0.41), trial_run_id="run-9",
    )

    reopened = ForecastRecord(path, clock=FrozenClock(T0 + timedelta(days=1)))
    restored = reopened.forecasts()[0]

    assert restored == original


def test_forecast_ids_are_sequential_and_stable(tmp_path):
    record = record_at(tmp_path)
    ids = []
    for index, ticker in enumerate((CPI_TICKER, FED_TICKER)):
        category = Category.INFLATION if index == 0 else Category.RATES
        ids.append(
            record.register(
                ContractRef(ticker, "Will the print land above threshold?", category),
                forecast(0.5),
                market=quote_now(record),
                base_rate=base_rate(),
            ).forecast_id
        )
    assert ids == ["MF-000000", "MF-000001"]


def test_the_chain_starts_at_genesis_and_links_forward(tmp_path):
    record = record_at(tmp_path)
    record.register(contract(), forecast(), market=quote_now(record), base_rate=base_rate())
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 + timedelta(days=1))

    entries = record.entries()
    assert entries[0].prev_hash == GENESIS_HASH
    assert entries[1].prev_hash == entries[0].entry_hash
    assert record.tail_hash == entries[-1].entry_hash


def test_the_file_is_one_json_object_per_line(tmp_path):
    """Readable by anything, including a human with a text editor and no
    Python — a system of record nobody else can read is a private claim."""
    path = tmp_path / "forecasts.jsonl"
    record = ForecastRecord(path, clock=StepClock())
    record.register(contract(), forecast(), market=quote_now(record), base_rate=base_rate())
    record.resolve(CPI_TICKER, Outcome.NO, resolved_at=T0 + timedelta(days=1))

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        row = json.loads(line)
        assert {"seq", "kind", "event_ticker", "recorded_at", "event_ts",
                "payload", "prev_hash", "entry_hash"} <= set(row)


def test_a_resolution_keeps_both_timestamps_apart(tmp_path):
    """event_ts is when the venue settled; recorded_at is when we learned it.

    The gap between them is exactly where a dishonest forecast would hide, so
    the record never collapses the two.
    """
    clock = FrozenClock(T0 + timedelta(hours=3))
    record = record_at(tmp_path, clock)
    resolution = record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0)

    assert resolution.resolved_at == iso(T0)
    assert resolution.recorded_at == iso(T0 + timedelta(hours=3))
    assert resolution.resolved_at < resolution.recorded_at


def test_reading_filters_by_contract(tmp_path):
    record = record_at(tmp_path)
    record.register(contract(), forecast(), market=quote_now(record), base_rate=base_rate())

    assert len(record.forecasts(CPI_TICKER)) == 1
    assert record.forecasts(FED_TICKER) == ()
    assert record.forecasts(CPI_TICKER.lower()) == record.forecasts(CPI_TICKER)


def test_an_unresolved_event_has_no_resolution(tmp_path):
    record = record_at(tmp_path)
    assert record.resolution_for(CPI_TICKER) is None


def test_a_missing_file_reads_as_an_empty_record(tmp_path):
    assert read_entries(tmp_path / "nothing-here.jsonl") == []
    assert len(ForecastRecord(tmp_path / "fresh.jsonl")) == 0


def test_blank_lines_are_tolerated(tmp_path):
    """Trailing newlines from an editor are not tampering; a changed byte is."""
    path = tmp_path / "forecasts.jsonl"
    record = ForecastRecord(path, clock=StepClock())
    record.register(contract(), forecast(), market=quote_now(record), base_rate=base_rate())

    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n\n")
    assert len(read_entries(path)) == 1


# --- the clock ---------------------------------------------------------------------


def test_the_record_stamps_its_own_time(tmp_path):
    """No public method takes a timestamp for an entry. The clock is the only
    way in, and it is read, not passed."""
    clock = FrozenClock(T0)
    record = record_at(tmp_path, clock)
    assert record.now() == iso(T0)

    registered = record.register(
        contract(), forecast(), market=quote_now(record), base_rate=base_rate()
    )
    assert registered.registered_at == iso(T0)


def test_iso_normalises_to_utc_with_a_fixed_width(tmp_path):
    from datetime import timezone

    eastern = datetime(2026, 8, 9, 8, 0, 0, tzinfo=timezone(timedelta(hours=-4)))
    assert iso(eastern) == "2026-08-09T12:00:00.000000+00:00"
    assert iso("2026-08-09T12:00:00+00:00") == "2026-08-09T12:00:00.000000+00:00"


def test_iso_refuses_a_naive_timestamp():
    with pytest.raises(ValueError):
        iso(datetime(2026, 8, 9, 12, 0, 0))
