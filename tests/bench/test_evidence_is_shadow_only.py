"""RULES/SPEC §9: "benched shadow performance, not stale backtests" — enforced.

The sentence is a discipline unless something makes it checkable. What makes it
checkable here is that the two modules which produce the *argument* —
:mod:`bench.performance`, which computes the evidence, and :mod:`bench.exit`,
which reads it — import nothing that could supply a backtested number. Not "we
are careful not to use one": there is no path.

``bench.shadow`` is deliberately exempt and must be: it drives an
``arena.engine.Strategy`` over ``arena.events``, which is the whole point of
one shared strategy package. The boundary is between *running* the strategy
(Arena types, necessarily) and *arguing about it* (shadow days, only). That
boundary is what these tests pin.

Each scan is paired with a planted-violation test, because a guard that cannot
fail proves nothing.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from tests.bench.test_no_capital_access import code_only

#: The modules that produce the re-promotion / exit argument.
EVIDENCE_MODULES = ("bench/performance.py", "bench/exit.py")

#: Anything that could hand back a number computed on historical data rather
#: than on shadow days. ``sweep`` and ``gamemaker`` are the direct routes;
#: ``arena`` is the backtester itself; ``mlflow`` is where every backtest result
#: is logged; ``cornucopia`` is the historical data layer.
BACKTEST_SOURCES = (
    "arena",
    "sweep",
    "gamemaker",
    "cornucopia",
    "costs",
    "mlflow",
    "observatory",
    "funnel",
    "tributes",
    "stress",
    "options_lab",
)


def _imported_roots(path: str) -> "set[str]":
    """Top-level packages imported by ``path``, docstrings stripped.

    Stripping matters: these modules *discuss* backtests at length in prose, and
    a scan over raw source would fire on the documentation that explains why the
    import is absent.
    """
    roots = set()
    for line in code_only(Path(path).read_text(encoding="utf-8")).splitlines():
        line = line.strip()
        if line.startswith("import "):
            roots.add(line[len("import ") :].split()[0].split(".")[0])
        elif line.startswith("from ") and " import " in line:
            roots.add(line[len("from ") :].split()[0].split(".")[0])
    return roots


@pytest.mark.parametrize("path", EVIDENCE_MODULES)
def test_the_evidence_path_imports_no_backtest_source(path):
    offenders = sorted(_imported_roots(path) & set(BACKTEST_SOURCES))

    assert offenders == [], (
        f"{path} imports {offenders}: this is the module that argues for a re-promotion "
        "or an exit, and SPEC §9 says that argument rests on benched shadow performance, "
        "not on stale backtests"
    )


def test_the_scan_bites_on_a_planted_backtest_import(tmp_path):
    real_source = Path("bench/performance.py").read_text(encoding="utf-8")
    planted = tmp_path / "performance.py"
    planted.write_text(real_source + "\nfrom arena.results import RunResult\n", encoding="utf-8")

    assert "arena" in _imported_roots(str(planted))


def test_the_statistics_module_imports_only_stdlib_and_its_own_records():
    """The strongest available statement of "computed from shadow days and
    nothing else": there is no other input in scope."""
    roots = _imported_roots("bench/performance.py")

    assert roots <= {"__future__", "datetime", "math", "dataclasses", "typing", "bench"}


def test_the_exit_module_reaches_only_the_lifecycle_bookkeeping_it_needs():
    """``lifecycle`` is not a backtest source — it is the taxonomy and the state
    machine a proposal must be legal under. Everything else stays out."""
    roots = _imported_roots("bench/exit.py")

    assert roots <= {"__future__", "datetime", "math", "dataclasses", "typing", "bench", "lifecycle"}


def test_the_runner_is_exempt_and_that_exemption_is_the_point():
    """``bench.shadow`` MUST import the Arena's types: it drives the same
    ``Strategy`` callable, over the same ``MarketEvent`` stream, into the same
    ``Portfolio``. Reimplementing any of that to satisfy a scan would be the
    reimplementation CLAUDE.md forbids."""
    roots = _imported_roots("bench/shadow.py")

    assert "arena" in roots
    assert {"sweep", "gamemaker", "mlflow"} & roots == set()


def test_shadow_performance_accepts_no_input_but_shadow_days():
    from bench.performance import shadow_performance

    parameters = list(inspect.signature(shadow_performance).parameters)

    assert parameters == ["days"]


def test_review_bench_accepts_no_input_but_shadow_evidence_and_a_human_claim():
    """Every parameter is either the shadow record, the operator's policy, the
    date the human decided, or the human's own conditional claim. There is no
    argument through which a backtest statistic could enter the decision."""
    from bench.exit import review_bench

    parameters = list(inspect.signature(review_bench).parameters)

    assert parameters == ["performance", "policy", "reviewed_on", "explanation"]


def test_a_proposals_evidence_is_the_shadow_record_itself():
    """Not a copy, not a summary somebody assembled: the object the statistics
    were computed on, carried into the memo so the two cannot drift."""
    from bench.exit import ExitProposal
    from bench.performance import ShadowPerformance

    annotations = {field: str(kind) for field, kind in ExitProposal.__annotations__.items()}

    assert "ShadowPerformance" in annotations["performance"]
    assert hasattr(ShadowPerformance, "complete")
