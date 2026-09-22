"""The DSR standing re-check (RULES §2, D-137's C22).

``gamemaker.deflation`` is real and fixed math (CLAUDE.md: never reimplement
it), so these tests build a genuine returns series and let
``gamemaker.deflation.deflated_sharpe_ratio`` compute the real DSR at two
different trial counts — the same function
``flows.dsr_recheck_flow._recheck_one`` calls. Only the two genuinely-unbuilt
pieces are faked: where a judged tribute's stored verdict comes from, and
where the current trial count comes from (mirroring how every other loop in
this package fakes only its unbuilt seams).

The synthetic returns below (seed 3, n=30, sr_variance=0.02) were chosen so
that ``gamemaker.deflation.deflated_sharpe_ratio`` genuinely returns DSR ≈
0.91 at N=3 and DSR ≈ 0.61 at N=40 — a real crossing of the 0.80 bar, not an
asserted one.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from flows.artifacts import ArtifactStore
from flows.contracts import utc_now
from flows.dsr_recheck_flow import (
    ARTIFACT_NAME,
    DSR_RECHECK_LOOP,
    PREDICATE_METRIC,
    REASON_DSR_DECAY,
    DsrRecheckError,
    default_dependencies,
    recheck_batch,
    run_once,
    _run_cli,
)
from gamemaker.deflation import PASS_BAR
from tests.flows.fakes import FakeAlerter, FakeArtifactSink, fixed_clock

# Real returns; the real gamemaker.deflation math produces DSR ~0.91 at N=3
# and ~0.61 at N=40 for these (see this module's docstring).
DECAYING_RETURNS = [
    0.020762, -0.019064, 0.006702, -0.00184, -0.000843, 0.001211, -0.014422,
    0.00107, -0.004417, 0.03187, 0.005035, 2.4e-05, 0.000642, -0.002709,
    -0.006063, -0.000307, 0.007255, 0.001012, 0.011377, 0.001348, 0.003289,
    0.016473, 0.007802, -0.001298, 0.001495, 0.007762, 0.019845, 0.000743,
    0.000969, 0.011763,
]
SR_VARIANCE = 0.02
DSR_AT_JUDGMENT = 0.9101
N_AT_JUDGMENT = 3
N_TODAY_DECAYED = 40
N_TODAY_STILL_CLEARS = 3  # same scope, no new trials since judgment


def _row(tribute_id, *, n_trials=N_AT_JUDGMENT, dsr=DSR_AT_JUDGMENT, returns=DECAYING_RETURNS,
         sr_variance=SR_VARIANCE, family="carry", district="D1"):
    row = {
        "tribute_id": tribute_id,
        "family": family,
        "district": district,
        "n_trials": n_trials,
        "dsr": dsr,
        "dsr_detail": {"sr_variance": sr_variance} if sr_variance is not None else {},
        "returns": returns,
    }
    return row


class FakeJudgedTributeSource:
    def __init__(self, rows):
        self._rows = list(rows)

    def judged_tributes(self):
        return list(self._rows)


class FakeScopedTrialCounter:
    """``counts`` maps (family, district) -> N. Missing scope raises, matching
    a real registry asked about a scope it has never seen."""

    def __init__(self, counts, raises_for=frozenset()):
        self._counts = dict(counts)
        self._raises_for = set(raises_for)

    def trial_count(self, *, family, district):
        if family in self._raises_for:
            raise RuntimeError(f"trial counter unreachable for {family}/{district}")
        return self._counts[(family, district)]


class FakeLifecycleSink:
    def __init__(self):
        self.recorded = []

    def record_transition(self, tribute_id, from_status, to_status, *, reason, actor):
        self.recorded.append(
            {
                "tribute_id": tribute_id,
                "from_status": from_status,
                "to_status": to_status,
                "reason": reason,
                "actor": actor,
            }
        )


def test_module_declares_its_metadata():
    assert DSR_RECHECK_LOOP.name == "dsr-standing-recheck"
    assert DSR_RECHECK_LOOP.schedule == "30 4 * * *"
    assert "nightly-warden" in DSR_RECHECK_LOOP.depends_on


# -- (a) recompute against the real math: decays and is frozen, or still clears --


def test_a_tribute_whose_bar_rose_past_it_decays_and_is_frozen():
    source = FakeJudgedTributeSource([_row("T-0002")])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    sink = FakeLifecycleSink()
    alerter = FakeAlerter()

    result = run_once(
        source, counter, alerter, lifecycle_sink=sink, clock=fixed_clock()
    )

    outcome = result.outcomes[0]
    assert outcome.status == "decayed"
    assert outcome.still_clears is False
    assert outcome.dsr_today is not None and outcome.dsr_today < PASS_BAR
    assert outcome.frozen is True
    assert result.decayed == ("T-0002",)
    assert result.frozen == ("T-0002",)

    assert sink.recorded == [
        {
            "tribute_id": "T-0002",
            "from_status": "judged",
            "to_status": "cryo",
            "reason": REASON_DSR_DECAY,
            "actor": "warden",
        }
    ]

    freeze_alert = next(a for a in alerter.sent if "no longer clear" in a["title"])
    assert "dsr_decay" in freeze_alert["message"]
    assert "manifest edit" in freeze_alert["message"]


def test_a_tribute_whose_bar_did_not_move_past_it_still_clears_and_is_not_frozen():
    source = FakeJudgedTributeSource([_row("T-0003")])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_STILL_CLEARS})
    sink = FakeLifecycleSink()
    alerter = FakeAlerter()

    result = run_once(source, counter, alerter, lifecycle_sink=sink, clock=fixed_clock())

    outcome = result.outcomes[0]
    assert outcome.status == "clears"
    assert outcome.still_clears is True
    assert outcome.dsr_today >= PASS_BAR
    assert outcome.frozen is False
    assert result.decayed == ()
    assert result.frozen == ()
    assert sink.recorded == []
    assert not any("no longer clear" in a["title"] for a in alerter.sent)


def test_the_revival_predicate_is_stated_and_the_manifest_edit_is_flagged_not_applied():
    """This module never edits a manifest (D-155: pre-registration lives in
    git). It records the lifecycle transition and says, in the alert, that a
    human still has to commit the predicate before the Warden can see it."""
    source = FakeJudgedTributeSource([_row("T-0002")])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    sink = FakeLifecycleSink()
    alerter = FakeAlerter()

    result = run_once(source, counter, alerter, lifecycle_sink=sink, clock=fixed_clock())

    row = result.outcomes[0].as_record()
    assert row["frozen"] is True
    freeze_alert = next(a for a in alerter.sent if "no longer clear" in a["title"])
    assert PREDICATE_METRIC in freeze_alert["message"]


def test_with_no_lifecycle_sink_the_transition_is_still_validated_and_reported():
    """A transition is validated (lifecycle.states.transition, a real legality
    check) even with nowhere to persist it — a caller running this loop
    without Supabase wiring still learns which tributes decayed."""
    source = FakeJudgedTributeSource([_row("T-0002")])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    alerter = FakeAlerter()

    result = run_once(source, counter, alerter, clock=fixed_clock())

    outcome = result.outcomes[0]
    assert outcome.status == "decayed"
    assert outcome.frozen is False  # nothing to persist to
    assert REASON_DSR_DECAY in outcome.detail


# -- (b) fail-closed: missing N or unreadable returns is reported, never re-scored --


def test_missing_returns_is_reported_and_exit_1_nothing_moved():
    source = FakeJudgedTributeSource([_row("T-0004", returns=None)])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    sink = FakeLifecycleSink()
    alerter = FakeAlerter()

    with pytest.raises(DsrRecheckError) as excinfo:
        run_once(source, counter, alerter, lifecycle_sink=sink, clock=fixed_clock())

    result = excinfo.value.result
    assert result.unreadable == ("T-0004",)
    assert result.decayed == ()
    assert result.frozen == ()
    assert sink.recorded == []  # nothing moved
    assert not result.ok

    code, line = _run_cli(
        {
            "source": source,
            "trial_counter": counter,
            "alerter": alerter,
            "lifecycle_sink": sink,
        }
    )
    assert code == 1
    assert "FAILED" in line


def test_missing_n_at_judgment_is_reported_fail_closed():
    source = FakeJudgedTributeSource([_row("T-0005", n_trials=None)])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    alerter = FakeAlerter()

    result = recheck_batch(source, counter, alerter, clock=fixed_clock())

    assert result.unreadable == ("T-0005",)
    assert not result.ok


def test_unreadable_trial_counter_is_reported_fail_closed():
    source = FakeJudgedTributeSource([_row("T-0006")])
    counter = FakeScopedTrialCounter({}, raises_for={"carry"})
    alerter = FakeAlerter()

    result = recheck_batch(source, counter, alerter, clock=fixed_clock())

    assert result.unreadable == ("T-0006",)
    assert not result.ok
    error_alert = next(a for a in alerter.sent if "unreadable" in a["title"])
    assert "T-0006" in error_alert["message"]


def test_one_bad_tribute_does_not_hide_the_others():
    source = FakeJudgedTributeSource(
        [_row("T-0002"), _row("T-0004", returns=None, family="momentum", district="D2")]
    )
    counter = FakeScopedTrialCounter(
        {("carry", "D1"): N_TODAY_DECAYED, ("momentum", "D2"): 99}
    )
    alerter = FakeAlerter()

    result = recheck_batch(source, counter, alerter, clock=fixed_clock())

    assert result.decayed == ("T-0002",)
    assert result.unreadable == ("T-0004",)
    assert not result.ok  # any unreadable tribute makes the whole night non-ok


# -- (c) nothing to do --------------------------------------------------------


def test_no_judged_tributes_is_exit_2():
    source = FakeJudgedTributeSource([])
    counter = FakeScopedTrialCounter({})
    alerter = FakeAlerter()

    result = run_once(source, counter, alerter, clock=fixed_clock())
    assert result.outcomes == ()
    assert result.artifact_status()[0] == "empty"

    code, line = _run_cli(
        {"source": source, "trial_counter": counter, "alerter": alerter}
    )
    assert code == 2
    assert "nothing to do" in line


def test_an_unbuilt_production_dependency_fails_the_cli():
    class _RaisingSource:
        def judged_tributes(self):
            raise NotImplementedError("not wired yet")

    code, line = _run_cli(
        {"source": _RaisingSource(), "trial_counter": FakeScopedTrialCounter({}), "alerter": FakeAlerter()}
    )
    assert code == 1
    assert "FAILED" in line


# -- persistence: same artifact-store pattern as bench/reconcile -------------


def test_persists_one_artifact_named_dsr_recheck():
    source = FakeJudgedTributeSource([_row("T-0002")])
    counter = FakeScopedTrialCounter({("carry", "D1"): N_TODAY_DECAYED})
    sink = FakeArtifactSink()
    alerter = FakeAlerter()

    result = recheck_batch(
        source, counter, alerter, store=sink, clock=fixed_clock()
    )

    assert result.persisted_path is not None
    assert sink.written[0]["name"] == ARTIFACT_NAME
    row = sink.written[0]["data"]["rows"][0]
    assert row["tribute_id"] == "T-0002"
    assert row["n_at_judgment"] == N_AT_JUDGMENT
    assert row["n_today"] == N_TODAY_DECAYED
    assert row["dsr_today"] < PASS_BAR
    assert row["still_clears"] is False


def test_default_dependencies_returns_the_documented_shape():
    deps = default_dependencies()
    assert set(deps) == {"source", "trial_counter", "lifecycle_sink", "alerter", "store"}
    assert isinstance(deps["store"], ArtifactStore)


# -- (d) import boundary: never reaches execution/village/allocator ----------

MODULE_PATH = Path("flows/dsr_recheck_flow.py")

FORBIDDEN_IMPORT_ROOTS = ("execution", "village", "allocator")


def _imported_roots(source: str) -> "set[str]":
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_module_never_imports_execution_village_or_allocator():
    imported = _imported_roots(MODULE_PATH.read_text())
    offending = imported & set(FORBIDDEN_IMPORT_ROOTS)
    assert offending == set(), (
        f"flows/dsr_recheck_flow.py imports {offending} — this loop may only move a "
        "tribute's lifecycle state; it must never reach capital, allocation or execution code"
    )


@pytest.mark.parametrize(
    "planted,expected",
    [
        ("from execution.gateway import submit\n", "execution"),
        ("from village.gate import PreTradeGate\n", "village"),
        ("from allocator.allocate import allocate\n", "allocator"),
        ("def f():\n    import village\n    return village\n", "village"),
    ],
)
def test_import_guard_bites_on_a_planted_import(planted, expected):
    source = MODULE_PATH.read_text() + "\n\n" + planted
    offending = _imported_roots(source) & set(FORBIDDEN_IMPORT_ROOTS)
    assert expected in offending, f"the import guard failed to catch a planted `{planted.strip()}`"


def test_module_has_no_top_level_side_effects():
    allowed = (
        ast.Import,
        ast.ImportFrom,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.ClassDef,
        ast.Assign,
        ast.AnnAssign,
        ast.Expr,
        ast.If,
    )
    tree = ast.parse(MODULE_PATH.read_text())
    for node in tree.body:
        if _is_main_guard(node):
            continue
        assert isinstance(node, allowed), (
            f"flows/dsr_recheck_flow.py has a top-level {type(node).__name__} statement; "
            "importing this module must have no side effects (D-112)"
        )


def _is_main_guard(node: ast.stmt) -> bool:
    """Recognizes exactly ``if __name__ == "__main__":`` — see D-176 Choice 4."""
    if not isinstance(node, ast.If):
        return False
    test = node.test
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )
