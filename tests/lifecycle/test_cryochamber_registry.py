"""``lifecycle.warden.CryochamberRegistry`` — which tributes are frozen
(D-155), against a fixture Cryochamber built on disk.

The registry reads committed tribute manifests, so every fixture here is a
real SPEC §7 manifest that passes ``tools.lint_manifests`` in full (see
``tests.lifecycle.cryochamber_fixtures``). No network, no Supabase, no
credentials — just ``tmp_path``.
"""
from __future__ import annotations

import pytest

from lifecycle.cryo import CryoRecord
from lifecycle.predicates import RevivalPredicate
from lifecycle.warden import (
    CryochamberError,
    CryochamberRegistry,
    CryoTribute,
    evaluate_cryo_record,
)
from tests.lifecycle.cryochamber_fixtures import (
    FEE_PREDICATE,
    SPREAD_PREDICATE,
    make_cryochamber,
    write_manifest,
)


def registry(root) -> CryochamberRegistry:
    return CryochamberRegistry(root)


# -- reading the Cryochamber --------------------------------------------------


def test_a_frozen_tribute_is_listed_with_its_manifest_predicates(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    (tribute,) = registry(tmp_path).list_cryo_tributes()

    assert tribute.id == "T-0042"
    assert tribute.revival_predicates == [FEE_PREDICATE, SPREAD_PREDICATE]
    assert tribute.frozen == "2026-11-02"
    assert tribute.reasons == ("costs_exceed_edge",)
    assert tribute.family == "microstructure"
    assert tribute.district == "D1"
    assert tribute.manifest_path.endswith("T-0042-fixture.md")


def test_only_cryo_status_tributes_are_listed(tmp_path):
    make_cryochamber(
        tmp_path,
        {"tribute_id": "T-0042"},
        {"tribute_id": "T-0043", "status": "draft"},
        {"tribute_id": "T-0044", "status": "victor", "family": "carry"},
        {"tribute_id": "T-0045", "status": "graveyard", "family": "momentum"},
    )
    assert [t.id for t in registry(tmp_path).list_cryo_tributes()] == ["T-0042"]


def test_tributes_come_back_ordered_by_id(tmp_path):
    make_cryochamber(
        tmp_path,
        {"tribute_id": "T-0050", "family": "carry"},
        {"tribute_id": "T-0009"},
        {"tribute_id": "T-0031", "family": "vol"},
    )
    assert [t.id for t in registry(tmp_path).list_cryo_tributes()] == [
        "T-0009",
        "T-0031",
        "T-0050",
    ]


def test_an_empty_cryochamber_is_an_empty_list_not_an_error(tmp_path):
    """Today's real state: manifests exist, none of them is frozen."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "status": "draft"})
    assert registry(tmp_path).list_cryo_tributes() == []


def test_a_tributes_directory_with_no_manifests_at_all_is_still_an_empty_list(tmp_path):
    make_cryochamber(tmp_path)
    assert registry(tmp_path).list_cryo_tributes() == []


def test_a_missing_tributes_directory_is_an_error(tmp_path):
    """'There is no tribute directory' and 'no tribute is frozen' are different
    facts; only the second one is a quiet night."""
    with pytest.raises(CryochamberError, match="no tributes/ directory"):
        registry(tmp_path).list_cryo_tributes()


def test_non_manifest_markdown_in_the_tree_is_ignored(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    (tmp_path / "tributes" / "README.md").write_text("notes, not a manifest\n", encoding="utf-8")
    (tmp_path / "tributes" / "microstructure" / "notes.md").write_text("---\nbad\n", encoding="utf-8")
    assert [t.id for t in registry(tmp_path).list_cryo_tributes()] == ["T-0042"]


# -- a frozen tribute with nothing machine-checkable --------------------------


def test_a_manifest_cannot_freeze_a_tribute_without_a_thaw_condition(tmp_path):
    """``tools.lint_manifests`` already refuses ``status: cryo`` with an empty
    ``cryo.revival_predicates`` ("machine-checkable by the Warden"), and
    ``lifecycle.cryo.CryoRecord`` refuses the same thing. So a predicate-less
    frozen tribute cannot reach the sweep *through a manifest* — the registry
    inherits that refusal rather than inventing a second opinion about it."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "predicates": None})
    with pytest.raises(CryochamberError, match="revival_predicates"):
        registry(tmp_path).list_cryo_tributes()


def test_a_tribute_with_no_predicates_is_still_a_shape_the_roster_can_carry(tmp_path):
    """The other half of the same fact: the contract
    (``flows.contracts.CryoTribute``) allows an empty predicate list, and
    ``flows.warden.sweep_once`` treats it as "never revives on its own" rather
    than a failure. That branch stays reachable for any registry that is not
    manifest-backed; it is simply unreachable from a linted manifest."""
    tribute = CryoTribute(id="T-0042", revival_predicates=[])
    assert tribute.revival_predicates == []
    assert tribute.predicates() == ()


# -- refusals -----------------------------------------------------------------


def test_an_unparseable_manifest_refuses_the_whole_roster(tmp_path):
    """Its status is unknown, and an unknown status could be 'cryo'. Sweeping a
    roster we cannot vouch for is how a tribute gets silently skipped."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    (tmp_path / "tributes" / "T-0099-broken.md").write_text("no frontmatter here\n", encoding="utf-8")
    with pytest.raises(CryochamberError, match="could not be parsed"):
        registry(tmp_path).list_cryo_tributes()


def test_a_frozen_manifest_that_fails_the_linter_is_refused(tmp_path):
    """A manifest that cannot pass intake cannot be the basis of an automatic
    re-entry to the Arena."""
    path = write_manifest(tmp_path, "T-0042")
    path.write_text(
        path.read_text(encoding="utf-8").replace("author: human", "author: nobody"),
        encoding="utf-8",
    )
    with pytest.raises(CryochamberError, match="does not pass tools.lint_manifests"):
        registry(tmp_path).list_cryo_tributes()


def test_a_draft_manifest_that_fails_the_linter_does_not_stop_the_sweep(tmp_path):
    """Full validation runs only for manifests claiming to be frozen — a
    half-finished draft elsewhere in ``tributes/`` is not this job's business."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    draft = write_manifest(tmp_path, "T-0043", status="draft", family="carry")
    draft.write_text(
        draft.read_text(encoding="utf-8").replace("author: human", "author: nobody"),
        encoding="utf-8",
    )
    assert [t.id for t in registry(tmp_path).list_cryo_tributes()] == ["T-0042"]


def test_get_refuses_a_tribute_that_is_not_frozen(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "status": "victor"})
    with pytest.raises(CryochamberError, match="not in the Cryochamber"):
        registry(tmp_path).get("T-0042")


