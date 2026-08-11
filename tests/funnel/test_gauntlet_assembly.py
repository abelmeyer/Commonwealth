"""What the assembly reports honestly, and what it refuses to invent.

``funnel.assembly`` is where "not measured" has to stay "not measured". The
Prosecutor's charge set is built on the premise that a ``None`` in the dossier
is the absence of evidence rather than a neutral default
(``prosecutor.dossier``), so an assembly that filled in a plausible benchmark
Sharpe or a made-up gross edge would disarm the prosecution for free — and
would do it invisibly, on every run.
"""
from __future__ import annotations

import pytest

from tests.funnel.gauntlet_rig import (
    SpyStore,
    fake_registry,
    registered_manifest,
    synth_store,
)

from funnel.assembly import SLIPPAGE_MODEL, audit_gate, build_audit_client, git_state, plan


@pytest.fixture
def run_plan(tmp_path):
    registry, _ = fake_registry()
    return plan(
        registered_manifest(tmp_path), store=SpyStore(synth_store()), registry=registry
    )


# ---------------------------------------------------------------------------
# The one decision code must not make
# ---------------------------------------------------------------------------


def test_the_audit_gate_reports_without_constructing_anything(monkeypatch):
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    gate = audit_gate()
    assert gate.ready is False
    assert gate.tier == "cheap"  # SPEC §17: the cheap tier serves the checklist
    assert "LLMCLIENTS_LIVE_ENABLED" in gate.refusal
    assert "human decision" in gate.refusal


def test_building_an_audit_client_refuses_rather_than_returning_a_fake(monkeypatch):
    """The single most important refusal in this package.

    ``llmclients.build_client`` is the only place the live-call flag is
    enforced, and :func:`build_audit_client` must remain a pass-through to it —
    no default model, no fallback, no "skip the audit" branch.
    """
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    from llmclients.errors import LlmDisabledError

    with pytest.raises(LlmDisabledError):
        build_audit_client()


def test_the_gate_turns_ready_only_when_the_operator_turns_it_on(monkeypatch):
    monkeypatch.setenv("LLMCLIENTS_LIVE_ENABLED", "true")
    gate = audit_gate()
    assert gate.ready is True
    assert gate.model  # whichever cheap-tier model is configured


# ---------------------------------------------------------------------------
# Absences stay absences
# ---------------------------------------------------------------------------


def test_the_run_config_reports_the_cost_basis_and_nothing_it_did_not_measure(run_plan):
    config = run_plan.funnel_config()
    assert config.costs.net_of_costs is True
    assert config.costs.slippage_model == SLIPPAGE_MODEL
    # Not measured by this run — and therefore not claimed.
    assert config.costs.gross_edge_bps is None
    assert config.costs.cost_bps is None
    assert config.costs.capacity_estimate_usd is None
    assert config.benchmark_sharpe is None
    assert config.beta_to_benchmark is None


def test_the_declared_fill_model_says_what_it_actually_is(run_plan):
    """RULES §3 requires the fill model documented per run.

    ``sweep.SweepHarness`` builds its Engine without a fill model, so the run
    takes the Arena's default ``ImmediateFillModel`` — the optimistic bound,
    not the recorded-L2 queue simulation RULES §3 names for D1. The string
    must say so rather than let "recorded L2" be inferred from the cost side.
    """
    assert "ImmediateFillModel" in SLIPPAGE_MODEL
    assert "optimistic bound" in SLIPPAGE_MODEL
    assert "flat" not in SLIPPAGE_MODEL.lower()  # RULES §3's outright ban


def test_the_audit_prompt_context_never_carries_a_holdout_field(run_plan):
    """RULES §1: nothing holdout-shaped is rendered into an LLM prompt."""
    context = run_plan.funnel_config().extra_audit_context
    assert not any("holdout" in key.lower() for key in context)
    assert not any("holdout" in str(value).lower() for value in context.values())


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


def test_a_trial_can_always_name_the_commit_it_ran_at(run_plan):
    assert run_plan.git.sha
    assert run_plan.funnel_config().git_sha == run_plan.git.sha


def test_git_state_refuses_where_there_is_no_repository(tmp_path):
    with pytest.raises(RuntimeError) as exc:
        git_state(tmp_path)
    assert "reproduce" in str(exc.value)


# ---------------------------------------------------------------------------
# The sweep the plan would run
# ---------------------------------------------------------------------------


def test_the_sweep_runner_exposes_the_frames_the_data_door_audits(run_plan):
    """``TributeFunnel`` audits ``sweep_runner.frames``; a runner with none
    records the two-timestamp check as a graduation blocker instead of a pass,
    which would be a silently weaker run."""
    runner = run_plan.sweep_runner()
    assert runner.frames
    assert set(runner.frames) == set(run_plan.data.frames)


def test_the_embargo_is_never_shorter_than_the_label_horizon(run_plan):
    """SPEC §8 step 2's floor, checked at the seam rather than deep in a splitter."""
    runner = run_plan.sweep_runner()
    assert runner._embargo_bars >= runner._label_horizon_bars
