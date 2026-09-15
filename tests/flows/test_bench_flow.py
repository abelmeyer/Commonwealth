"""The Bench loop (SPEC §9, D-098): the daily job ``bench/`` deliberately
does not schedule for itself.

``bench/`` is real and fully tested (tests/bench/), so these tests build real
``ShadowDay``/``ExitPolicy`` objects and real ``ShadowPerformance``/
``BenchReview`` results rather than faking an already-built package. Only the
two genuinely-unbuilt pieces are faked — the roster of currently-benched
tributes, and where the shadow journal lives — mirroring how
tests/flows/test_warden.py treats ``lifecycle``.

Nothing here imports ``prefect``, and nothing in this suite writes to a real
journal: the loop only ever READS ``bench/``.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from bench.errors import ShadowJournalError
from bench.exit import RECOMMEND_CONTINUE, RECOMMEND_EXIT, RECOMMEND_INSUFFICIENT, RECOMMEND_REPROMOTION
from flows.artifacts import ArtifactStore
from flows.bench_flow import (
    ARTIFACT_NAME,
    BENCH_LOOP,
    BenchFlowConfig,
    BenchRunError,
    default_dependencies,
    review_batch,
    run_once,
    _run_cli,
)
from tests.flows.fakes import (
    FakeAlerter,
    FakeArtifactSink,
    FakeBenchRoster,
    FakeShadowRecordSource,
    RaisingBenchRoster,
    an_exit_policy,
    consecutive_days,
    fixed_clock,
)

LOSING = consecutive_days(10, per_day=-50.0, tribute_id="T-loser")
WINNING = consecutive_days(10, per_day=+50.0, tribute_id="T-winner")
MIDDLING = consecutive_days(10, per_day=+1.0, tribute_id="T-middling")


def _source(**days):
    return FakeShadowRecordSource(days)


def test_module_declares_its_metadata():
    assert BENCH_LOOP.name == "bench-shadow-review"
    assert BENCH_LOOP.schedule == "0 5 * * *"  # daily, before the 07:00 morning report
    assert set(BENCH_LOOP.depends_on) == {"recorder-health", "nightly-qc"}


# -- the review itself, delegated to bench/ ----------------------------------


def test_a_losing_record_under_a_stated_policy_proposes_an_exit_and_alerts():
    alerter = FakeAlerter()

    result = run_once(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        alerter,
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )

    outcome = result.outcomes[0]
    assert outcome.status == "reviewed"
    assert outcome.recommendation == RECOMMEND_EXIT
    assert outcome.review.proposal.to_status == "graveyard"  # no ConditionalExplanation
    assert outcome.review.proposal.cause == "shadow_refuted"
    assert result.exits_proposed == ("T-loser",)

    decision_alert = next(a for a in alerter.sent if a["title"].startswith("Bench: a human"))
    assert "a human decides" in decision_alert["message"]


def test_a_winning_record_supports_re_promotion_and_a_middling_one_continues():
    result = run_once(
        FakeBenchRoster(["T-winner", "T-middling"]),
        _source(**{"T-winner": WINNING, "T-middling": MIDDLING}),
        FakeAlerter(),
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )

    by_id = {o.tribute_id: o for o in result.outcomes}
    assert by_id["T-winner"].recommendation == RECOMMEND_REPROMOTION
    assert by_id["T-middling"].recommendation == RECOMMEND_CONTINUE
    assert result.repromotions_supported == ("T-winner",)
    assert result.exits_proposed == ()


def test_a_short_record_is_insufficient_evidence_not_a_verdict():
    short = consecutive_days(2, per_day=-500.0, tribute_id="T-loser")

    result = run_once(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": short}),
        FakeAlerter(),
        policy=an_exit_policy(min_shadow_days=5),
        clock=fixed_clock(),
    )

    assert result.outcomes[0].recommendation == RECOMMEND_INSUFFICIENT
    assert result.exits_proposed == ()


def test_a_benched_tribute_with_no_record_is_no_evidence_not_flat_performance():
    result = run_once(
        FakeBenchRoster(["T-fresh"]),
        _source(),
        FakeAlerter(),
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )

    outcome = result.outcomes[0]
    assert outcome.status == "no_record"
    assert outcome.shadow_days == 0
    assert outcome.recommendation is None
    assert "no evidence either way" in outcome.detail


# -- D-098: no default threshold, ever ---------------------------------------


def test_without_an_operator_policy_the_record_is_kept_and_no_verdict_is_formed():
    store = FakeArtifactSink()

    result = review_batch(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        FakeAlerter(),
        policy=None,
        store=store,
        clock=fixed_clock(),
    )

    outcome = result.outcomes[0]
    assert outcome.status == "recorded"
    assert outcome.recommendation is None
    assert outcome.shadow_days == 10
    assert "no operator ExitPolicy stated" in outcome.detail
    # the evidence is still written down, which is the point
    data = store.only()["data"]
    assert data["policy_stated"] is False
    assert data["tributes"][0]["performance"]["cumulative_net_pnl"] == -500.0
    assert "D-098" in data["policy_absent_because"]


def test_the_module_defines_no_default_exit_policy_anywhere():
    """A convenience default here would re-introduce exactly what D-098 keeps
    out of ``bench/`` — a threshold nobody signed for."""
    source = Path("flows/bench_flow.py").read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            assert name != "ExitPolicy", "flows/bench_flow.py constructs an ExitPolicy"


# -- per-tribute isolation ----------------------------------------------------


def test_one_unreadable_record_cannot_hide_the_other_tributes_outcomes():
    alerter = FakeAlerter()
    source = FakeShadowRecordSource(
        {"T-winner": WINNING, "T-loser": LOSING},
        raises_for={"T-broken": ShadowJournalError("hash chain broken at line 12")},
    )

    result = run_once(
        FakeBenchRoster(["T-winner", "T-broken", "T-loser"]),
        source,
        alerter,
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )

    by_id = {o.tribute_id: o for o in result.outcomes}
    assert by_id["T-broken"].status == "refused"
    assert "hash chain broken" in by_id["T-broken"].detail
    assert by_id["T-winner"].recommendation == RECOMMEND_REPROMOTION
    assert by_id["T-loser"].recommendation == RECOMMEND_EXIT
    assert source.asked_for == ["T-winner", "T-broken", "T-loser"]  # every tribute got its turn

    refusal_alert = next(a for a in alerter.sent if "refused" in a["title"])
    assert refusal_alert["severity"] == "error"
    assert "not evidence of poor performance" in refusal_alert["message"]


def test_a_refused_record_is_not_a_hard_failure_but_an_unexpected_error_is():
    """The same split as warden/mentor: bench/ refusing to read a record is
    bench/ doing its job; a ``ZeroDivisionError`` is a bug."""
    refused = run_once(
        FakeBenchRoster(["T-broken"]),
        FakeShadowRecordSource({}, raises_for={"T-broken": ShadowJournalError("unreadable")}),
        FakeAlerter(),
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )
    assert refused.ok and refused.refused == ("T-broken",)

    with pytest.raises(BenchRunError) as excinfo:
        run_once(
            FakeBenchRoster(["T-winner", "T-bug"]),
            FakeShadowRecordSource(
                {"T-winner": WINNING}, raises_for={"T-bug": ZeroDivisionError("bug")}
            ),
            FakeAlerter(),
            policy=an_exit_policy(),
            clock=fixed_clock(),
        )

    result = excinfo.value.result
    assert result.failed == ("T-bug",)
    # the healthy tribute was still reviewed before the run failed
    assert result.outcomes[0].recommendation == RECOMMEND_REPROMOTION


def test_a_roster_that_cannot_be_read_propagates_rather_than_reporting_an_empty_bench():
    with pytest.raises(RuntimeError, match="lifecycle status store unreachable"):
        run_once(RaisingBenchRoster(), _source(), FakeAlerter(), clock=fixed_clock())


# -- the record survives the run ---------------------------------------------


def test_the_review_is_persisted_with_the_memo_the_operator_would_read():
    store = FakeArtifactSink()

    result = run_once(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        FakeAlerter(),
        policy=an_exit_policy(),
        store=store,
        clock=fixed_clock(),
    )

    written = store.only()
    assert written["name"] == ARTIFACT_NAME
    assert written["status"] == "live"
    data = written["data"]
    assert data["date"] == "2026-08-07"
    assert data["exits_proposed"] == ["T-loser"]
    assert data["policy"]["set_by"] == "test-operator"

    tribute = data["tributes"][0]
    assert tribute["exit_proposal"]["to_status"] == "graveyard"
    assert "shadow" in tribute["memo"].lower()
    assert tribute["performance"]["evidence_basis"].startswith("shadow days only")
    assert result.persisted_path is not None


def test_the_artifact_can_never_read_as_a_transition_that_happened():
    """THE claim of this track's Bench half. ``bench/`` proposes and a human
    disposes; a durable file that could be read as "the tribute was moved to
    the graveyard" would be worse than no file."""
    store = FakeArtifactSink()

    run_once(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        FakeAlerter(),
        policy=an_exit_policy(),
        store=store,
        clock=fixed_clock(),
    )

    data = store.only()["data"]
    assert data["action_taken"].startswith("none:")
    assert data["tributes"][0]["action_taken"].startswith("none:")
    assert data["tributes"][0]["exit_proposal"]["requires_human_decision"] is True

    # bench/'s own memo discusses the transition it did NOT make, so the
    # scan below runs over the structured fields only; the memo is checked
    # for its own explicit denial instead.
    assert "no status changed" in data["tributes"][0]["memo"].lower()
    structured = dict(data)
    structured.pop("rendered_report")
    structured["tributes"] = [
        {k: v for k, v in t.items() if k != "memo"} for t in structured["tributes"]
    ]
    text = json.dumps(structured).lower()
    for forbidden in ("transitioned", "was moved to", "status changed", "exit applied"):
        assert forbidden not in text


