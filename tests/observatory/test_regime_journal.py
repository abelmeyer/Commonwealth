"""The regime series is append-only, dated twice, and empty-means-empty.

Every test here is written to FAIL if the corresponding claim is false. The
two that matter most, and the reasons they matter:

1. **A reading cannot be silently revised.** If the engine's belief about a
   past period could be edited in place, the whole series would be worth
   nothing as evidence: "the Observatory called that regime change" would be
   unfalsifiable. So the same ``(as_of, known_ts)`` is refused, a backdated
   ``known_ts`` is refused, a later disagreement is a NEW record that leaves
   the old one standing, and an edit made directly on disk is detected.
2. **An empty store reads as "no history yet", never as a default regime.**
   A default regime is the single most dangerous thing this module could
   ship: it would let a missing measurement look like a measured calm, in a
   memo, in a dashboard, and eventually in a tilt.

The append-only substrate itself (``village.ledger``) is tested in
``tests/village/test_ledger.py``; what is re-tested here is that this series
actually inherits those properties, because it is now the thing being relied
on as evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from observatory import metrics as M
from observatory.engine import RegimeEngine, RegimeReading
from observatory.errors import (
    BackdatedRegimeReading,
    RegimeJournalError,
    RegimeReadingRevision,
)
from observatory.memo_generator import generate_memo
from observatory.memo_render import render_regime_history
from observatory.regime_journal import (
    EMPTY,
    LIVE,
    UNAVAILABLE,
    RegimeJournal,
)
from observatory.regime_records import RegimeRecord

from tests.observatory.helpers import EVAL_TS, hourly_flat, pit_frame

REPO_ROOT = Path(__file__).resolve().parents[2]

JULY = pd.Timestamp("2026-07-01T00:00:00", tz="UTC")

FEATURES = {
    M.REALIZED_VOL: 0.01,
    M.FUNDING_STRESS: float("nan"),
    M.GROWTH_PROXY: -0.02,
}
THRESHOLDS = {M.REALIZED_VOL: 0.05, M.FUNDING_STRESS: -0.0005, M.GROWTH_PROXY: -0.05}


def make_reading(*, as_of=JULY, label=M.REGIME_CALM, confidence=0.25) -> RegimeReading:
    return RegimeReading(
        as_of=as_of,
        label=label,
        confidence=confidence,
        features=FEATURES,
        thresholds=THRESHOLDS,
        explanation=f"{label}: confidence={confidence:.3f}",
    )


@pytest.fixture
def journal_path(tmp_path) -> Path:
    return tmp_path / "observatory" / "regime_readings.jsonl"


@pytest.fixture
def journal(journal_path) -> RegimeJournal:
    return RegimeJournal(journal_path)


# --------------------------------------------------------------------------
# THE EMPTY STORE — the state the repo is in today
# --------------------------------------------------------------------------


def test_an_empty_store_reads_as_no_history_and_never_as_a_regime(journal):
    """A missing measurement must not look like a measured calm.

    Everything the reader can be asked returns "nothing on record": no
    label, no confidence, no default. If this ever starts answering ``calm``
    for a store nobody has written to, this test fails, and it should.
    """
    assert journal.records() == ()
    assert journal.readings() == ()
    assert journal.latest() is None

    status = journal.status()
    assert status.status == EMPTY
    assert status.count == 0
    assert status.has_history is False
    assert "no regime readings recorded yet" in status.note
    # The note says what the emptiness is NOT, so a reader cannot fill it in.
    assert "not calm" in status.note


def test_an_empty_store_renders_as_no_history_in_the_memo(journal):
    text = render_regime_history(journal.records())
    assert "No regime readings on record yet" in text
    for label in M.REGIME_LABELS:
        assert f"| {label} |" not in text


def test_an_empty_window_over_a_populated_store_is_still_not_a_regime(journal):
    journal.append(make_reading(), known_ts=JULY)

    empty_window = journal.records(
        start=JULY + pd.Timedelta(days=365), end=JULY + pd.Timedelta(days=400)
    )

    assert empty_window == ()


def test_nothing_recorded_and_could_not_look_are_different_answers(journal, journal_path):
    """capitol/CONTRACT.md §3, applied to this series.

    An unreadable journal must not be reported as an empty one — that is how
    a broken series comes to render as a quiet one.
    """
    assert journal.status().status == EMPTY

    journal_path.parent.mkdir(parents=True, exist_ok=True)
    journal_path.write_text("this is not json\n", encoding="utf-8")

    status = journal.status()
    assert status.status == UNAVAILABLE
    assert status.status != EMPTY
    with pytest.raises(RegimeJournalError, match="could not be read"):
        journal.records()


# --------------------------------------------------------------------------
# A READING IS NEVER REVISED
# --------------------------------------------------------------------------


def test_a_reading_cannot_be_silently_revised(journal, journal_path):
    """The central claim. Same period, same instant of knowledge, new label."""
    journal.append(make_reading(label=M.REGIME_CALM), known_ts=JULY)
    before = journal_path.read_bytes()

    with pytest.raises(RegimeReadingRevision, match="never revised"):
        journal.append(make_reading(label=M.REGIME_VOL_SPIKE, confidence=0.9), known_ts=JULY)

    assert journal_path.read_bytes() == before
    assert [r.label for r in journal.records()] == [M.REGIME_CALM]


def test_even_an_identical_re_append_is_refused_because_it_double_counts(journal):
    journal.append(make_reading(), known_ts=JULY)

    with pytest.raises(RegimeReadingRevision):
        journal.append(make_reading(), known_ts=JULY)

    assert len(journal.records()) == 1


def test_a_later_disagreement_about_the_same_period_is_a_new_record_not_an_edit(journal):
    """Both beliefs stand, and the pair is the interesting artefact."""
    later = JULY + pd.Timedelta(days=30)
    journal.append(make_reading(label=M.REGIME_CALM), known_ts=JULY)
    journal.append(make_reading(label=M.REGIME_VOL_SPIKE, confidence=0.8), known_ts=later)

    records = journal.records()
    assert [r.label for r in records] == [M.REGIME_CALM, M.REGIME_VOL_SPIKE]
    assert [r.as_of for r in records] == [JULY, JULY]
    assert [r.known_ts for r in records] == [JULY, later]


def test_a_backdated_reading_is_refused(journal):
    journal.append(make_reading(as_of=JULY), known_ts=JULY + pd.Timedelta(days=10))

    with pytest.raises(BackdatedRegimeReading, match="known_ts only moves forward"):
        journal.append(
            make_reading(as_of=JULY + pd.Timedelta(days=1)),
            known_ts=JULY + pd.Timedelta(days=2),
        )


def test_a_backfill_may_share_one_known_ts_across_many_periods(journal):
    """An honest backfill: ninety periods, all of which became known today."""
    known = JULY + pd.Timedelta(days=90)
    for day in range(3):
        journal.append(make_reading(as_of=JULY + pd.Timedelta(days=day)), known_ts=known)

    records = journal.records()
    assert len(records) == 3
    assert {r.known_ts for r in records} == {known}
    assert [r.knowledge_lag.days for r in records] == [90, 89, 88]


def test_the_journal_exposes_no_way_to_update_or_delete_a_reading(journal):
    for forbidden in ("update", "revise", "edit", "delete", "remove", "replace", "truncate"):
        assert not hasattr(journal, forbidden), (
            f"RegimeJournal grew a {forbidden!r} method; a reading is never revised"
        )


def test_appending_requires_an_explicit_known_ts_so_no_clock_is_ever_guessed(journal):
    with pytest.raises(TypeError):
        journal.append(make_reading())  # type: ignore[call-arg]


# --------------------------------------------------------------------------
# INHERITED APPEND-ONLY PROPERTIES (village.ledger), re-checked here
# --------------------------------------------------------------------------


def test_earlier_bytes_never_change_as_the_series_grows(journal, journal_path):
    journal.append(make_reading(as_of=JULY), known_ts=JULY)
    prefix = journal_path.read_bytes()

    second_writer = RegimeJournal(journal_path)
    second_writer.append(
        make_reading(as_of=JULY + pd.Timedelta(days=1)), known_ts=JULY + pd.Timedelta(days=1)
    )

    assert journal_path.read_bytes().startswith(prefix)
    assert journal.verify().ok
    assert len(journal.records()) == 2


def test_a_record_edited_on_disk_is_detected_rather_than_believed(journal, journal_path):
    journal.append(make_reading(label=M.REGIME_CALM), known_ts=JULY)
    assert journal.verify().ok

    line = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    line["record"]["label"] = M.REGIME_VOL_SPIKE
    journal_path.write_text(json.dumps(line) + "\n", encoding="utf-8")

    assert journal.verify().ok is False
    assert journal.status().status == UNAVAILABLE
    # And the doctored label never becomes a data point: regime_id no longer
    # agrees with it, so the read raises instead of returning vol_spike.
    with pytest.raises(RegimeJournalError, match="not readable"):
        journal.records()


def test_a_record_backdated_on_disk_is_refused_on_the_way_back_in(journal, journal_path):
    """The two-timestamp rule is enforced on read, not only on write.

    Somebody editing ``known_ts`` backwards in the file is doing the exact
    thing :class:`BackdatedRegimeReading` refuses at the writer, one layer
    down. It must not become a data point, and ``status()`` must still
    answer rather than raise.
    """
    journal.append(make_reading(as_of=JULY), known_ts=JULY + pd.Timedelta(days=1))

    line = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    line["record"]["known_ts"] = (JULY - pd.Timedelta(days=1)).isoformat()
    journal_path.write_text(json.dumps(line) + "\n", encoding="utf-8")

    with pytest.raises(RegimeJournalError, match="not readable"):
        journal.records()
    assert journal.status().status == UNAVAILABLE


def test_a_tampered_series_never_reports_itself_as_live(journal, journal_path):
    journal.append(make_reading(), known_ts=JULY)
    text = journal_path.read_text(encoding="utf-8")
    journal_path.write_text(text.replace('"confidence":0.25', '"confidence":0.99'), encoding="utf-8")

    status = journal.status()
    assert status.status != LIVE
    assert status.status == UNAVAILABLE


# --------------------------------------------------------------------------
# THE READER
# --------------------------------------------------------------------------


def test_readings_come_back_oldest_first_within_an_inclusive_window(journal):
    for day in range(5):
        as_of = JULY + pd.Timedelta(days=day)
        journal.append(make_reading(as_of=as_of), known_ts=as_of)

    window = journal.records(start=JULY + pd.Timedelta(days=1), end=JULY + pd.Timedelta(days=3))

    assert [r.as_of for r in window] == [
        JULY + pd.Timedelta(days=1),
        JULY + pd.Timedelta(days=2),
        JULY + pd.Timedelta(days=3),
    ]


def test_known_by_returns_only_what_the_system_actually_believed_then(journal):
    """The reader's own look-ahead guard.

    July's regime was first called ``calm`` and re-called ``vol_spike`` a
    month later. A caller asking what was believed in July must get ``calm``,
    not the revision — otherwise the series leaks the future into the past
    exactly as an unstamped one would.
    """
    revision_ts = JULY + pd.Timedelta(days=30)
    journal.append(make_reading(label=M.REGIME_CALM), known_ts=JULY)
    journal.append(make_reading(label=M.REGIME_VOL_SPIKE, confidence=0.8), known_ts=revision_ts)

    as_believed_in_july = journal.records(known_by=JULY + pd.Timedelta(days=1))
    assert [r.label for r in as_believed_in_july] == [M.REGIME_CALM]
    assert journal.latest(known_by=JULY + pd.Timedelta(days=1)).label == M.REGIME_CALM

    # Without the cutoff you get every belief ever recorded about July.
    assert len(journal.records()) == 2
    assert journal.latest().label == M.REGIME_VOL_SPIKE


def test_known_by_before_the_first_reading_is_no_history_not_a_regime(journal):
    journal.append(make_reading(), known_ts=JULY)

    assert journal.records(known_by=JULY - pd.Timedelta(days=1)) == ()
    assert journal.latest(known_by=JULY - pd.Timedelta(days=1)) is None


def test_a_window_whose_end_precedes_its_start_is_refused(journal):
    with pytest.raises(RegimeJournalError, match="precedes start"):
        journal.records(start=JULY, end=JULY - pd.Timedelta(days=1))


def test_a_naive_window_bound_is_refused(journal):
    with pytest.raises(RegimeJournalError, match="tz-aware"):
        journal.records(start=pd.Timestamp("2026-07-01"))


def test_readings_downgrades_to_engine_readings_for_callers_that_need_them(journal):
    journal.append(make_reading(), known_ts=JULY)

    readings = journal.readings()

    assert len(readings) == 1
    assert isinstance(readings[0], RegimeReading)
    assert readings[0].label == M.REGIME_CALM


# --------------------------------------------------------------------------
# END TO END: the engine's own output, persisted, then rendered by the memo
# --------------------------------------------------------------------------


def test_an_engine_reading_survives_the_round_trip_with_all_of_its_evidence(journal):
    reading = RegimeEngine().label(
        price=pit_frame(hourly_flat(48, 0, 100.0)),
        funding=pit_frame(hourly_flat(48, 0, 0.0001)),
        volume=pit_frame(hourly_flat(48, 0, 1_000.0)),
        eval_ts=EVAL_TS,
    )

    journal.append(reading, known_ts=EVAL_TS)
    stored = journal.records()[0]

    assert stored.label == reading.label
    assert stored.confidence == pytest.approx(reading.confidence)
    assert set(stored.features) == set(reading.features)
    assert stored.explanation == reading.explanation


def test_the_memo_shows_when_each_persisted_reading_became_known(journal):
    """The audit story the memo could not previously tell."""
    known = JULY + pd.Timedelta(days=45)
    journal.append(make_reading(label=M.REGIME_CALM), known_ts=known)

    text = render_regime_history(journal.records())

    assert "| as of | known |" in text
    assert str(known) in text
    assert "backfilled reading" in text
    assert M.REGIME_CALM in text
    assert M.FUNDING_STRESS in text and "NaN" in text


def test_a_memo_built_from_the_journal_names_the_current_regime(journal):
    journal.append(make_reading(label=M.REGIME_LIQUIDITY_DRAIN, confidence=0.4), known_ts=JULY)

    memo = generate_memo(
        generated_at=JULY + pd.Timedelta(days=1),
        spend_summary={"rows": [], "gate": {}, "errors": []},
        regime_history=journal.records(),
    )

    assert f"current_regime: {M.REGIME_LIQUIDITY_DRAIN}" in memo
    assert "n_regime_readings: 1" in memo


def test_a_memo_built_from_an_empty_journal_says_no_history_not_calm(journal):
    memo = generate_memo(
        generated_at=JULY,
        spend_summary={"rows": [], "gate": {}, "errors": []},
        regime_history=journal.records(),
    )

    assert "No regime readings on record yet" in memo
    assert "n_regime_readings: 0" in memo
    assert f"current_regime: {M.REGIME_CALM}" not in memo


# --------------------------------------------------------------------------
# THE WRITER CANNOT DO ANYTHING ELSE — source scan, proven to bite
# --------------------------------------------------------------------------

#: Everything that would be needed to rewrite, shorten or unlink a series
#: this module claims only ever grows. Deliberately crude substring checks:
#: a crude check that runs on every commit catches the realistic failure
#: (somebody adds an in-place fixup path) better than a clever one nobody
#: trusts. Mirrors tests/village/test_no_execution_capability.py.
MUTATING_TOKENS = (
    "os.remove",
    "os.unlink",
    ".unlink(",
    "os.truncate",
    ".truncate(",
    "os.rename",
    ".rename(",
    "os.replace",
    "shutil.rmtree",
    "shutil.move",
    "write_text",
    "write_bytes",
    "os.O_TRUNC",
    'open(',
    ".seek(",
)

#: This series' timestamps are stated by its caller, never sampled here. A
#: module that can read the clock can quietly stamp a backfill as live.
CLOCK_TOKENS = (
    "datetime.now",
    "datetime.utcnow",
    ".utcnow(",
    "time.time(",
    "pd.Timestamp.now",
    "Timestamp.utcnow",
)

PERSISTENCE_MODULES = (
    REPO_ROOT / "observatory" / "regime_journal.py",
    REPO_ROOT / "observatory" / "regime_records.py",
)


def _scan(source: str, tokens) -> "list[str]":
    """Tokens found outside comments and docstring prose.

    Only code lines are scanned: these modules explain in prose exactly which
    primitives they avoid and why, and a guard that trips on its own
    documentation is a guard that gets deleted.
    """
    found = []
    in_docstring = False
    for raw in source.splitlines():
        line = raw.strip()
        if line.count('"""') % 2 == 1:
            in_docstring = not in_docstring
            continue
        if in_docstring or line.startswith("#") or line.startswith('"""'):
            continue
        code = line.split("#", 1)[0]
        found.extend(token for token in tokens if token in code)
    return found