def test_get_returns_the_frozen_tribute(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    assert registry(tmp_path).get("T-0042").id == "T-0042"


# -- the validated view -------------------------------------------------------


def test_a_listed_tribute_converts_to_a_validated_cryo_record(tmp_path):
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    record = registry(tmp_path).get("T-0042").cryo_record()

    assert isinstance(record, CryoRecord)
    assert record.tribute_id == "T-0042"
    assert record.frozen == "2026-11-02"
    assert record.predicates == (
        RevivalPredicate("maker_fee_tier", "<=", 0.0),
        RevivalPredicate("median_spread_bps_30d", "<", 4.0),
    )


def test_the_validated_record_drives_the_pure_warden_function_unchanged(tmp_path):
    """The registry feeds the logic that was already built and tested — it does
    not re-decide what 'tripped' means."""
    make_cryochamber(tmp_path, {"tribute_id": "T-0042"})
    record = registry(tmp_path).get("T-0042").cryo_record()

    tripped = evaluate_cryo_record(record, {"maker_fee_tier": -0.01, "median_spread_bps_30d": 3.5})
    assert tripped.tripped is True

    partial = evaluate_cryo_record(record, {"maker_fee_tier": -0.01, "median_spread_bps_30d": 9.0})
    assert partial.tripped is False
    assert len(partial.unsatisfied) == 1


def test_a_cryo_record_is_refused_for_a_tribute_with_no_predicates():
    """A freeze with no thaw condition can never re-enter the Arena, so it is
    not a record — ``CryoRecord``'s own refusal, reached through the roster
    shape rather than through a manifest."""
    with pytest.raises(ValueError, match="at least one revival predicate"):
        CryoTribute(id="T-0042", frozen="2026-11-02", reasons=("costs_exceed_edge",)).cryo_record()


# -- construction is inert ----------------------------------------------------


def test_constructing_the_registry_reads_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    CryochamberRegistry()
    assert list(tmp_path.iterdir()) == []


def test_nothing_is_cached_between_sweeps(tmp_path):
    """A manifest edited between nightly runs is seen by the next one."""
    reg = registry(tmp_path)
    make_cryochamber(tmp_path, {"tribute_id": "T-0042", "status": "draft"})
    assert reg.list_cryo_tributes() == []

    write_manifest(tmp_path, "T-0042")
    assert [t.id for t in reg.list_cryo_tributes()] == ["T-0042"]


def test_the_repos_own_cryochamber_reads_cleanly():
    """The real ``tributes/`` tree, exactly as committed: every manifest parses
    and the Cryochamber is currently empty. This is the one test here that
    touches the repo, and it only reads."""
    assert CryochamberRegistry().list_cryo_tributes() == []