def test_a_statistic_that_could_not_be_computed_is_omitted_not_zeroed():
    """One shadow day has no daily stdev and therefore no Sharpe. Writing
    ``0.0`` would read as "no volatility"; ``null`` reads as a number that
    exists. Both are lies, so the key is absent (capitol/CONTRACT.md §5)."""
    store = FakeArtifactSink()

    review_batch(
        FakeBenchRoster(["T-oneday"]),
        _source(**{"T-oneday": consecutive_days(1, per_day=0.0, tribute_id="T-oneday")}),
        FakeAlerter(),
        store=store,
        clock=fixed_clock(),
    )

    performance = store.only()["data"]["tributes"][0]["performance"]
    assert performance["days"] == 1
    assert "sharpe_daily" not in performance
    assert "stdev_daily_pnl" not in performance
    assert "hit_rate" not in performance["derived"]  # no decided day either


def test_an_empty_bench_is_recorded_as_empty_with_a_note_never_live():
    store = FakeArtifactSink()

    review_batch(FakeBenchRoster([]), _source(), FakeAlerter(), store=store, clock=fixed_clock())

    written = store.only()
    assert written["status"] == "empty"
    assert "no tribute is on the Bench" in written["note"]


def test_a_bench_with_tributes_but_no_records_is_empty_for_a_different_stated_reason():
    store = FakeArtifactSink()

    review_batch(
        FakeBenchRoster(["T-fresh"]), _source(), FakeAlerter(), store=store, clock=fixed_clock()
    )

    written = store.only()
    assert written["status"] == "empty"
    assert "none with a recorded shadow day" in written["note"]


