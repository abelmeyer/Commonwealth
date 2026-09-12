"""``lifecycle.revival.CryochamberReviver`` — the single call the Warden makes
when every predicate on a tribute holds (D-155).

Everything it needs is injectable, so these tests never touch MLflow, git, the
network or a credential: the trial registry is the same test double
``tests/lifecycle/test_revival.py`` already uses, and the Cryochamber is a
fixture manifest tree in ``tmp_path``.

The property under test is that a revival is never approximate. Every fact it
needs — the frozen record, the family and district it registers a trial
under, the commit, the data window that must include the death period — is
either established or the call refuses, before the one irreversible step
(``register_trial``) is taken.
"""
from __future__ import annotations

import pytest

from lifecycle.revival import (
    CryochamberReviver,
    RevivalError,
    RevivalWindowNotConfigured,
    env_revival_window,
)
from lifecycle.warden import CryochamberError, CryochamberRegistry
from tests.lifecycle.cryochamber_fixtures import make_cryochamber, write_manifest

WINDOW = ("2026-10-01", "2026-12-01")  # brackets the fixture's 2026-11-02 freeze


class FakeTrialRegistry:
    """The ``cornucopia.trials.TrialRegistry`` surface ``revive`` uses."""

    def __init__(self):
        self.registered: "list[dict]" = []

    def register_trial(self, **tags):
        self.registered.append(tags)
        return f"run-{len(self.registered)}"

    def trial_count(self, *, family, district):
        return len(self.registered)


def reviver(root, *, window=WINDOW, trials=None, git_sha="abc1234"):
    trials = trials if trials is not None else FakeTrialRegistry()
    return (
        CryochamberReviver(
            CryochamberRegistry(root),
            window_resolver=lambda tribute: window,
            trial_registry_factory=lambda: trials,
            git_sha_resolver=lambda: git_sha,
        ),
        trials,
    )


# -- the happy path -----------------------------------------------------------


def test_a_frozen_tribute_is_re_entered_and_the_trial_is_registered(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    revive_it, trials = reviver(tmp_path)

    assert revive_it.revive("T-0042") is None

    (trial,) = trials.registered
    assert trial["tribute_id"] == "T-0042"
    assert trial["kind"] == "revival"
    assert trial["family"] == "microstructure"
    assert trial["district"] == "D1"
    assert trial["git_sha"] == "abc1234"
    assert (trial["data_start"], trial["data_end"]) == WINDOW


def test_the_family_and_district_come_from_the_manifest(tmp_path):
    """Not from a default: both are mandatory trial tags, and the manifest is
    where the tribute's own pre-registration put them."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "family": "carry", "district": "D2"})
    revive_it, trials = reviver(tmp_path)
    revive_it.revive("T-0042")
    assert (trials.registered[0]["family"], trials.registered[0]["district"]) == ("carry", "D2")


# -- refusals, each of them before the irreversible step ----------------------


def test_a_window_that_omits_the_death_period_is_refused(tmp_path):
    """SPEC §9 re-runs the gauntlet on data INCLUDING the death period — a
    window starting after the freeze would never re-test what killed it."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    revive_it, trials = reviver(tmp_path, window=("2026-11-03", "2026-12-01"))

    with pytest.raises(RevivalError, match="does not include the death period"):
        revive_it.revive("T-0042")
    assert trials.registered == []


def test_a_tribute_that_is_not_frozen_cannot_be_revived(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "status": "victor"})
    revive_it, trials = reviver(tmp_path)

    with pytest.raises(CryochamberError, match="not in the Cryochamber"):
        revive_it.revive("T-0042")
    assert trials.registered == []


def test_a_manifest_missing_its_district_is_refused(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    path = next((tmp_path / "tributes").rglob("T-0042*.md"))
    path.write_text(path.read_text(encoding="utf-8").replace("district: D1\n", ""), encoding="utf-8")

    revive_it, trials = reviver(tmp_path)
    with pytest.raises((RevivalError, CryochamberError)):
        revive_it.revive("T-0042")
    assert trials.registered == []


def test_an_unresolvable_commit_refuses_before_registering_a_trial(tmp_path):
    """A trial nobody can reproduce from a commit is not a trial
    (``cornucopia.trials``)."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    trials = FakeTrialRegistry()
    revive_it = CryochamberReviver(
        CryochamberRegistry(tmp_path),
        window_resolver=lambda tribute: WINDOW,
        trial_registry_factory=lambda: trials,
        git_sha_resolver=lambda: (_ for _ in ()).throw(RuntimeError("no git here")),
    )
    with pytest.raises(RuntimeError, match="no git here"):
        revive_it.revive("T-0042")
    assert trials.registered == []


# -- the unstated window ------------------------------------------------------


def test_the_default_window_resolver_refuses_when_nothing_is_configured(monkeypatch):
    """The fail-loud default. Inventing a start date would be a guess made
    invisibly, in the one code path that spends a RULES §7 trial."""
    monkeypatch.delenv("WARDEN_REVIVAL_DATA_START", raising=False)
    monkeypatch.delenv("WARDEN_REVIVAL_DATA_END", raising=False)

    with pytest.raises(RevivalWindowNotConfigured, match="WARDEN_REVIVAL_DATA_START"):
        env_revival_window(None)


def test_the_default_window_resolver_reads_a_stated_window(monkeypatch):
    monkeypatch.setenv("WARDEN_REVIVAL_DATA_START", "2026-01-01")
    monkeypatch.setenv("WARDEN_REVIVAL_DATA_END", "2026-12-01")
    assert env_revival_window(None) == ("2026-01-01", "2026-12-01")


def test_the_window_end_defaults_to_the_run_date_and_the_start_never_does(monkeypatch):
    """``data_end`` is a statement of when the run happened; ``data_start`` is
    a methodological choice and is never defaulted."""
    monkeypatch.setenv("WARDEN_REVIVAL_DATA_START", "2026-01-01")
    monkeypatch.delenv("WARDEN_REVIVAL_DATA_END", raising=False)
    start, end = env_revival_window(None)
    assert start == "2026-01-01"
    assert len(end) == len("2026-01-01") and end >= start


def test_an_unconfigured_warden_leaves_the_tribute_frozen(tmp_path, monkeypatch):
    """End to end on the default path: no window stated, so the tribute is not
    revived, no trial is spent, and the failure is an exception the sweep
    records — never a silent no-op."""
    monkeypatch.delenv("WARDEN_REVIVAL_DATA_START", raising=False)
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    trials = FakeTrialRegistry()
    revive_it = CryochamberReviver(
        CryochamberRegistry(tmp_path),
        trial_registry_factory=lambda: trials,
        git_sha_resolver=lambda: "abc1234",
    )
    with pytest.raises(RevivalWindowNotConfigured):
        revive_it.revive("T-0042")
    assert trials.registered == []


# -- construction is inert ----------------------------------------------------


def test_constructing_the_reviver_builds_no_client_and_reads_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    CryochamberReviver()
    assert list(tmp_path.iterdir()) == []


def test_a_second_revival_of_the_same_tribute_registers_a_second_trial(tmp_path):
    """Revival is re-entry, not resurrection: every one is a trial, and the
    counter only ever grows (SPEC §9)."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    write_manifest(tmp_path, "T-0043", family="carry")
    revive_it, trials = reviver(tmp_path)

    revive_it.revive("T-0042")
    revive_it.revive("T-0043")
    assert [t["tribute_id"] for t in trials.registered] == ["T-0042", "T-0043"]
