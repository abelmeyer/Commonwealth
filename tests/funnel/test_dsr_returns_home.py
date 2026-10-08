"""D-207: a District 2 tribute's returns series never leaves the home node.

District 2 is CRSP-derived and the WRDS academic licence keeps CRSP data on
the account holder's machine (D-142). D-198 put every tribute's DSR-scored
series in ``verdicts.stats``; for a licensed district that key now holds a
values-free stub and the series lives in a gitignored file under ``data/``.
These tests pin: the licensed set; no value reaches Supabase or the local
record; the home-node file re-scores to the verdict's own DSR; the droplet
reports the tribute instead of failing; a tampered file is refused; and
Districts 1 and 3 are byte-for-byte unchanged.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from flows.dsr_recheck_flow import (
    STATUS_HELD_AT_HOME,
    DsrRecheckError,
    judged_row,
    recheck_batch,
    run_once,
)
from funnel import dsr_returns as codec
from funnel.rehearsal import honest_sweep
from funnel.run import write_artifacts
from gamemaker.gauntlet import run_gauntlet
from tests.flows.fakes import FakeAlerter, fixed_clock
from tests.funnel.fakes import build_rig

TRIBUTE = "T-0977"


def _run(tmp_path: Path, district: str, *, home: Path):
    sweep = honest_sweep()
    rig = build_rig(
        tmp_path / district,
        runner_factory=lambda registry, tid: sweep.runner(
            registry=registry, tribute_id=tid, district=district
        ),
        tribute_id=TRIBUTE,
        manifest={"district": district},
        with_store=True,
        home_returns_root=home,
    )
    record = rig.run()
    rows = rig.supabase.rows("verdicts")
    assert len(rows) == 1
    row = json.loads(json.dumps(rows[0]))  # what the jsonb column hands back
    return rig, record, row, row["stats"]


def _tribute(district: str) -> dict:
    return {"id": TRIBUTE, "family": "carry", "district": district}


class _Counter:
    def __init__(self, n):
        self.n = n

    def trial_count(self, *, family, district):
        return self.n


class _Source:
    def __init__(self, rows):
        self.rows = rows

    def judged_tributes(self):
        return list(self.rows)


@pytest.fixture
def d2(tmp_path):
    home = tmp_path / "home" / "data" / "dsr-returns"
    rig, record, row, stats = _run(tmp_path, "D2", home=home)
    return home, rig, record, row, stats


# -- the licensed set ---------------------------------------------------------


def test_district_2_is_licensed_and_districts_1_and_3_are_not():
    assert "D2" in codec.LICENSED_DISTRICTS
    assert codec.data_stays_home("D2") and codec.data_stays_home("d2")
    assert not codec.data_stays_home("D1")
    assert not codec.data_stays_home("D3")
    assert not codec.data_stays_home(None)


# -- what leaves the home node ------------------------------------------------


def test_a_d2_verdict_sends_a_stub_with_no_values_and_keeps_them_locally(d2):
    home, _, record, row, stats = d2
    stub = stats[codec.STATS_KEY]

    assert codec.is_home_stub(stub)
    assert "values" not in stub
    assert set(stub) == {
        "schema", "storage", "source", "n_obs", "n_trials_at_judgment",
        "sr_variance", "dsr_at_judgment", "sha256", "note",
    }
    assert stub["storage"] == "home-node-local"
    assert "D-142" in stub["note"]

    path = codec.home_path(home, TRIBUTE, stub["sha256"])
    local = json.loads(path.read_text(encoding="utf-8"))
    assert len(local["values"]) == stub["n_obs"] > 10
    values, why = codec.decode(local)
    assert why == "" and values == local["values"]

    # No single value's text reaches the stored verdict row, anywhere in it.
    blob = json.dumps(row)
    assert not [v for v in local["values"][:50] if v != 0 and repr(v) in blob]

    # Summary statistics still go as today.
    assert row["dsr"] == pytest.approx(stub["dsr_at_judgment"], abs=0)
    assert row["n_trials"] == stub["n_trials_at_judgment"]
    assert any(g["gate"] == "dsr" for g in stats["gates"])

    # The record's artifact (and so the local run directory) carries the stub.
    assert record.artifact(codec.ARTIFACT_KEY).payload == stub


def test_the_local_run_directory_holds_the_stub_not_the_values(d2, tmp_path):
    home, _, record, _, stats = d2
    out = tmp_path / "out"
    write_artifacts(record, out)
    filed = json.loads((out / record.artifact_ref(codec.ARTIFACT_KEY)).read_text())
    assert filed == stats[codec.STATS_KEY]
    assert "values" not in (out / "record.json").read_text()


def test_decode_refuses_a_stub_and_points_at_read_home(d2):
    stats = d2[4]
    values, why = codec.decode(stats[codec.STATS_KEY])
    assert values is None and "read_home" in why


# -- the re-check -------------------------------------------------------------


def test_the_home_node_reads_it_back_and_rescores_identically(d2):
    home, _, _, row, stats = d2
    source_row = judged_row(_tribute("D2"), row, stats, home_root=home, home_node=True)
    assert source_row["returns_note"] is None
    assert source_row["returns_held_at_home"] is False

    result = recheck_batch(
        _Source([source_row]), _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock()
    )
    outcome = result.outcomes[0]
    assert outcome.status in ("clears", "decayed")
    assert outcome.dsr_today == pytest.approx(row["dsr"], abs=1e-12)

    more = recheck_batch(
        _Source([source_row]), _Counter(row["n_trials"] * 50), FakeAlerter(), clock=fixed_clock()
    )
    assert more.outcomes[0].dsr_today < outcome.dsr_today  # the bar still rises


def test_where_the_file_is_absent_the_tribute_is_reported_not_failed(d2, tmp_path):
    _, _, _, row, stats = d2
    droplet = tmp_path / "droplet" / "data" / "dsr-returns"
    source_row = judged_row(_tribute("D2"), row, stats, home_root=droplet)
    assert source_row["returns"] is None
    assert source_row["returns_held_at_home"] is True

    result = run_once(  # does not raise: this is not a failed night
        _Source([source_row]), _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock()
    )
    outcome = result.outcomes[0]
    assert outcome.status == STATUS_HELD_AT_HOME
    assert "returns held on the home node — re-check runs there" in outcome.detail
    assert result.ok and result.held_at_home == (TRIBUTE,)
    assert result.unreadable == ()
    assert "1 held on the home node" in result.summary()
    assert result.artifact_data()["held_on_home_node"] == [TRIBUTE]


def test_on_the_home_node_a_missing_file_is_unreadable(d2, tmp_path):
    _, _, _, row, stats = d2
    empty = tmp_path / "empty" / "data" / "dsr-returns"
    source_row = judged_row(_tribute("D2"), row, stats, home_root=empty, home_node=True)
    assert source_row["returns_held_at_home"] is False
    with pytest.raises(DsrRecheckError):
        run_once(_Source([source_row]), _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock())


def _tamper_values_and_rehash(local):
    local["values"] = [-v for v in local["values"]]
    local["sha256"] = codec._digest(local["values"])


@pytest.mark.parametrize(
    "tamper, expect",
    [
        (lambda p: p["values"].__setitem__(0, p["values"][0] + 1e-3), "sha256"),
        (_tamper_values_and_rehash, "does not match the stub"),
        (lambda p: p.update(dsr_at_judgment=0.99), "dsr_at_judgment"),
        (lambda p: p.update(n_trials_at_judgment=1), "n_trials_at_judgment"),
    ],
)
def test_a_tampered_home_file_is_refused(d2, tamper, expect):
    home, _, _, row, stats = d2
    stub = stats[codec.STATS_KEY]
    original = codec.home_path(home, TRIBUTE, stub["sha256"])
    local = json.loads(original.read_text())
    tamper(local)
    # Write where the stub will look: the stub's sha is what locates the file.
    original.write_text(json.dumps(local))

    source_row = judged_row(_tribute("D2"), row, stats, home_root=home, home_node=True)
    assert source_row["returns"] is None
    assert expect in source_row["returns_note"]
    assert source_row["returns_held_at_home"] is False
    with pytest.raises(DsrRecheckError) as err:
        run_once(_Source([source_row]), _Counter(row["n_trials"]), FakeAlerter(), clock=fixed_clock())
    assert err.value.result.unreadable == (TRIBUTE,)


def test_an_unparseable_home_file_is_refused(d2):
    home, _, _, row, stats = d2
    codec.home_path(home, TRIBUTE, stats[codec.STATS_KEY]["sha256"]).write_text("{not json")
    values, why, missing = codec.read_home(stats[codec.STATS_KEY], tribute_id=TRIBUTE, root=home)
    assert values is None and not missing and "unreadable" in why


# -- writes that must not happen ----------------------------------------------


def test_the_home_root_inside_the_repo_must_be_under_data(d2):
    from districts.d2.universe_loader import REPO_ROOT, LicenceViolation

    home, _, _, _, stats = d2
    local = json.loads(
        codec.home_path(home, TRIBUTE, stats[codec.STATS_KEY]["sha256"]).read_text()
    )
    with pytest.raises(LicenceViolation):
        codec.keep_at_home(local, tribute_id=TRIBUTE, root=REPO_ROOT / "tributes" / "leak")
    assert not (REPO_ROOT / "tributes" / "leak").exists()


def test_a_failed_home_write_files_a_stub_never_the_values(tmp_path):
    from districts.d2.universe_loader import REPO_ROOT

    bad_root = REPO_ROOT / "docs" / "never-here"
    _, record, row, stats = _run(tmp_path, "D2", home=bad_root)[0:4]
    stub = stats[codec.STATS_KEY]
    assert "values" not in stub and "LicenceViolation" in stub["write_error"]
    assert not bad_root.exists()
    values, why, missing = codec.read_home(stub, tribute_id=TRIBUTE, root=bad_root)
    assert values is None and not missing and "never wrote" in why


def test_home_path_refuses_names_that_could_traverse(tmp_path):
    with pytest.raises(ValueError):
        codec.home_path(tmp_path, "../T-0001", "a" * 64)
    with pytest.raises(ValueError):
        codec.home_path(tmp_path, "T-0001", "../../etc")


# -- Districts 1 and 3: byte-for-byte what D-198 filed -------------------------


@pytest.mark.parametrize("district", ["D1", "D3"])
def test_districts_1_and_3_are_unchanged(tmp_path, monkeypatch, district):
    """The stored payload is exactly D-198's encode() of the verdict the
    funnel judged — values included — and nothing is written at home."""
    import funnel.runner as runner_module

    judged = []

    def spy(*args, **kwargs):
        judged.append(run_gauntlet(*args, **kwargs))
        return judged[-1]

    monkeypatch.setattr(runner_module, "run_gauntlet", spy)
    home = tmp_path / "home"
    _, _, _, stats = _run(tmp_path, district, home=home)
    expected = json.loads(json.dumps(codec.encode(judged[0])))
    assert json.dumps(stats[codec.STATS_KEY]) == json.dumps(expected)
    assert len(stats[codec.STATS_KEY]["values"]) == expected["n_obs"]
    assert not home.exists()  # nothing written at home for an unlicensed district


def test_d2_and_d1_differ_only_in_the_returns_key(tmp_path):
    _, _, row_1, stats_1 = _run(tmp_path, "D1", home=tmp_path / "h1")
    _, _, row_2, stats_2 = _run(tmp_path, "D2", home=tmp_path / "h2")
    full, stub = stats_1.pop(codec.STATS_KEY), stats_2.pop(codec.STATS_KEY)
    assert (stats_1["metadata"].pop("district"), stats_2["metadata"].pop("district")) == ("D1", "D2")
    assert stats_1 == stats_2
    assert (row_1["dsr"], row_1["pbo"], row_1["n_trials"]) == (
        row_2["dsr"], row_2["pbo"], row_2["n_trials"],
    )
    assert codec.home_stub(full) == stub
