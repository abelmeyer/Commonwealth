"""``observatory.json`` — the tilt table, the regime, the hysteresis gate,
the counterfactual (SPEC §11 "Regime rotation", §14 Observatory page).

The central claim: **the tilt table is real, committed content and must
survive on its own** even when the journal-fed sections cannot be read —
RULES.md is always in a normal checkout, but the Observatory engine has not
run on recorded data yet and no counterfactual journal exists anywhere in the
repo. A builder that let a journal-import failure blank the tilt table too
would be exactly the kind of over-eager "unavailable" this project's honesty
doctrine forbids (CONTRACT rule 4: a missing source is never a missing file,
and here it must not make an *available* one disappear either).
"""
from __future__ import annotations

import datetime as _dt
import json
from types import SimpleNamespace

import pytest

from capitol.export.envelope import STATUS_EMPTY, STATUS_LIVE, STATUS_UNAVAILABLE
from capitol.export.snapshots import (
    COUNTERFACTUAL_JOURNAL_PATH,
    ExportContext,
    _counterfactual_section,
    _hysteresis_section,
    _regime_section,
    build_observatory,
)


# --------------------------------------------------------------------------
# The whole builder, against real and empty checkouts
# --------------------------------------------------------------------------


def test_a_bare_checkout_is_unavailable_with_no_rules_md(empty_export):
    from capitol.export.envelope import dumps  # noqa: F401 - keep import local & explicit
    for path in empty_export.paths:
        if path.stem == "observatory":
            document = json.loads(path.read_text(encoding="utf-8"))
            break
    else:
        raise AssertionError("no observatory.json written")
    assert document["provenance"]["status"] == STATUS_UNAVAILABLE
    assert "RULES.md" in document["provenance"]["note"]
    assert document["data"] == {
        "tilt_table": {"rows": []},
        "regime": {},
        "hysteresis": {},
        "counterfactual": {"series": []},
    }


def test_the_real_repo_is_live_with_the_tilt_table_quoted(real_export):
    for path in real_export.paths:
        if path.stem == "observatory":
            document = json.loads(path.read_text(encoding="utf-8"))
            break
    else:
        raise AssertionError("no observatory.json written")
    assert document["provenance"]["status"] == STATUS_LIVE
    rows = document["data"]["tilt_table"]["rows"]
    assert rows == [
        {"regime": "Risk-on / low vol", "gross": "100%", "family_tilts": "neutral"},
        {"regime": "Stress / deleveraging", "gross": "60%",
         "family_tilts": "carry −50%, reversal +25%"},
        {"regime": "Chop / low trend", "gross": "85%", "family_tilts": "momentum −30%"},
    ]
    assert document["data"]["tilt_table"]["is_placeholder"] is True
    # The regime/hysteresis sections read a journal that has never been
    # written on a fresh checkout: either EMPTY (pandas installed, journal
    # genuinely holds nothing) or UNAVAILABLE (observatory/ not importable on
    # this machine) — never LIVE, and never absent from the document.
    assert document["data"]["regime"]["status"] in (STATUS_EMPTY, STATUS_UNAVAILABLE)
    assert document["data"]["counterfactual"]["status"] == STATUS_EMPTY
    assert document["data"]["counterfactual"]["series"] == []


def test_a_rulebook_with_no_tilt_rows_is_empty_not_unavailable(tmp_path):
    """CONTRACT's third state, proven distinct: a RULES.md that exists and
    parses but carries no §5 rows is EMPTY — we looked and found nothing —
    never UNAVAILABLE, which would claim we could not look at all."""
    (tmp_path / "RULES.md").write_text(
        "# RULES\n\n**Status: BINDING — holdout locked 2026-01-01.**\n\n"
        "## 5. Regime tilt table\n\n"
        "Regime label must persist ≥ 5 trading days before any tilt; structural "
        "rotations ≤ 1 per 2 weeks.\n\n"
        "| Regime | Gross | Family tilts |\n|---|---|---|\n",
        encoding="utf-8",
    )
    snapshot = build_observatory(ExportContext(repo_root=tmp_path, offline=True))
    assert snapshot.status == STATUS_EMPTY
    assert snapshot.data["tilt_table"]["rows"] == []
    assert "no §5 tilt table" in snapshot.note or "no tilt table" in snapshot.note


