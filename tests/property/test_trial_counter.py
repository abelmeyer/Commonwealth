"""The trial counter never decreases, under any sequence of operations.

SPEC §3 hard rule 2 / RULES §2: N is the multiple-testing denominator in the
Deflated Sharpe Ratio — the number the Gamemakers divide by when asking "is this
edge better than the best of N random tries?". Every trial that ever ran raised
the bar for everyone, so RULES §7 forbids deleting a result, re-running it to a
better seed, or quietly re-parameterising it.

A counter that can go down is a counter that can be *gamed*, and the gaming does
not have to be deliberate: an MLflow run deleted through the UI to tidy up, a
failed run excluded as "not a real trial", a retry that replaces rather than
adds — each of them shrinks the denominator and inflates every DSR computed
afterwards. Deletion is not the only way down, which is why this is tested as a
property over operation *sequences* rather than as "there is no delete method".

The single-example version of this test cannot express the claim: "never
decreases" quantifies over histories, so a history is what is generated.
"""
from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from hypothesis.stateful import (  # noqa: E402
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
)

from cornucopia.trials import (  # noqa: E402
    DISTRICTS,
    FAMILIES,
    TRIAL_KINDS,
    TrialRegistry,
    TrialsConfig,
)

pytestmark = pytest.mark.property

VIEW_ALL = 3  # mlflow.entities.ViewType.ALL


class _Page(list):
    """A list carrying MLflow's ``PagedList.token`` attribute."""

    def __init__(self, items, token=None):
        super().__init__(items)
        self.token = token


class FakeMlflowClient:
    """In-memory MLflow stand-in that can also *lose* runs.

    Deliberately richer than the fake in ``tests/cornucopia/test_trials.py``:
    that one proves the counter reads correctly, this one has to be able to do
    the things that would make a counter go down — soft-delete a run, fail a
    run, delete an experiment out from under the registry — so that the property
    is falsifiable. A fake with no way to lose data would make "never decreases"
    true by construction of the fake rather than by the code under test.
    """

    def __init__(self, page_size=None):
        self.experiments = {}
        self.runs = []
        self.page_size = page_size
        self._next_id = 0

    # -- experiments
    def get_experiment_by_name(self, name):
        return self.experiments.get(name)

    def create_experiment(self, name):
        experiment_id = f"exp-{len(self.experiments)}"
        self.experiments[name] = SimpleNamespace(experiment_id=experiment_id, name=name)
        return experiment_id

    # -- runs
    def create_run(self, experiment_id, tags=None, run_name=None):
        self._next_id += 1
        run = SimpleNamespace(
            info=SimpleNamespace(
                run_id=f"run-{self._next_id}",
                experiment_id=experiment_id,
                status="RUNNING",
                lifecycle_stage="active",
            ),
            data=SimpleNamespace(tags=dict(tags or {}), params={}, metrics={}),
        )
        self.runs.append(run)
        return run

    def _run(self, run_id):
        for run in self.runs:
            if run.info.run_id == run_id:
                return run
        raise KeyError(run_id)

    def log_param(self, run_id, key, value):
        self._run(run_id).data.params[key] = value

    def log_metric(self, run_id, key, value):
        self._run(run_id).data.metrics[key] = float(value)

    def set_terminated(self, run_id, status="FINISHED"):
        self._run(run_id).info.status = status

    def search_runs(self, experiment_ids, run_view_type=None, max_results=1000, page_token=None):
        matching = [r for r in self.runs if r.info.experiment_id in experiment_ids]
        if run_view_type != VIEW_ALL:
            matching = [r for r in matching if r.info.lifecycle_stage == "active"]
        size = self.page_size or max_results
        start = int(page_token) if page_token else 0
        page = matching[start : start + size]
        token = str(start + size) if start + size < len(matching) else None
        return _Page(page, token=token)

    # -- the operations that would shrink a naive counter
    def soft_delete(self, run_id):
        """What the MLflow UI's "delete run" button does."""
        self._run(run_id).info.lifecycle_stage = "deleted"

    def fail(self, run_id):
        self._run(run_id).info.status = "FAILED"


def make_registry(page_size=None):
    client = FakeMlflowClient(page_size=page_size)
    registry = TrialRegistry(
        # Explicit config: TrialsConfig otherwise reads MLFLOW_* from the
        # environment and .env, and a property test must not depend on either.
        config=TrialsConfig(tracking_uri="memory://property", experiment_name="tribute-trials"),
        client=client,
    )
    return registry, client


VALID_TRIAL = st.fixed_dictionaries(
    {
        "tribute_id": st.text(alphabet="T0123456789-", min_size=1, max_size=8).filter(
            lambda s: s.strip()
        ),
        "family": st.sampled_from(FAMILIES),
        "district": st.sampled_from(DISTRICTS),
        "kind": st.sampled_from(TRIAL_KINDS),
        "git_sha": st.text(alphabet="0123456789abcdef", min_size=7, max_size=40),
        "data_start": st.just("2024-01-01"),
        "data_end": st.just("2026-06-30"),
    }
)


# ------------------------------------------------------------- the machine


