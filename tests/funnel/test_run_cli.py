"""``python -m funnel.run`` — what it does, and everything it refuses to do.

Two of these matter more than the rest and are named to say so:

* :func:`test_a_dry_run_registers_no_trial` — the operator is promised a
  rehearsal of an irreversible act. A dry run that touched the counter would
  make the rehearsal itself the thing it was rehearsing for.
* :func:`test_a_real_run_without_an_audit_model_refuses_and_spends_nothing` —
  SPEC §8 step 1 is an LLM audit, and which model runs it is a human decision
  (CLAUDE.md). A gauntlet that silently skipped its own first gate would
  report a verdict no model ever looked at.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import funnel.assembly as assembly
import funnel.run as run_module
from funnel.rehearsal import audit_response
from funnel.run import (
    EXIT_COUNTER,
    EXIT_HOLDOUT,
    EXIT_MANIFEST_NOT_FOUND,
    EXIT_NO_BINDING,
    EXIT_NO_DATA,
    EXIT_NOT_READY,
    EXIT_OK,
    resolve_manifest,
)
from tests.funnel.gauntlet_rig import (
    REPO_ROOT,
    CountingAuditClient,
    SpyStore,
    fake_registry,
    registered_manifest,
    synth_store,
    unregistered_manifest,
)


@pytest.fixture(autouse=True)
def _live_calls_off(monkeypatch):
    """No test in this file may reach a live model, whatever the machine has set."""
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def rig(tmp_path):
    manifest = registered_manifest(tmp_path)
    store = SpyStore(synth_store())
    registry, mlflow = fake_registry()
    return manifest, store, registry, mlflow


def _run(argv, store, registry):
    return run_module.main(argv, store=store, registry=registry)


def _scripted(monkeypatch, response=None):
    client = CountingAuditClient(response if response is not None else audit_response())
    monkeypatch.setattr(assembly, "build_audit_client", lambda config=None: client)
    return client


# ---------------------------------------------------------------------------
# The rehearsal
# ---------------------------------------------------------------------------


def test_a_dry_run_registers_no_trial(rig, capsys):
    """THE central promise of --dry-run: the counter does not move.

    Registration IS the increment (``cornucopia.trials.register_trial``), so
    "no trial spent" means "no MLflow run created". Asserted against the
    counter fake directly rather than against a log line.
    """
    manifest, store, registry, mlflow = rig
    code = _run([str(manifest), "--dry-run"], store, registry)
    assert mlflow.runs == []
    assert registry.trial_count(family="microstructure", district="D1") == 0
    # Not READY here only because the step-1 audit has no model; the run
    # itself resolved end to end.
    assert code == EXIT_NOT_READY
    out = capsys.readouterr().out
    assert "DRY RUN — nothing was registered" in out


def test_a_dry_run_reports_the_window_the_cells_and_the_counter(rig, capsys):
    manifest, store, registry, _ = rig
    _run([str(manifest), "--dry-run"], store, registry)
    out = capsys.readouterr().out
    assert "9 cell(s)" in out
    assert "forward holdout" in out
    assert "trials in scope now        : 0  -> 9 after the run" in out
    assert "swept over [10, 20, 30]" in out
    # The terms of art are glossed for an operator learning the domain.
    assert "deflated Sharpe ratio" in out


def test_a_dry_run_is_ready_once_the_audit_model_is_configured(rig, monkeypatch, capsys):
    manifest, store, registry, mlflow = rig
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    code = _run([str(manifest), "--dry-run"], store, registry)
    assert code == EXIT_OK
    assert mlflow.runs == []  # still nothing spent
    assert "READY." in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The gate that is a human decision
# ---------------------------------------------------------------------------


def test_a_real_run_without_an_audit_model_refuses_and_spends_nothing(rig, capsys):
    """No model, no gauntlet — and the refusal arrives before any trial.

    ``llmclients.build_client`` raises; this command reports that, names the
    two env settings, and stops. It must not fall back to a fake, skip the
    stage, or choose a model.
    """
    manifest, store, registry, mlflow = rig
    code = _run([str(manifest), "--yes"], store, registry)
    assert code == EXIT_NOT_READY
    assert mlflow.runs == []
    err = capsys.readouterr().err
    assert "LLMCLIENTS_LIVE_ENABLED=true" in err
    assert "ANTHROPIC_API_KEY" in err
    assert "NO TRIAL WAS SPENT." in err


# ---------------------------------------------------------------------------
# The real walk
# ---------------------------------------------------------------------------


def test_a_real_run_walks_every_stage_and_spends_one_trial_per_cell(
    rig, tmp_path, monkeypatch, capsys
):
    manifest, store, registry, mlflow = rig
    client = _scripted(monkeypatch)
    out_dir = tmp_path / "out"

    code = _run([str(manifest), "--yes", "--out", str(out_dir)], store, registry)
    assert code == EXIT_OK

    assert len(mlflow.runs) == 9, "one MLflow trial per declared sweep cell"
    assert len(client.prompts) == 1, "the step-1 audit runs exactly once"

    record = json.loads((out_dir / "record.json").read_text())
    stages = {s["stage"]: s["outcome"] for s in record["stages"]}
    assert set(stages) == {
        "intake",
        "data_integrity",
        "audit",
        "sweep",
        "gauntlet",
        "prosecution",
        "verdict",
        "lifecycle",
    }
    assert stages["intake"] == "PASSED"
    assert stages["data_integrity"] == "PASSED"
    assert stages["audit"] == "PASSED"
    assert record["trial_count_before"] == 0
    assert record["trial_count_after"] == 9
    assert record["n_trials_registered"] == 9


def test_a_real_run_can_never_graduate_whatever_it_concludes(rig, tmp_path, monkeypatch):
    """``judged`` is the ceiling and the locked holdout is always outstanding."""
    manifest, store, registry, _ = rig
    _scripted(monkeypatch)
    out_dir = tmp_path / "out"
    _run([str(manifest), "--yes", "--out", str(out_dir)], store, registry)

    record = json.loads((out_dir / "record.json").read_text())
    assert record["can_graduate"] is False
    assert record["holdout"].startswith("not run")
    assert any("step 8" in blocker for blocker in record["graduation_blockers"])
    assert record["final_status"] in {"in_arena", "judged", "cryo", "graveyard", "draft"}
    assert record["final_status"] != "victor"


def test_the_memo_reference_on_the_record_resolves_to_a_written_file(
    rig, tmp_path, monkeypatch
):
    """SPEC §7's ``death.prosecutor_memo`` must point at something real."""
    manifest, store, registry, _ = rig
    _scripted(monkeypatch)
    out_dir = tmp_path / "out"
    _run([str(manifest), "--yes", "--out", str(out_dir)], store, registry)

    record = json.loads((out_dir / "record.json").read_text())
    refs = [a["ref"] for a in record["artifacts"]]
    assert refs
    for ref in refs:
        assert (out_dir / ref).exists(), ref
    death = record["death"]
    if death is not None:
        assert (out_dir / death["prosecutor_memo"]).exists()


