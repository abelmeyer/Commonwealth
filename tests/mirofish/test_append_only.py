"""The invariant this track exists to enforce, proven rather than asserted.

A forecast recorded after its event resolved, or edited after registration,
must be IMPOSSIBLE — not discouraged, not linted, not reviewed for. These tests
are the proof, and they attack the record the way someone with a bad quarter
would: register late, restate a resolution, backdate an entry, edit the file
underneath, delete an inconvenient line, forge a new one.

The last test is the one that keeps this true a year from now: it walks every
public method of every public class in the package looking for a mutating verb.
Adding an ``amend`` or a ``correct`` becomes a red test, not a diff someone
might wave through on a Friday.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

import mirofish
from mirofish import (
    AlreadyResolved,
    ClockRegression,
    ForecastAfterResolution,
    ForecastRecord,
    Outcome,
    RecordTampered,
)
from tests.mirofish.fixtures import (
    CPI_TICKER,
    T0,
    FrozenClock,
    base_rate,
    contract,
    forecast,
    simple_book,
)

MUTATING_VERBS = (
    "update", "edit", "amend", "delete", "remove", "overwrite", "rewrite",
    "replace", "correct", "modify", "patch", "truncate", "clear", "pop",
    "insert", "revise", "retract", "backdate", "unregister", "set_", "purge",
    "drop", "reset",
)


def make_record(tmp_path: Path, clock=None) -> ForecastRecord:
    return ForecastRecord(tmp_path / "forecasts.jsonl", clock=clock or FrozenClock())


# --- the refusal ---------------------------------------------------------------


def test_a_forecast_for_a_resolved_event_is_refused(tmp_path):
    """THE test. The answer is on the record; a forecast cannot follow it."""
    clock = FrozenClock()
    record = make_record(tmp_path, clock)
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(hours=1))

    clock.advance(timedelta(minutes=5))
    with pytest.raises(ForecastAfterResolution) as excinfo:
        record.register(contract(), forecast(0.99), market=None, base_rate=base_rate())

    assert CPI_TICKER in str(excinfo.value)
    # And nothing was written: the record still holds only the resolution.
    assert len(record) == 1
    assert record.forecasts() == ()


def test_the_refusal_survives_reopening_the_record(tmp_path):
    """A fresh process reads the resolution off disk and refuses just the same.

    The guard is the file's contents, not in-memory state that a restart clears.
    """
    path = tmp_path / "forecasts.jsonl"
    ForecastRecord(path, clock=FrozenClock()).resolve(
        CPI_TICKER, Outcome.NO, resolved_at=T0 - timedelta(hours=1)
    )

    reopened = ForecastRecord(path, clock=FrozenClock(T0 + timedelta(days=1)))
    with pytest.raises(ForecastAfterResolution):
        reopened.register(contract(), forecast(0.01), market=None, base_rate=base_rate())


def test_the_refusal_does_not_depend_on_the_market_quote_being_available(tmp_path):
    """Resolution is checked FIRST, before any other reason to reject.

    Otherwise a late forecast with a valid quote and a late forecast without one
    would fail for different reasons, and only one of them would be the
    invariant.
    """
    from mirofish.seam import quote_at

    clock = FrozenClock()
    record = make_record(tmp_path, clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(hours=1))

    with pytest.raises(ForecastAfterResolution):
        record.register(contract(), forecast(0.99), market=quote, base_rate=base_rate())


def test_a_resolution_cannot_be_restated(tmp_path):
    """A settled event settles once. A second resolution is not a correction."""
    record = make_record(tmp_path)
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(hours=1))
    with pytest.raises(AlreadyResolved):
        record.resolve(CPI_TICKER, Outcome.NO, resolved_at=T0 - timedelta(hours=1))
    assert record.resolution_for(CPI_TICKER).outcome is Outcome.YES


def test_an_entry_cannot_be_backdated_into_the_record(tmp_path):
    """Append-only stops a row changing; the monotone clock stops it being backdated.

    Without this, a forecast could be inserted at the tail carrying yesterday's
    timestamp, which is a post-hoc forecast wearing a pre-registration date.
    """
    from mirofish.seam import quote_at

    clock = FrozenClock()
    record = make_record(tmp_path, clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())

    clock.set(T0 - timedelta(days=2))
    with pytest.raises(ClockRegression):
        record.register(
            contract(ticker="KXFED-26SEP-T4.50", question="Will the Fed hold at 4.50%?",
                     category=mirofish.Category.RATES),
            forecast(0.3),
            market=quote,
            base_rate=base_rate(),
        )
    assert len(record) == 1


# --- a forecast the record could not yet know was late -------------------------


def test_a_forecast_made_after_the_venue_settled_is_permanently_disqualified(tmp_path):
    """The window the refusal above cannot cover, closed at resolution time.

    Between the venue settling and our poller recording it, the record does not
    yet know the event is over, so a forecast in that window cannot be refused
    at write time. It is caught when the resolution lands: its id is written
    onto the resolution entry as late, forever. Nothing is deleted — the
    disqualification is part of the record, and the scorecard reports it.
    """
    from mirofish.seam import quote_at

    clock = FrozenClock()
    record = make_record(tmp_path, clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    late = record.register(contract(), forecast(0.97), market=quote, base_rate=base_rate())

    clock.advance(timedelta(hours=2))
    resolution = record.resolve(
        CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(minutes=30)
    )

    assert late.forecast_id in resolution.late_forecast_ids
    # Still present, still readable — disqualified, not erased.
    assert [f.forecast_id for f in record.forecasts()] == [late.forecast_id]


def test_a_forecast_made_before_the_venue_settled_is_not_disqualified(tmp_path):
    """The counterpart: an honest forecast is not swept up by the late check."""
    from mirofish.seam import quote_at

    clock = FrozenClock()
    record = make_record(tmp_path, clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    honest = record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())

    clock.advance(timedelta(hours=2))
    resolution = record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 + timedelta(hours=1))
    assert resolution.late_forecast_ids == ()
    assert honest.forecast_id


# --- the record cannot be edited -----------------------------------------------


def test_a_registered_forecast_object_cannot_be_mutated(tmp_path):
    from dataclasses import FrozenInstanceError
    from mirofish.seam import quote_at

    record = make_record(tmp_path)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    registered = record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())

    with pytest.raises(FrozenInstanceError):
        registered.probability = 0.99  # type: ignore[misc]


def test_appending_never_rewrites_an_existing_byte(tmp_path):
    """The file only ever grows, and its prefix never changes."""
    from mirofish.seam import quote_at

    path = tmp_path / "forecasts.jsonl"
    clock = FrozenClock()
    record = ForecastRecord(path, clock=clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())

    record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())
    after_first = path.read_bytes()

    clock.advance(timedelta(minutes=10))
    record.resolve(CPI_TICKER, Outcome.NO, resolved_at=T0 + timedelta(minutes=5))
    after_second = path.read_bytes()

    assert after_second.startswith(after_first)
    assert len(after_second) > len(after_first)


def code_only(path: Path) -> str:
    """The module's source with comments and string literals stripped out.

    So that a docstring *describing* the guarantee ("no O_TRUNC, no seek") does
    not trip the guard that enforces it — the test must read what the module
    does, not what it says about itself.
    """
    import io
    import tokenize

    kept = []
    with path.open("rb") as handle:
        for token in tokenize.tokenize(io.BytesIO(handle.read()).readline):
            if token.type in (tokenize.COMMENT, tokenize.STRING):
                continue
            kept.append(token.string)
    return " ".join(kept)


def test_the_write_path_has_no_truncating_or_seeking_mode():
    """A source-level guard on the one module that writes.

    Reading the source is unusual in a test and deliberate here: the guarantee
    is a property of HOW the file is opened, and the cheapest way to keep that
    property is to fail the build if a truncating mode, a rewrite mode or a
    seek ever appears in the writer.
    """
    source = code_only(Path(mirofish.record.__file__))
    assert "O_APPEND" in source, "the write path must open with O_APPEND"
    for forbidden in ("O_TRUNC", "seek", "truncate"):
        assert forbidden not in source, f"{forbidden} has no business in the write path"


# --- tampering is detected ------------------------------------------------------


def populated(tmp_path: Path) -> "tuple[ForecastRecord, Path]":
    from mirofish.seam import quote_at

    path = tmp_path / "forecasts.jsonl"
    clock = FrozenClock()
    record = ForecastRecord(path, clock=clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())
    clock.advance(timedelta(minutes=10))
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 + timedelta(minutes=5))
    return record, path


def test_editing_a_stored_probability_breaks_the_chain(tmp_path):
    """The edit an unhappy quarter would actually motivate."""
    _, path = populated(tmp_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["payload"]["forecast"]["probability"] = 0.95
    lines[0] = json.dumps(row, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(RecordTampered) as excinfo:
        ForecastRecord(path, clock=FrozenClock())
    assert excinfo.value.line_number == 1


def test_deleting_a_line_is_detected(tmp_path):
    _, path = populated(tmp_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text(lines[1] + "\n", encoding="utf-8")

    with pytest.raises(RecordTampered):
        ForecastRecord(path, clock=FrozenClock())


def test_a_forged_line_appended_by_hand_is_detected(tmp_path):
    """Someone who knows the format still cannot append a chaining entry.

    Forging one requires the previous entry's hash, and forging a *plausible*
    one requires rewriting every hash after it — at which point the record no
    longer matches the copy this session loaded, which is the next test.
    """
    record, path = populated(tmp_path)
    forged = {
        "seq": 2, "kind": "forecast", "event_ticker": CPI_TICKER,
        "recorded_at": "2026-08-09T11:00:00.000000+00:00",
        "event_ts": "2026-08-09T11:00:00.000000+00:00",
        "payload": {}, "prev_hash": "0" * 64, "entry_hash": "f" * 64,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(forged, sort_keys=True, separators=(",", ":")) + "\n")

    with pytest.raises(RecordTampered):
        record.verify()


def test_an_edit_between_two_writes_is_caught_by_the_next_write(tmp_path):
    """A long-lived process notices at the next append, not at the next audit."""
    from mirofish.seam import quote_at

    path = tmp_path / "forecasts.jsonl"
    clock = FrozenClock()
    record = ForecastRecord(path, clock=clock)
    quote = quote_at(simple_book(), CPI_TICKER, record.now())
    record.register(contract(), forecast(0.6), market=quote, base_rate=base_rate())

    lines = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["payload"]["forecast"]["rationale"] = "rewritten after the fact"
    path.write_text(
        json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    clock.advance(timedelta(minutes=1))
    with pytest.raises(RecordTampered):
        record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 + timedelta(minutes=30))


def test_verify_notices_entries_removed_since_this_session_wrote_them(tmp_path):
    record, path = populated(tmp_path)
    path.write_text("", encoding="utf-8")
    with pytest.raises(RecordTampered):
        record.verify()


# --- and no verb ever appears that would make any of this optional -------------


def test_no_public_api_offers_a_mutating_verb():
    """Walk the package's public surface; refuse anything that sounds like an edit.

    This is the test that keeps the invariant alive under future maintenance.
    If a later change genuinely needs to revise a stored forecast, this test
    fails and forces the conversation into review — which is the correct place
    for it — instead of the method quietly existing.
    """
    import enum

    # Attributes MiroFish did not write: str-backed enums inherit str.replace
    # and friends, which are neither ours nor a way to change a record.
    inherited = set()
    for base in (object, str, enum.Enum, tuple, dict):
        inherited.update(dir(base))

    offenders = []
    for name in mirofish.__all__:
        obj = getattr(mirofish, name)
        if not isinstance(obj, type):
            continue
        if not getattr(obj, "__module__", "").startswith("mirofish"):
            continue
        for attribute in dir(obj):
            if attribute.startswith("_") or attribute in inherited:
                continue
            lowered = attribute.lower()
            if any(verb in lowered for verb in MUTATING_VERBS):
                offenders.append(f"{name}.{attribute}")
    assert not offenders, (
        "these look like they can change a recorded forecast: " + ", ".join(offenders)
    )