def test_a_failed_write_is_alerted_and_surfaced(tmp_path):
    alerter = FakeAlerter()

    result = review_batch(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        alerter,
        policy=an_exit_policy(),
        store=FakeArtifactSink(raises=OSError("read-only file system")),
        clock=fixed_clock(),
    )

    assert result.persisted_path is None
    assert "read-only file system" in result.persist_error
    assert "The bench review NOT recorded" in [a["title"] for a in alerter.sent]


def test_end_to_end_against_the_real_store_on_disk(tmp_path):
    result = run_once(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        FakeAlerter(),
        policy=an_exit_policy(),
        store=ArtifactStore(tmp_path),
        clock=fixed_clock(),
    )

    envelope = json.loads(Path(result.persisted_path).read_text(encoding="utf-8"))
    assert envelope["name"] == ARTIFACT_NAME
    assert envelope["data"]["exits_proposed"] == ["T-loser"]


# -- alerts on outcome, one-way ----------------------------------------------


def test_every_run_alerts_its_outcome_even_when_nothing_happened():
    alerter = FakeAlerter()

    review_batch(FakeBenchRoster([]), _source(), alerter, clock=fixed_clock())

    assert [a["title"] for a in alerter.sent] == ["Bench review"]
    assert alerter.sent[0]["severity"] == "info"
    assert "0 benched tribute(s)" in alerter.sent[0]["message"]


def test_the_rendered_report_says_what_the_loop_did_not_do():
    result = review_batch(
        FakeBenchRoster(["T-loser"]),
        _source(**{"T-loser": LOSING}),
        FakeAlerter(),
        policy=an_exit_policy(),
        clock=fixed_clock(),
    )

    text = result.render()
    assert "exit_proposed" in text
    assert "a human decides every exit" in text


# -- python -m flows.bench_flow (deploy/commonwealth-bench.{service,timer}) --


def test_bench_flow_config_reads_the_documented_environment_variables(monkeypatch):
    monkeypatch.setenv("BENCH_JOURNAL_PATH", "data/somewhere-else/shadow.jsonl")
    monkeypatch.setenv("BENCH_SLACK_WEBHOOK_URL", "https://example.invalid/hook")

    config = BenchFlowConfig()

    assert str(config.journal_path) == "data/somewhere-else/shadow.jsonl"
    assert config.slack_webhook_url == "https://example.invalid/hook"


