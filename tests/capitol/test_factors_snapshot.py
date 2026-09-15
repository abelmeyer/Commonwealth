"""``factors.json`` — SPEC §11 attribution, filed alongside the verdict it
never touches (D-010).

Same Supabase-fed shape as ``verdicts.json`` (unavailable with no
credentials, live otherwise), with one extra honesty rule specific to this
file: a verdict row is only a row here when ``funnel.attribution`` actually
filed an ``attribution`` object inside its ``stats`` JSON. A row with none —
the funnel halted before the sweep, or predates this track — is silently
absent, never backfilled with a fabricated ``ran: false``.
"""
from __future__ import annotations

from capitol.export.config import CapitolConfig
from capitol.export.local_sources import SourceUnavailable
from capitol.export.snapshots import ExportContext, build_factors
from tests.capitol import _schema
from tests.capitol.fakes import FakeSupabaseClient


def _ctx(root, rows, *, offline=False, credentials=True):
    config = (
        CapitolConfig(SUPABASE_URL="https://x.invalid", SUPABASE_SERVICE_KEY="k")
        if credentials
        else CapitolConfig()
    )
    return ExportContext(
        repo_root=root,
        offline=offline,
        config=config,
        client_factory=lambda cfg: FakeSupabaseClient({"verdicts": rows}),
    )


def _schema_check(snapshot, schemas_dir):
    _schema.assert_valid(
        snapshot.to_object({"generated_at_utc": "2026-09-15T00:00:00Z", "git_sha": "abc", "git_dirty": False}),
        _schema.load_schema(schemas_dir, "factors"),
        "factors.json",
    )


def test_no_credentials_is_unavailable_never_empty(tmp_path):
    snapshot = build_factors(_ctx(tmp_path, [], credentials=False))
    assert snapshot.status == "unavailable"
    assert snapshot.data == {"factors": []}
    assert "credentials" in snapshot.note.lower()


def test_offline_is_unavailable(tmp_path):
    snapshot = build_factors(_ctx(tmp_path, [], offline=True))
    assert snapshot.status == "unavailable"


def test_no_verdict_judged_yet_is_empty_with_a_distinct_note(tmp_path, schemas_dir):
    """The honest-empty case this track exists to prove: 'no tribute judged
    yet' must read differently from 'could not read the table'."""
    snapshot = build_factors(_ctx(tmp_path, []))
    assert snapshot.status == "empty"
    assert snapshot.data == {"factors": []}
    assert "no tribute has been judged" in snapshot.note.lower()
    _schema_check(snapshot, schemas_dir)


def test_a_verdict_with_no_attribution_object_is_silently_absent_not_backfilled(tmp_path, schemas_dir):
    """A verdict filed before this track existed, or one whose funnel halted
    before the sweep, carries no ``stats.attribution`` at all — that row must
    not appear here with an invented ``ran: false``."""
    rows = [
        {"tribute_id": "T-OLD", "judged_at": "2026-09-01T00:00:00Z", "stats": {"dsr": 0.5}},
        {"tribute_id": "T-NOSTATS", "judged_at": "2026-09-01T00:00:00Z"},
    ]
    snapshot = build_factors(_ctx(tmp_path, rows))
    assert snapshot.status == "empty"
    assert snapshot.data == {"factors": []}
    _schema_check(snapshot, schemas_dir)


def test_a_ran_true_row_projects_the_numeric_fields(tmp_path, schemas_dir):
    rows = [
        {
            "tribute_id": "T-0001",
            "judged_at": "2026-09-10T00:00:00Z",
            "stats": {
                "attribution": {
                    "ran": True,
                    "error": None,
                    "alpha": 0.0007,
                    "loadings": {"market": 0.9, "size": None, "momentum": 0.02, "carry": None},
                    "r_squared": 0.81,
                    "factor_contribution": {"market": 0.02, "size": None, "momentum": 0.001, "carry": None},
                    "residual_contribution": 0.0004,
                    "total_return": 0.021,
                    "n_periods": 55,
                    "is_repackaged_beta": True,
                }
            },
        }
    ]
    snapshot = build_factors(_ctx(tmp_path, rows))
    assert snapshot.status == "live"
    assert snapshot.data == {
        "factors": [
            {
                "tribute_id": "T-0001",
                "ran": True,
                "alpha": 0.0007,
                "loadings": {"market": 0.9, "momentum": 0.02},  # None loadings omitted
                "r_squared": 0.81,
                "factor_contribution": {"market": 0.02, "momentum": 0.001},
                "residual_contribution": 0.0004,
                "total_return": 0.021,
                "n_periods": 55,
                "is_repackaged_beta": True,
            }
        ]
    }
    _schema_check(snapshot, schemas_dir)


def test_a_ran_false_row_carries_only_the_error_never_a_fabricated_number(tmp_path, schemas_dir):
    rows = [
        {
            "tribute_id": "T-0002",
            "judged_at": "2026-09-11T00:00:00Z",
            "stats": {
                "attribution": {
                    "ran": False,
                    "error": "InsufficientDataError: factor_return_panel needs at least 2 assets, got 0",
                }
            },
        }
    ]
    snapshot = build_factors(_ctx(tmp_path, rows))
    assert snapshot.status == "live"
    assert snapshot.data == {
        "factors": [
            {
                "tribute_id": "T-0002",
                "ran": False,
                "error": "InsufficientDataError: factor_return_panel needs at least 2 assets, got 0",
            }
        ]
    }
    _schema_check(snapshot, schemas_dir)


def test_the_query_failing_is_unavailable_not_a_crash(tmp_path):
    class _Boom:
        def table(self, _name):
            raise RuntimeError("network down")

    ctx = ExportContext(
        repo_root=tmp_path,
        offline=False,
        config=CapitolConfig(SUPABASE_URL="https://x.invalid", SUPABASE_SERVICE_KEY="k"),
        client_factory=lambda cfg: _Boom(),
    )
    snapshot = build_factors(ctx)
    assert snapshot.status == "unavailable"
    assert snapshot.data == {"factors": []}
