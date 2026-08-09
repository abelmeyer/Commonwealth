"""The tribute record's own contract: it cannot be built into a lie.

Everything here is a construction-time refusal. A record that claims a
Graveyard destination without a death record, or a ``judged`` disposition with
a ``cryo`` status, or two artifacts under one key, is not a slightly-wrong
record — it is a record whose reader would draw the wrong conclusion, which is
the only kind of wrongness that matters in an audit trail.
"""
from __future__ import annotations

import json

import pytest

from funnel.disposition import Destination, Disposition
from funnel.errors import HoldoutReachError
from funnel.rehearsal import honest_sweep, overfit_sweep, regime_failure_sweep
from funnel.record import Artifact, TributeRecord
from funnel.stages import StageName
from lifecycle.graveyard import DeathRecord
from tests.funnel.fakes import build_rig

BLOCKED = Disposition(destination=Destination.BLOCKED, reason="r", rule="u")
BURIED = Disposition(
    destination=Destination.GRAVEYARD, reason="r", rule="u", cause="pbo"
)


def _record(**overrides) -> TributeRecord:
    base = dict(
        tribute_id="T-0001",
        tribute_name="x",
        manifest={},
        entered_status="in_arena",
        final_status="in_arena",
        disposition=BLOCKED,
        # Non-empty since D-115: the constructor refuses an empty blocker
        # list (red-team H1), so the helper supplies the one blocker every
        # real record carries.
        graduation_blockers=("SPEC §8 step 8 — locked holdout (RULES §1) not run",),
    )
    base.update(overrides)
    return TributeRecord(**base)


# --- destination and status cannot disagree ---------------------------------


def test_a_graveyard_disposition_without_a_death_record_is_refused():
    with pytest.raises(ValueError, match="needs a DeathRecord"):
        _record(disposition=BURIED, final_status="graveyard")


def test_a_graveyard_disposition_with_a_living_status_is_refused():
    death = DeathRecord(tribute_id="T-0001", date="2026-08-09", cause="pbo")
    with pytest.raises(ValueError, match="final_status"):
        _record(disposition=BURIED, final_status="judged", death=death)


def test_a_cryo_disposition_without_a_cryo_record_is_refused():
    frozen = Disposition(
        destination=Destination.CRYO, reason="r", rule="u", cause="wrong_regime"
    )
    with pytest.raises(ValueError, match="needs a CryoRecord"):
        _record(disposition=frozen, final_status="cryo")


def test_a_blocked_tribute_must_keep_the_status_it_entered_with():
    with pytest.raises(ValueError, match="keeps the status it entered with"):
        _record(entered_status="in_arena", final_status="judged")


def test_an_unknown_lifecycle_status_is_refused():
    with pytest.raises(ValueError, match="unknown lifecycle status"):
        _record(final_status="promoted")


# --- artifacts ---------------------------------------------------------------


def test_duplicate_artifact_keys_are_refused():
    artifacts = (
        Artifact(key="k", kind="json", stage=StageName.INTAKE, payload={}, tribute_id="T-0001"),
        Artifact(key="k", kind="markdown", stage=StageName.AUDIT, payload="", tribute_id="T-0001"),
    )
    with pytest.raises(ValueError, match="duplicate artifact keys"):
        _record(artifacts=artifacts)


def test_an_artifact_reference_is_stable_and_names_the_tribute():
    artifact = Artifact(
        key="prosecution.memo",
        kind="markdown",
        stage=StageName.PROSECUTION,
        payload="# memo",
        tribute_id="T-0042",
    )
    assert artifact.ref == "artifacts/T-0042/prosecution.memo.md"


def test_an_unknown_artifact_kind_is_refused():
    with pytest.raises(ValueError, match="artifact kind"):
        Artifact(key="k", kind="parquet", stage=StageName.SWEEP, payload=None, tribute_id="T-1")


def test_a_missing_artifact_reference_is_none_rather_than_an_error():
    assert _record().artifact_ref("prosecution.memo") is None


# --- the holdout constant ----------------------------------------------------


def test_any_holdout_status_but_the_constant_is_refused():
    with pytest.raises(HoldoutReachError):
        _record(holdout_status="ran, Sharpe 1.4")


# --- what a reader gets ------------------------------------------------------


@pytest.mark.parametrize(
    "sweep", [honest_sweep(), regime_failure_sweep(), overfit_sweep()], ids=["honest", "cryo", "graveyard"]
)
def test_every_record_serialises_to_json_and_renders(tmp_path, sweep):
    record = build_rig(tmp_path, sweep=sweep, tribute_id="T-0701").run()

    payload = json.loads(record.to_json())
    assert payload["tribute_id"] == "T-0701"
    assert payload["can_graduate"] is False
    assert payload["holdout"].startswith("not run")
    assert len(payload["stages"]) == 8

    rendered = record.render()
    assert "still required for RULES §2 ALIVE" in rendered
    assert record.disposition.destination.value in rendered


def test_can_graduate_is_derived_from_the_blocker_list_not_stored(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0702").run()
    assert record.graduation_blockers
    assert record.can_graduate is False
    # An empty list would be the only way to True — and since D-115 (red-team
    # H1) the constructor refuses it outright, so "graduated" is unreachable
    # by construction rather than merely unreached through the funnel.
    with pytest.raises(ValueError, match="graduation_blockers"):
        _record(graduation_blockers=())


def test_looking_up_a_stage_that_is_not_on_the_record_raises(tmp_path):
    with pytest.raises(KeyError):
        _record().stage(StageName.GAUNTLET)