def test_bench_flow_config_ignores_unrelated_environment_variables(monkeypatch):
    monkeypatch.setenv("RECONCILE_SLACK_WEBHOOK_URL", "https://example.invalid/other-hook")
    monkeypatch.delenv("BENCH_JOURNAL_PATH", raising=False)

    config = BenchFlowConfig()  # must not raise on the unrelated (extra="ignore") variable

    assert str(config.journal_path) == "data/bench/shadow.jsonl"


def test_default_dependencies_without_a_config_still_builds_the_documented_defaults():
    """Backward compatible: ``flows.deploy.build_deployments`` calls
    ``default_dependencies()`` with no arguments."""
    deps = default_dependencies()

    with pytest.raises(NotImplementedError):
        deps["roster"].benched_tributes()
    assert deps["policy"] is None
    assert deps["alerter"] is not None and deps["store"] is not None


def test_cli_reports_nothing_to_do_and_exits_2_when_the_bench_is_empty():
    deps = {
        "roster": FakeBenchRoster([]),
        "record_source": _source(),
        "alerter": FakeAlerter(),
        "policy": None,
        "store": None,
    }

    code, line = _run_cli(deps)

    assert code == 2
    assert "nothing to do" in line
    assert "no tribute is on the Bench" in line


def test_cli_runs_and_exits_0_when_at_least_one_tribute_has_a_shadow_record():
    deps = {
        "roster": FakeBenchRoster(["T-winner"]),
        "record_source": _source(**{"T-winner": WINNING}),
        "alerter": FakeAlerter(),
        "policy": an_exit_policy(),
        "store": None,
    }

    code, line = _run_cli(deps, reviewed_on="2026-09-15")

    assert code == 0
    assert line.startswith("bench flow done:")
    assert "1 benched tribute" in line


def test_cli_exits_1_and_says_why_when_the_production_roster_is_unbuilt():
    """The honest state today: :func:`default_dependencies`'s roster is a
    loud ``NotImplementedError`` placeholder (no lifecycle status store
    exists yet), so the CLI must fail loudly rather than reporting an empty
    Bench."""
    deps = default_dependencies()

    code, line = _run_cli(deps)

    assert code == 1
    assert line.startswith("bench flow FAILED:")
    assert "does not exist in this repo yet" in line


def test_cli_exits_1_and_says_why_on_an_unexpected_per_tribute_failure():
    deps = {
        "roster": FakeBenchRoster(["T-bug"]),
        "record_source": FakeShadowRecordSource({}, raises_for={"T-bug": ZeroDivisionError("bug")}),
        "alerter": FakeAlerter(),
        "policy": an_exit_policy(),
        "store": None,
    }

    code, line = _run_cli(deps)

    assert code == 1
    assert line.startswith("bench flow FAILED:")
    assert "T-bug" in line


def test_main_help_does_not_touch_any_real_dependency(capsys):
    """``argparse`` is wired: ``--help`` exits 0 without calling
    :func:`default_dependencies` (and therefore without needing a real
    lifecycle store, journal, or Slack webhook)."""
    import flows.bench_flow as bench_flow_module

    with pytest.raises(SystemExit) as excinfo:
        bench_flow_module._main(["--help"])

    assert excinfo.value.code == 0
    assert "--reviewed-on" in capsys.readouterr().out


# -- structural proof: this loop never moves capital or transitions anything --


FORBIDDEN_CALL_NAMES = (
    "submit_order",
    "place_order",
    "cancel_order",
    "transition",
    "to_cryo_record",
    "to_death_record",
    "revive",
    "insert",
    "update",
    "upsert",
    "delete",
    "rpc",
)


def test_bench_flow_module_contains_no_capital_moving_or_transitioning_calls():
    source = Path("flows/bench_flow.py").read_text()
    hits = [
        name
        for name in FORBIDDEN_CALL_NAMES
        if f".{name}(" in source or f" {name}(" in source or f"\n{name}(" in source
    ]
    assert hits == [], (
        f"flows/bench_flow.py calls {hits}; this loop reads shadow records and files memos. "
        "Applying an exit is somebody else's code and a human's decision."
    )


def _is_main_guard(node: ast.stmt) -> bool:
    """``if __name__ == "__main__":`` — the one top-level ``If`` this module
    is allowed, since it runs no code at import time and only dispatches to
    :func:`flows.bench_flow._main` when executed as ``python -m
    flows.bench_flow`` (the CLI ``deploy/commonwealth-bench.service`` runs)."""
    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )


def test_bench_flow_defines_no_module_level_side_effects():
    allowed = (
        ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
        ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Expr, ast.Pass,
    )
    tree = ast.parse(Path("flows/bench_flow.py").read_text())
    for node in tree.body:
        if _is_main_guard(node):
            continue
        assert isinstance(node, allowed), (
            f"flows/bench_flow.py has a top-level {type(node).__name__} statement"
        )
