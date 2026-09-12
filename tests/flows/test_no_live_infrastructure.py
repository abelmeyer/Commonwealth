"""D-112, made into a standing test: a deployment DEFINITION must be
constructible with no live infrastructure.

PR #90 went red in CI only, because ``build_deployments()`` — which merely
*describes* the Prefect deployments — built an MLflow client on the way past.
mlflow is a services-node dependency CI does not install (D-031), so every
PR failed the moment two tracks met, while the integrator's own container
(which has mlflow) stayed green. D-112 records the fix and says it was
"verified by simulating a no-mlflow interpreter via a ``sys.meta_path``
blocker before merging" — by hand, once, and then the verification went away.
This file is that verification, kept.

The blocker simulates an interpreter where the service dependencies simply
are not installed, which is exactly CI's situation: ``requirements-dev.txt``
installs pandas/pandera/pydantic/pytest and nothing else. If any module in
``flows/`` grows a module-level import of one of them, or any
``default_dependencies()`` builds a client eagerly, these tests fail here
rather than in a pull request.
"""
from __future__ import annotations

import contextlib
import importlib
import sys

import pytest

from tests.flows.fakes import (
    FakeAlerter,
    FakePredicateChecker,
    FakePrefect,
    FakeRegistry,
    FakeReviver,
    FakeTribute,
)

#: What a services node has and CI does not (D-031). ``prefect`` is included
#: because a deployment definition takes the prefect module as an argument —
#: no module here may import it to describe a deployment.
SERVICE_ONLY_MODULES = ("mlflow", "prefect", "arcticdb", "cryptofeed", "cvxpy")

FLOWS_MODULES = (
    "flows",
    "flows.artifacts",
    "flows.contracts",
    "flows.skeleton",
    "flows.warden",
    "flows.qc_flow",
    "flows.recorder_flow",
    "flows.mentor_flow",
    "flows.allocator_flow",
    "flows.bench_flow",
    "flows.reconcile_flow",
    "flows.deploy",
)


class _Blocker:
    """A ``sys.meta_path`` finder that refuses a set of top-level packages."""

    def __init__(self, blocked):
        self.blocked = tuple(blocked)
        self.refused: "list[str]" = []

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in self.blocked:
            self.refused.append(fullname)
            raise ImportError(f"simulated interpreter without {fullname!r} (D-112)")
        return None


@contextlib.contextmanager
def no_modules(*blocked):
    """Run the block as if ``blocked`` were not installed.

    Already-imported copies are removed for the duration (and restored
    after), so a module that happens to be present in the developer's
    container cannot satisfy an import that CI would fail.
    """
    blocker = _Blocker(blocked)
    saved = {
        name: module
        for name, module in sys.modules.items()
        if name.split(".")[0] in blocked or name.split(".")[0] == "flows"
    }
    for name in saved:
        del sys.modules[name]
    sys.meta_path.insert(0, blocker)
    try:
        yield blocker
    finally:
        sys.meta_path.remove(blocker)
        for name in [n for n in sys.modules if n.split(".")[0] == "flows"]:
            del sys.modules[name]
        sys.modules.update(saved)


def _warden_deps():
    """A FAKE Warden bundle, used only where a test needs one it fully
    controls.

    The Warden's real ``default_dependencies()`` is no longer faked around:
    it builds (``lifecycle.predicates.PredicateEvaluator``,
    ``lifecycle.warden.CryochamberRegistry`` and
    ``lifecycle.revival.CryochamberReviver`` are real, D-155), and
    :func:`test_the_real_warden_bundle_builds_with_no_service_dependencies`
    below exercises it directly under the blocker — which is the stronger
    statement, and the one this file exists to make. This fake stays for the
    deployment-shape tests, where the point is the seven deployment names and
    the untouched filesystem rather than which objects the Warden got.
    """
    registry = FakeRegistry([FakeTribute("T-0001", [])])
    return {
        "registry": registry,
        "predicate_checker": FakePredicateChecker({}),
        "reviver": FakeReviver(registry),
        "alerter": FakeAlerter(),
    }


# -- the blocker must actually bite ------------------------------------------


def test_the_blocker_refuses_a_blocked_import():
    """Without this, every test below could pass vacuously."""
    with no_modules("mlflow") as blocker:
        with pytest.raises(ImportError):
            importlib.import_module("mlflow")
    assert blocker.refused == ["mlflow"]