def test_a_failing_step_one_audit_halts_before_the_sweep(rig, tmp_path, monkeypatch):
    """A confirmed lookahead finding stops the run — and spends no sweep trial.

    The audit is the second of the funnel's two gating stages; nothing after
    it can be run honestly once it reports a hard FAIL.
    """
    manifest, store, registry, mlflow = rig
    _scripted(monkeypatch, audit_response(lookahead="FAIL"))
    out_dir = tmp_path / "out"
    _run([str(manifest), "--yes", "--out", str(out_dir)], store, registry)

    assert mlflow.runs == [], "the sweep never ran, so no cell was registered"
    record = json.loads((out_dir / "record.json").read_text())
    stages = {s["stage"]: s["outcome"] for s in record["stages"]}
    assert stages["audit"] == "FAILED"
    assert stages["sweep"] == "SKIPPED"
    assert record["disposition"]["destination"] == "graveyard"


# ---------------------------------------------------------------------------
# Refusals, each with its own exit code
# ---------------------------------------------------------------------------


def test_an_unregistered_manifest_exits_at_the_holdout_and_names_the_fix(
    tmp_path, capsys
):
    manifest = unregistered_manifest(tmp_path)
    registry, mlflow = fake_registry()
    code = run_module.main(
        [str(manifest), "--dry-run"], store=synth_store(), registry=registry
    )
    assert code == EXIT_HOLDOUT
    assert mlflow.runs == []
    err = capsys.readouterr().err
    assert "python -m intake.register" in err
    assert "crystallizes the holdout dates" in err


def test_an_unbound_tribute_exits_with_its_own_reason(tmp_path, capsys):
    """T-0001 is implemented but needs a funding feed nobody records."""
    registry, mlflow = fake_registry()
    manifest = REPO_ROOT / "tributes" / "carry" / "T-0001-funding-carry-xs.md"
    code = run_module.main(
        [str(manifest), "--dry-run"], store=synth_store(), registry=registry
    )
    assert code == EXIT_NO_BINDING
    assert mlflow.runs == []
    assert "FUNDING feed" in capsys.readouterr().err


def test_an_unreadable_trial_counter_stops_before_any_data_is_read(tmp_path, capsys):
    """CLAUDE.md: if MLflow is down, do not run experiments — fix MLflow first."""

    class DeadRegistry:
        def trial_count(self, family=None, district=None):
            raise ConnectionError("no route to host")

    manifest = registered_manifest(tmp_path)
    store = SpyStore(synth_store())
    code = run_module.main([str(manifest), "--dry-run"], store=store, registry=DeadRegistry())
    assert code == EXIT_COUNTER
    assert store.reads == [], "data was read despite an unreadable counter"
    assert "trial counter is sacred" in capsys.readouterr().err


def test_a_missing_feed_exits_with_the_no_data_code(tmp_path, capsys):
    manifest = registered_manifest(tmp_path)
    registry, _ = fake_registry()
    code = run_module.main(
        [str(manifest), "--dry-run"],
        store=synth_store(symbols=("BTC-USD",)),
        registry=registry,
    )
    assert code == EXIT_NO_DATA
    assert "ETH-USD" in capsys.readouterr().err


def test_an_unknown_tribute_is_not_found(capsys):
    assert run_module.main(["T-9999", "--dry-run"]) == EXIT_MANIFEST_NOT_FOUND
    assert "no manifest with id" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


def test_a_tribute_id_resolves_to_the_manifest_that_declares_it():
    path = resolve_manifest("T-0002")
    assert path.name == "T-0002-order-flow-imbalance.md"


def test_a_path_resolves_to_itself(tmp_path):
    manifest = registered_manifest(tmp_path)
    assert resolve_manifest(str(manifest)) == Path(manifest)
