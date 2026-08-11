"""The credentialed path, exercised without credentials.

No machine can run this path today (nothing is registered), which is exactly
why it needs a test: code that ships untested because it "cannot be run yet"
gets its first exercise on the day the first verdict exists — the worst
possible day to discover the reader projects the wrong column.

The fake reproduces ``supabase-py``'s ``.table().select().order().execute()``
chain, so the reader is driven through its real call shape with no network.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from capitol.export.config import CapitolConfig, CredentialsNotConfigured
from capitol.export.readers import CapitolReader, build_client
from capitol.export.snapshots import GATE_ORDER, ExportContext, build_trials, build_verdicts
from tests.capitol.fakes import FakeSupabaseClient

VERDICT_ROWS = [
    {
        "id": 1,
        "tribute_id": "T-0001",
        "judged_at": "2026-09-01T12:00:00Z",
        "outcome": "no_graduation",
        "holdout_status": "not_run",
        "graduation_blocked_by": ["holdout locked (RULES §1)"],
        "dsr": 0.31,
        "pbo": 0.22,
        "n_trials": 41,
        "gates": [
            {"gate": "pbo", "status": "PASS", "threshold": 0.5},
            {"gate": "regimes", "status": "PASS"},
            {"gate": "dsr", "status": "PASS", "comparison": "0.31 > 0.0"},
        ],
        "internal_operator_note": "do not publish this",
    }
]

TRIAL_ROWS = [
    {"id": 1, "family": "carry", "district": "D1", "created_at": "2026-09-01T10:00:00Z"},
    {"id": 2, "family": "carry", "district": "D1", "created_at": "2026-09-02T10:00:00Z"},
    {"id": 3, "family": "momentum", "district": "D2", "created_at": "2026-09-03T10:00:00Z"},
]


def _context(tables):
    return ExportContext(
        repo_root=Path("."),
        offline=False,
        config=CapitolConfig(SUPABASE_URL="https://x.invalid", SUPABASE_SERVICE_KEY="k"),
        client_factory=lambda cfg: FakeSupabaseClient(tables),
    )


def test_build_client_refuses_before_importing_supabase():
    """A machine without the optional dependency must get a sentence it can act
    on, not an ImportError from three frames down."""
    with pytest.raises(CredentialsNotConfigured, match="SUPABASE_URL"):
        build_client(CapitolConfig(SUPABASE_URL=None, SUPABASE_SERVICE_KEY=None))


def test_the_reader_only_ever_selects():
    reader = CapitolReader(FakeSupabaseClient({"verdicts": VERDICT_ROWS, "trials": TRIAL_ROWS}))
    assert len(reader.verdicts()) == 1
    assert len(reader.trials()) == 3
    assert reader.tributes(status="graveyard") == []


def test_verdicts_project_known_columns_and_drop_the_rest():
    """A column added to the table later must not be published by default: a
    blanket copy is how an internal note lands on a page nobody re-reviewed."""
    snapshot = build_verdicts(_context({"verdicts": VERDICT_ROWS}))

    assert snapshot.status == "live"
    row = snapshot.data["verdicts"][0]
    assert row["tribute_id"] == "T-0001"
    assert row["outcome"] == "no_graduation"
    assert row["dsr"] == 0.31
    assert row["graduation_blockers"] == ["holdout locked (RULES §1)"]
    assert "internal_operator_note" not in row
    assert snapshot.as_of == "2026-09-01T12:00:00Z"


def test_gates_come_out_in_canonical_spec_order_with_their_step_numbers():
    """CONTRACT fixes the order because the Gauntlet Walk lights them in it.
    Emitting the database's row order would make the animation depend on an
    ORDER BY nobody wrote down."""
    row = build_verdicts(_context({"verdicts": VERDICT_ROWS})).data["verdicts"][0]
    names = [gate["gate"] for gate in row["gates"]]
    # Stored order was pbo, regimes, dsr; canonical order is dsr, pbo,
    # regime_splits — and ``regimes`` is renamed to CONTRACT's vocabulary.
    assert names == ["dsr", "pbo", "regime_splits"]
    assert [gate["spec_step"] for gate in row["gates"]] == [3, 4, 5]
    assert [GATE_ORDER.index(name) + 1 for name in names] == [3, 4, 5]


def test_an_unknown_gate_is_kept_rather_than_dropped():
    """An unrecognised gate is a pipeline change the reviewer must see, not one
    the dashboard should hide."""
    rows = [dict(VERDICT_ROWS[0], gates=[{"gate": "brand_new", "status": "PASS"}])]
    gates = build_verdicts(_context({"verdicts": rows})).data["verdicts"][0]["gates"]
    assert [gate["gate"] for gate in gates] == ["brand_new"]
    assert "spec_step" not in gates[0]


def test_an_absent_statistic_is_omitted_rather_than_zeroed():
    """CONTRACT marks dsr/pbo optional. A DSR of 0.0 and "the gate did not run"
    must never look the same."""
    rows = [{k: v for k, v in VERDICT_ROWS[0].items() if k not in ("dsr", "pbo")}]
    row = build_verdicts(_context({"verdicts": rows})).data["verdicts"][0]
    assert "dsr" not in row and "pbo" not in row


def test_a_readable_but_empty_table_is_empty_not_unavailable():
    """The distinction the whole exporter turns on, proven from the live path:
    we looked, and there was nothing."""
    snapshot = build_verdicts(_context({"verdicts": []}))
    assert snapshot.status == "empty"
    assert snapshot.data["verdicts"] == []
    assert "no tribute has been judged yet" in snapshot.note


def test_trials_counts_only_what_it_actually_read():
    snapshot = build_trials(_context({"trials": TRIAL_ROWS}))
    assert snapshot.status == "live"
    assert snapshot.data["global_n"] == 3
    assert snapshot.data["by_scope"] == [
        {"family": "carry", "district": "D1", "n": 2},
        {"family": "momentum", "district": "D2", "n": 1},
    ]


def test_a_readable_empty_trials_mirror_may_state_its_zero():
    """The counterpart to the unavailable case: once we HAVE looked, zero is a
    measurement and withholding it would be its own dishonesty."""
    snapshot = build_trials(_context({"trials": []}))
    assert snapshot.status == "empty"
    assert snapshot.data["global_n"] == 0


def test_a_query_that_raises_degrades_to_unavailable_not_to_zero():
    """A transient database error must not be reported as an empty tournament."""

    class ExplodingClient:
        def table(self, name):
            raise RuntimeError("connection reset")

    ctx = ExportContext(
        repo_root=Path("."),
        offline=False,
        config=CapitolConfig(SUPABASE_URL="https://x.invalid", SUPABASE_SERVICE_KEY="k"),
        client_factory=lambda cfg: ExplodingClient(),
    )
    snapshot = build_trials(ctx)
    assert snapshot.status == "unavailable"
    assert "global_n" not in snapshot.data
    assert "RuntimeError" in snapshot.note


def test_offline_beats_configured_credentials():
    """``--offline`` is a promise about the network, not a fallback."""
    ctx = ExportContext(
        repo_root=Path("."),
        offline=True,
        config=CapitolConfig(SUPABASE_URL="https://x.invalid", SUPABASE_SERVICE_KEY="k"),
        client_factory=lambda cfg: pytest.fail("an offline export opened a client"),
    )
    snapshot = build_verdicts(ctx)
    assert snapshot.status == "unavailable"
    assert "--offline" in snapshot.note