@pytest.mark.parametrize("module", PERSISTENCE_MODULES, ids=lambda p: p.name)
def test_the_series_modules_contain_no_way_to_rewrite_a_file(module):
    """Every byte leaves through village.ledger's single O_APPEND path."""
    assert _scan(module.read_text(encoding="utf-8"), MUTATING_TOKENS) == []


@pytest.mark.parametrize("module", PERSISTENCE_MODULES, ids=lambda p: p.name)
def test_the_series_modules_never_read_the_wall_clock(module):
    assert _scan(module.read_text(encoding="utf-8"), CLOCK_TOKENS) == []


def test_the_scans_actually_bite(tmp_path):
    """A guard that can never fail is not a guard, it is a comment.

    The violation is planted in a COPY, never in the real source.
    """
    real = (REPO_ROOT / "observatory" / "regime_journal.py").read_text(encoding="utf-8")

    doctored_write = tmp_path / "doctored_write.py"
    doctored_write.write_text(
        real + "\n\ndef _fixup(path):\n    path.write_text('')\n", encoding="utf-8"
    )
    assert _scan(doctored_write.read_text(encoding="utf-8"), MUTATING_TOKENS) != []

    doctored_clock = tmp_path / "doctored_clock.py"
    doctored_clock.write_text(
        real + "\n\ndef _now():\n    return pd.Timestamp.utcnow()\n", encoding="utf-8"
    )
    assert _scan(doctored_clock.read_text(encoding="utf-8"), CLOCK_TOKENS) != []


def test_the_stored_payload_is_a_documented_shape_not_a_pickle(journal, journal_path):
    """A reader with nothing but the file and CONTRACT.md can parse it."""
    journal.append(make_reading(), known_ts=JULY)

    line = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    record = line["record"]

    assert record["kind"] == "observatory_regime_reading"
    assert record["schema_version"] == 1
    assert record["as_of"] == JULY.isoformat()
    assert record["known_ts"] == JULY.isoformat()
    assert record["label"] == M.REGIME_CALM
    assert dict(record["features"])[M.FUNDING_STRESS] is None
    assert RegimeRecord.from_record(record).label == M.REGIME_CALM
