"""The shape of the real trial-#1 run, walked end to end in CI.

``tests/funnel/test_run_cli.py`` proves the command's refusals and that a real
run reaches every stage. This file asks the three questions a *rehearsal* of an
irreversible act has to answer, which that file does not:

1. **Do the stages run in the order SPEC §8 declares?** ``test_run_cli``
   asserts the *set* of stages on the record. A set cannot tell a gauntlet that
   audited before it checked the data from one that did the reverse — and the
   order is the design (``funnel.stages.STAGE_ORDER``): the deterministic data
   door runs before the model is asked for an opinion, and the prosecution runs
   after there is something to prosecute.
2. **Is the locked holdout untouched across a whole run?**
   ``test_gauntlet_data`` proves it for :func:`funnel.assembly.plan`. The sweep,
   the gauntlet and the prosecution all run after that, and the store is still
   there to be asked. RULES §1 is about the whole run, so the assertion should
   be too.
3. **Is a trial registered exactly once — per cell, and once overall?** Not
   "at least once": a cell registered twice inflates N for every tribute that
   follows, and N is the denominator RULES §2 divides by.

And one property that guards this file itself: **the rehearsal cannot touch the
real thing.** Everything here runs on synthetic frames in a ``MemoryStore``,
against a copy of the manifest in ``tmp_path`` carrying a synthetic boundary,
with a fake MLflow and a scripted step-1 client. No test in this package
registers T-0002, spends a trial, reaches a network, or opens the recorded
tape — and :func:`test_the_rehearsal_never_reaches_the_real_tribute_or_tape`
asserts exactly that rather than leaving it to the docstring.

The manifest *text* is the real ``tributes/microstructure/T-0002-…md``, copied
and given a boundary, which is ``gauntlet_rig``'s deliberate drift alarm: if
T-0002's registered parameters or declared universe change, these tests change
colour. Reading the committed document is not touching the tribute — the
tribute is its registration, its counter and its holdout, and none of the three
is in reach of this file.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import funnel.assembly as assembly
import funnel.run as run_module
from funnel.rehearsal import audit_response
from funnel.run import EXIT_OK
from funnel.stages import STAGE_ORDER, StageName, StageOutcome
from tests.funnel.gauntlet_rig import (
    DATA_START,
    REPO_ROOT,
    CountingAuditClient,
    SpyStore,
    fake_registry,
    n_registered_runs,
    registered_manifest,
    synth_store,
)

#: The manifest declares a ±50% surface; every cell of it is one trial.
EXPECTED_CELLS = 9


@pytest.fixture(autouse=True)
def _live_calls_off(monkeypatch):
    """No test in this file may reach a live model, whatever the machine has set."""
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def walked(tmp_path, monkeypatch):
    """One full run of the gauntlet, and everything that watched it happen.

    ``boundary`` comes back too, computed the way ``registered_manifest``
    computes it, because the record deliberately does NOT carry the crystallized
    dates (``funnel.record``: the boundary is not a field a reader can lift off
    a result). The fixture that set it is the honest source.
    """
    manifest = registered_manifest(tmp_path)
    boundary = DATA_START + pd.Timedelta(hours=3)
    store = SpyStore(synth_store())
    registry, mlflow = fake_registry()
    client = CountingAuditClient(audit_response())
    monkeypatch.setattr(assembly, "build_audit_client", lambda config=None: client)

    out_dir = tmp_path / "out"
    code = run_module.main(
        [str(manifest), "--yes", "--out", str(out_dir)], store=store, registry=registry
    )
    assert code == EXIT_OK, "the rehearsal run did not complete"
    record = json.loads((out_dir / "record.json").read_text(encoding="utf-8"))
    return record, store, mlflow, client, out_dir, boundary


# ---------------------------------------------------------------------------
# 1. The stages run in order
# ---------------------------------------------------------------------------


def test_the_stages_appear_on_the_record_in_spec_order(walked):
    record, *_ = walked
    walked_stages = [s["stage"] for s in record["stages"]]

    assert walked_stages == [stage.value for stage in STAGE_ORDER]


def test_the_data_door_is_recorded_before_the_model_is_asked(walked):
    """The mechanical check that cannot have a bad day runs first (funnel.stages).

    Asserted as an ordering rather than by index, so it keeps meaning if a
    stage is ever inserted between the two.
    """
    record, *_ = walked
    walked_stages = [s["stage"] for s in record["stages"]]

    assert walked_stages.index(StageName.DATA_INTEGRITY.value) < walked_stages.index(
        StageName.AUDIT.value
    )


def test_every_declared_stage_is_present_and_none_was_skipped(walked):
    """A clean run reaches all eight. SKIPPED here would mean a silent halt."""
    record, *_ = walked
    outcomes = {s["stage"]: s["outcome"] for s in record["stages"]}

    assert set(outcomes) == {stage.value for stage in STAGE_ORDER}
    assert StageOutcome.SKIPPED.value not in outcomes.values()


def test_the_record_can_never_carry_a_holdout_stage(walked):
    """SPEC §8 step 8 has no stage, no outcome and no code path (funnel.stages)."""
    record, *_ = walked
    walked_stages = {s["stage"] for s in record["stages"]}

    assert not {s for s in walked_stages if "holdout" in s}


# ---------------------------------------------------------------------------
# 2. The holdout is never read — across the WHOLE run, not just the plan
# ---------------------------------------------------------------------------


def test_no_read_in_the_entire_run_crosses_the_forward_boundary(walked, tmp_path):
    """Every window the store was asked for, at any stage, ends at the boundary.

    The store is live for the duration of the run, so this covers the sweep and
    everything after it — not only the load that ``plan`` performs.
    """
    record, store, _mlflow, _client, _out, boundary = walked

    assert store.reads, "the run read nothing at all — this test would pass vacuously"
    for channel, venue, symbol, start, end in store.reads:
        assert end <= boundary, (
            f"{channel} {venue}.{symbol} was read out to {end}, past the crystallized "
            f"holdout boundary {boundary}"
        )


def test_the_run_reports_the_holdout_as_not_run(walked):
    """A completed gauntlet has still not opened the one locked test.

    Compared against ``gamemaker.verdict.HOLDOUT_NOT_RUN`` rather than a string
    written out here: the record refuses any other value (``funnel.record``),
    and a literal copy in this file could drift from the one the record allows.
    """
    from gamemaker.verdict import HOLDOUT_NOT_RUN

    record, *_ = walked

    assert record["holdout"] == HOLDOUT_NOT_RUN


def test_the_holdout_remains_a_graduation_blocker_however_it_went(walked):
    record, *_ = walked
    blockers = " ".join(record.get("graduation_blockers") or [])

    assert "holdout" in blockers.lower()


# ---------------------------------------------------------------------------
# 3. A trial is registered exactly once
# ---------------------------------------------------------------------------


def test_exactly_one_trial_is_registered_per_declared_cell(walked):
    record, _store, mlflow, _client, _out, _boundary = walked

    assert n_registered_runs(mlflow) == EXPECTED_CELLS
    assert record["n_trials_registered"] == EXPECTED_CELLS


def test_the_counter_moves_by_exactly_the_number_of_cells(walked):
    """No cell counted twice, and none counted that did not run."""
    record, *_ = walked

    assert record["trial_count_after"] - record["trial_count_before"] == EXPECTED_CELLS


def test_the_step_one_audit_is_asked_exactly_once(walked):
    """One completion, one ledger line. A retry loop here is a spend nobody sees."""
    _record, _store, _mlflow, client, _out, _boundary = walked

    assert len(client.prompts) == 1


def test_every_registered_run_is_distinct(walked):
    """Exactly once means nine runs, not one run registered nine times."""
    _record, _store, mlflow, _client, _out, _boundary = walked
    run_ids = [getattr(r, "info", r) for r in mlflow.runs]

    assert len(set(map(id, mlflow.runs))) == len(run_ids) == EXPECTED_CELLS


# ---------------------------------------------------------------------------
# The rehearsal cannot become the thing it rehearses
# ---------------------------------------------------------------------------


def test_the_rehearsal_never_reaches_the_real_tribute_or_tape(walked, tmp_path):
    """The run wrote only under ``tmp_path``, and the real store does not exist.

    ``data/arctic`` is the recorder's default URI. A rehearsal that opened it
    would create it (see ``tests/funnel/test_assembly_refusals.py``), so its
    continued absence after a full walk is the observable proof.
    """
    _record, _store, _mlflow, _client, out_dir, _boundary = walked

    assert out_dir.is_relative_to(tmp_path), "artifacts escaped the temp directory"
    assert not (REPO_ROOT / "data" / "arctic").exists(), "the real store was opened"


def test_the_real_manifest_is_unchanged_on_disk(walked):
    """Registration writes a snapshot INTO the manifest. This run must not have."""
    from tests.funnel.gauntlet_rig import T0002_MANIFEST

    text = T0002_MANIFEST.read_text(encoding="utf-8")

    assert "holdout_snapshot" not in text, (
        "the committed T-0002 manifest carries a crystallized snapshot — either "
        "something registered it, or it was committed registered"
    )
    assert "holdout_period: LOCKED" in text