def test_no_unavailable_observatory_document_carries_a_measurement(tmp_path):
    """CONTRACT rule 5, exercised directly rather than only through the
    envelope's own constructor guard: an unavailable snapshot has nothing
    that looks like a fact about the world."""
    snapshot = build_observatory(ExportContext(repo_root=tmp_path, offline=True))
    assert snapshot.status == STATUS_UNAVAILABLE

    def numbers(value):
        if isinstance(value, bool) or isinstance(value, (int, float)):
            return [value]
        if isinstance(value, dict):
            out = []
            for v in value.values():
                out.extend(numbers(v))
            return out
        if isinstance(value, list):
            return [value] if value else []
        return []

    assert numbers(snapshot.data) == []


# --------------------------------------------------------------------------
# _regime_section — the journal's own three states
# --------------------------------------------------------------------------


class _FakeVerification:
    def __init__(self, ok=True, reason=""):
        self.ok = ok
        self.reason = reason


class _FakeJournal:
    def __init__(self, records=(), verify_ok=True, verify_reason="", records_error=None):
        self._records = records
        self._verify_ok = verify_ok
        self._verify_reason = verify_reason
        self._records_error = records_error

    def verify(self):
        return _FakeVerification(self._verify_ok, self._verify_reason)

    def records(self):
        if self._records_error is not None:
            raise self._records_error
        return self._records


def _fake_record(as_of, known_ts, label, confidence, explanation="x"):
    return SimpleNamespace(as_of=as_of, known_ts=known_ts, label=label,
                            confidence=confidence, explanation=explanation)


def test_regime_section_is_empty_on_a_never_written_journal():
    section = _regime_section(_FakeJournal(records=()))
    assert section["status"] == STATUS_EMPTY
    assert "no regime labels yet" in section["note"]


def test_regime_section_is_unavailable_on_a_broken_chain():
    section = _regime_section(_FakeJournal(verify_ok=False, verify_reason="chain break at seq 2"))
    assert section["status"] == STATUS_UNAVAILABLE
    assert "does not verify" in section["note"]
    assert "chain break at seq 2" in section["note"]


def test_regime_section_is_unavailable_on_an_unreadable_journal_naming_the_exception_type_only():
    section = _regime_section(_FakeJournal(records_error=ValueError("boom, /home/op/secret/path")))
    assert section["status"] == STATUS_UNAVAILABLE
    assert "ValueError" in section["note"]
    # CONTRACT rule 6, applied strictly for this journal by instruction: the
    # exception TYPE reaches the page, never the message it carried.
    assert "/home/" not in section["note"]
    assert "boom" not in section["note"]


def test_regime_section_is_live_on_the_latest_reading():
    as_of = _dt.datetime(2026, 9, 1, tzinfo=_dt.timezone.utc)
    known_ts = _dt.datetime(2026, 9, 1, 1, tzinfo=_dt.timezone.utc)
    record = _fake_record(as_of, known_ts, "vol_spike", 0.83, "vol_spike: x>=y")
    section = _regime_section(_FakeJournal(records=(record,)))
    assert section == {
        "status": STATUS_LIVE,
        "label": "vol_spike",
        "confidence": 0.83,
        "as_of": as_of.isoformat(),
        "known_ts": known_ts.isoformat(),
        "explanation": "vol_spike: x>=y",
    }


# --------------------------------------------------------------------------
# _hysteresis_section — SPEC §11's gate, cold-started from the journal alone
# --------------------------------------------------------------------------