class TrialCounterMachine(RuleBasedStateMachine):
    """Drives arbitrary interleavings of register / delete / fail / read.

    ``high_water`` is the whole test: it only ever moves up, and every read is
    checked against it. Any operation sequence that lets the registry report a
    number below one it has already reported is a falsification.
    """

    def __init__(self):
        super().__init__()
        self.registry, self.client = make_registry()
        self.high_water = 0
        self.registered = 0
        self.by_scope = Counter()
        self.run_ids = []

    @rule(trial=VALID_TRIAL)
    def register(self, trial):
        run_id = self.registry.register_trial(**trial)
        self.run_ids.append(run_id)
        self.registered += 1
        self.by_scope[(trial["family"], trial["district"])] += 1

    @rule(trial=VALID_TRIAL, broken=st.sampled_from(["family", "district", "kind", "git_sha", "tribute_id", "data_end"]))
    def rejected_registration(self, trial, broken):
        """A refused registration must not move the counter in either direction.

        Both directions matter: an increment would inflate N off a trial that
        never ran, and a partially-created run left behind by a late validation
        failure would be a trial nobody can attribute.
        """
        payload = dict(trial)
        payload[broken] = {
            "family": "not-a-family",
            "district": "D99",
            "kind": "vibes",
            "git_sha": "  ",
            "tribute_id": "",
            "data_end": "1999-01-01",  # precedes data_start
        }[broken]
        before = self.registry.trial_count()
        with pytest.raises(ValueError):
            self.registry.register_trial(**payload)
        assert self.registry.trial_count() == before

    @precondition(lambda self: bool(self.run_ids))
    @rule(index=st.integers(min_value=0, max_value=50))
    def soft_delete_a_run(self, index):
        """RULES §7: a result deleted through the UI still counts."""
        self.client.soft_delete(self.run_ids[index % len(self.run_ids)])

    @precondition(lambda self: bool(self.run_ids))
    @rule(index=st.integers(min_value=0, max_value=50))
    def fail_a_run(self, index):
        """"A trial that errored still raised the bar for everyone" (trials.py)."""
        self.client.fail(self.run_ids[index % len(self.run_ids)])

    @rule()
    def read_the_counter(self):
        assert self.registry.trial_count() == self.registered

    @invariant()
    def counter_never_decreases(self):
        count = self.registry.trial_count()
        assert count >= self.high_water, (
            f"the trial counter went backwards: {self.high_water} -> {count}"
        )
        self.high_water = count

    @invariant()
    def scopes_partition_the_global_count(self):
        """N is read scoped by family × district (RULES §2). The scopes must
        partition the global count exactly — an overlap would double-count a
        family's denominator, a gap would hide trials from it."""
        total = self.registry.trial_count()
        summed = sum(
            self.registry.trial_count(family=family, district=district)
            for family in FAMILIES
            for district in DISTRICTS
        )
        assert summed == total

    @invariant()
    def every_scope_is_within_its_supersets(self):
        total = self.registry.trial_count()
        for family in FAMILIES:
            family_count = self.registry.trial_count(family=family)
            assert 0 <= family_count <= total
            for district in DISTRICTS:
                cell = self.registry.trial_count(family=family, district=district)
                assert 0 <= cell <= family_count
                assert cell <= self.registry.trial_count(district=district)


# This machine pins its own example budget rather than inheriting the profile's.
# One example here is a 14-operation sequence with a full counter scan after every
# step, so it is worth roughly an order of magnitude more than one example of a
# single-shot property — including under HYPOTHESIS_PROFILE=hunt, where inheriting
# 1000 would dominate the whole suite's runtime for very little extra coverage.
TrialCounterMachine.TestCase.settings = settings(
    max_examples=25,
    stateful_step_count=14,
    deadline=None,
)
TestTrialCounter = TrialCounterMachine.TestCase


# ------------------------------------------------- non-stateful companions


@given(trials=st.lists(VALID_TRIAL, min_size=1, max_size=12), page_size=st.sampled_from([None, 1, 2, 5]))
def test_the_counter_equals_the_number_registered_across_any_pagination(trials, page_size):
    """Pagination is where a counter silently truncates: a client that reads one
    page and stops reports a plausible, too-small N — and too-small N is the
    direction that flatters every strategy."""
    registry, _client = make_registry(page_size=page_size)
    for trial in trials:
        registry.register_trial(**trial)

    assert registry.trial_count() == len(trials)
    expected = Counter((t["family"], t["district"]) for t in trials)
    for (family, district), count in expected.items():
        assert registry.trial_count(family=family, district=district) == count


@given(trials=st.lists(VALID_TRIAL, min_size=1, max_size=8))
def test_soft_deleting_every_run_leaves_the_counter_untouched(trials):
    """The strongest form of RULES §7: even wiping the entire experiment through
    the UI must not shrink N."""
    registry, client = make_registry()
    run_ids = [registry.register_trial(**trial) for trial in trials]
    before = registry.trial_count()

    for run_id in run_ids:
        client.soft_delete(run_id)

    assert registry.trial_count() == before == len(trials)


@given(family=st.text(max_size=8), district=st.text(max_size=4))
def test_an_unknown_scope_is_an_error_not_an_empty_count(family, district):
    """A typo'd family must not read as "zero trials in this family", which is
    the most flattering possible answer to the DSR question."""
    registry, _client = make_registry()
    if family not in FAMILIES:
        with pytest.raises(ValueError):
            registry.trial_count(family=family)
    if district not in DISTRICTS:
        with pytest.raises(ValueError):
            registry.trial_count(district=district)