def test_the_blocker_hides_an_already_imported_module():
    with no_modules("json"):
        with pytest.raises(ImportError):
            importlib.import_module("json")
    assert importlib.import_module("json") is sys.modules["json"]


# -- the package imports, and its deployments build, without any of them -----


@pytest.mark.parametrize("module_name", FLOWS_MODULES)
def test_every_flows_module_imports_with_no_service_dependencies(module_name):
    with no_modules(*SERVICE_ONLY_MODULES):
        assert importlib.import_module(module_name) is not None


def test_all_deployments_build_with_no_service_dependencies_and_real_default_bundles():
    """The D-112 regression itself: every loop's own ``default_dependencies()``
    is used (Mentor, Allocator, Bench, reconciliation), so an eagerly-built
    client anywhere in them fails right here.
    """
    with no_modules(*SERVICE_ONLY_MODULES):
        deploy = importlib.import_module("flows.deploy")
        deployments = deploy.build_deployments(
            prefect_module=FakePrefect(), warden_dependencies=_warden_deps()
        )

    assert set(deployments) == {
        "warden-sweep",
        "recorder-health",
        "nightly-qc",
        "mentor-hypothesis-generation",
        "allocator-report",
        "bench-shadow-review",
        "reconciliation-sweep",
    }


def test_building_the_deployments_creates_no_files_or_directories(tmp_path, monkeypatch):
    """A definition describes; it does not touch the filesystem. The artifact
    store and the bench journal are both paths, and both must stay unopened
    until a real run needs them.
    """
    monkeypatch.chdir(tmp_path)

    with no_modules(*SERVICE_ONLY_MODULES):
        deploy = importlib.import_module("flows.deploy")
        deploy.build_deployments(prefect_module=FakePrefect(), warden_dependencies=_warden_deps())

    assert list(tmp_path.iterdir()) == []


def test_the_unbuilt_dependencies_still_raise_on_first_use_not_at_definition():
    """The other half of D-112's lesson: deferring construction must not
    quietly turn a missing dependency into a working-looking one.
    """
    with no_modules(*SERVICE_ONLY_MODULES):
        mentor_flow = importlib.import_module("flows.mentor_flow")
        allocator_flow = importlib.import_module("flows.allocator_flow")
        bench_flow = importlib.import_module("flows.bench_flow")
        reconcile_flow = importlib.import_module("flows.reconcile_flow")

        for module, key in (
            (mentor_flow, "candidate_source"),
            (allocator_flow, "live_record_source"),
            (allocator_flow, "reconciliation_source"),
            (bench_flow, "roster"),
            (reconcile_flow, "reconciliation_source"),
        ):
            dependency = module.default_dependencies()[key]
            with pytest.raises(NotImplementedError, match="does not exist in this repo yet"):
                dependency.anything_at_all()

        # ...and the mentor trial counter still needs mlflow when it actually
        # counts trials, which is the failure mode D-112 deliberately kept.
        counter = mentor_flow.default_dependencies()["trial_counter"]
        with pytest.raises(ImportError):
            counter.current()


def test_the_real_warden_bundle_builds_with_no_service_dependencies(tmp_path, monkeypatch):
    """The Warden's own ``default_dependencies()`` — no fakes (D-155).

    The drift this file used to document is gone: ``PredicateEvaluator``,
    ``CryochamberRegistry`` and ``CryochamberReviver`` exist, so the real
    bundle is built here under the blocker. Every piece must be inert at
    construction — no MLflow client, no journal opened, no manifest read, no
    file created — which is the same claim D-112 made about the other loops,
    now made about this one.
    """
    monkeypatch.chdir(tmp_path)

    with no_modules(*SERVICE_ONLY_MODULES):
        warden = importlib.import_module("flows.warden")
        deps = warden.default_dependencies()

        assert set(deps) == {"registry", "predicate_checker", "reviver", "alerter"}
        assert type(deps["registry"]).__name__ == "CryochamberRegistry"
        assert type(deps["predicate_checker"]).__name__ == "PredicateEvaluator"
        assert type(deps["reviver"]).__name__ == "CryochamberReviver"

        # Inert: the evaluator has not read a source, so it has no as-of yet.
        assert deps["predicate_checker"].as_of is None

        deploy = importlib.import_module("flows.deploy")
        deploy.build_deployments(prefect_module=FakePrefect(), warden_dependencies=deps)

    assert list(tmp_path.iterdir()) == []