def test_hysteresis_section_is_empty_with_no_records():
    section = _hysteresis_section((), persistence_days=5, min_days_between_rotations=14)
    assert section["status"] == STATUS_EMPTY
    assert section["persistence_days_required"] == 5
    assert section["min_days_between_rotations"] == 14


def test_hysteresis_section_reports_insufficient_persistence():
    records = [_fake_record(_dt.datetime(2026, 9, d, tzinfo=_dt.timezone.utc), None, "vol_spike", 0.8)
               for d in (10, 11, 12)]
    section = _hysteresis_section(records, persistence_days=5, min_days_between_rotations=14)
    assert section["status"] == STATUS_LIVE
    assert section["days_persisted"] == 3
    assert section["eligible_for_tilt"] is False
    assert section["candidate_regime"] == "vol_spike"
    # A best-effort calendar-day estimate, assuming the streak holds: two more
    # days needed from the latest reading (2026-09-12) lands on 2026-09-14.
    assert section["earliest_persistence_met_date"] == "2026-09-14"


def test_hysteresis_section_reports_eligibility_once_persistence_is_met():
    records = [_fake_record(_dt.datetime(2026, 9, d, tzinfo=_dt.timezone.utc), None, "vol_spike", 0.8)
               for d in range(10, 16)]
    section = _hysteresis_section(records, persistence_days=5, min_days_between_rotations=14)
    assert section["status"] == STATUS_LIVE
    assert section["days_persisted"] == 6
    assert section["eligible_for_tilt"] is True
    assert section["effective_regime"] == "vol_spike"
    assert "earliest_persistence_met_date" not in section


# --------------------------------------------------------------------------
# _counterfactual_section — a journal this exporter is ready for, not one it writes
# --------------------------------------------------------------------------


def test_counterfactual_section_is_empty_when_no_journal_file_exists(tmp_path):
    section = _counterfactual_section(tmp_path)
    assert section["status"] == STATUS_EMPTY
    assert section["series"] == []
    assert "no counterfactual journal yet" in section["note"]


def test_counterfactual_section_reads_a_journal_when_one_exists(tmp_path):
    path = tmp_path / COUNTERFACTUAL_JOURNAL_PATH
    path.parent.mkdir(parents=True)
    row = {
        "known_ts": "2026-09-01", "decision_ts": "2026-08-31",
        "dynamic_return": 0.01, "static_return": 0.005,
        "dynamic_equity": 1.01, "static_equity": 1.005, "dynamic_minus_static": 0.005,
    }
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    section = _counterfactual_section(tmp_path)
    assert section["status"] == STATUS_LIVE
    assert section["series"] == [row]
    assert section["gap"] == 0.005


def test_counterfactual_section_is_unavailable_on_malformed_json(tmp_path):
    path = tmp_path / COUNTERFACTUAL_JOURNAL_PATH
    path.parent.mkdir(parents=True)
    path.write_text("{ not json", encoding="utf-8")
    section = _counterfactual_section(tmp_path)
    assert section["status"] == STATUS_UNAVAILABLE
    assert "JSONDecodeError" in section["note"]
    assert section["series"] == []


def test_counterfactual_section_is_unavailable_on_a_row_missing_a_field(tmp_path):
    path = tmp_path / COUNTERFACTUAL_JOURNAL_PATH
    path.parent.mkdir(parents=True)
    row = {"known_ts": "2026-09-01", "decision_ts": "2026-08-31"}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    section = _counterfactual_section(tmp_path)
    assert section["status"] == STATUS_UNAVAILABLE
    assert section["series"] == []


def test_counterfactual_section_is_empty_when_the_journal_exists_with_no_rows(tmp_path):
    path = tmp_path / COUNTERFACTUAL_JOURNAL_PATH
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    section = _counterfactual_section(tmp_path)
    assert section["status"] == STATUS_EMPTY
    assert section["series"] == []
