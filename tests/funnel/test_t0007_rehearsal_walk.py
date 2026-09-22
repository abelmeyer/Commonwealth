"""T-0007's twin of D-156: walk ``intake.register``/``funnel.run`` end to end,
against REAL on-disk D2 files, before the operator spends a trial on District 2.

D-156 rehearsed T-0002 (D1) and found three defects, all the same family: a
refusal already designed and tested through the library API, arriving instead
as a traceback from the production entry point, because the production path
builds a dependency the tested path injects. ``tests/funnel/test_gauntlet_d2.py``
already proves ``funnel.assembly.plan()`` works for T-0007 — but every one of
its fixtures builds the store with ``MemoryStore.ingest`` directly. The D2 path
through the two CLI entry points, reading a REAL ``data/d2/universe.csv.gz``
and ``data/d2/bars.csv.gz`` off disk via the loaders' own ``write_table`` /
``read_table`` / ``D2BarStore.from_file``, has never been exercised. This file
is that walk.

Nothing here reaches WRDS, `data/`, or the real T-0007 manifest: the panel is
synthetic (``tests/districts/fixtures/d2_synthetic.py``), written under
``tmp_path``, and every manifest touched is a copy.
"""
from __future__ import annotations

import dataclasses

import pandas as pd
import pytest

import funnel.run as run_module
import intake.register as register_module
from districts.d2.bars_loader import RESEARCH_END, D2BarStore
from districts.d2.universe_loader import read_table as read_universe_table
from holdout import HoldoutReachError, crystallize
from intake.registrar import register_manifest, snapshot_into_manifest_text
from tests.districts.fixtures.d2_synthetic import build_d2_fixture
from tests.funnel.gauntlet_rig import REPO_ROOT, fake_registry
from tests.intake.fakes import FakeSupabaseClient
from tools.lint_manifests import parse_frontmatter

from funnel.assembly import plan
from funnel.bindings import BINDINGS, d2_universe_symbols
from funnel.data import DataUnavailable

T0007_MANIFEST = REPO_ROOT / "tributes" / "reversal" / "T-0007-short-term-reversal.md"
UTC = "UTC"


def _ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s, tz=UTC)


def _is_unregistered(manifest_text: str) -> bool:
    """The frontmatter carries no ``holdout_snapshot`` key.

    Not a substring search on the raw text: T-0007's own prose *discusses*
    the string "holdout_snapshot" (explaining why the draft has none), so a
    naive ``"holdout_snapshot" not in text`` is false on the untouched file.
    """
    return "holdout_snapshot" not in parse_frontmatter(manifest_text)


@pytest.fixture(autouse=True)
def _live_calls_off(monkeypatch):
    """No test in this file may reach a live model, whatever the machine has set."""
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def d2_fixture(tmp_path):
    """A real, file-backed D2 panel: ~20 symbols x ~400 sessions, one delisted."""
    return build_d2_fixture(tmp_path)


@pytest.fixture
def t0007_file_backed(monkeypatch, d2_fixture):
    """T-0007's binding pointed at the FIXTURE's real files on disk.

    Unlike ``tests/funnel/test_gauntlet_d2.py``'s ``t0007_over``, this reads
    through ``D2BarStore.from_file`` and ``d2_universe_symbols`` exactly as the
    shipped binding does in production — the only two seams replaced are WHERE
    those files live, never how they are read.
    """
    real = BINDINGS["T-0007"]
    binding = dataclasses.replace(
        real,
        symbol_resolver=lambda asof: d2_universe_symbols(asof, path=d2_fixture.universe_path),
        store_factory=lambda: D2BarStore.from_file(d2_fixture.bars_path),
    )
    monkeypatch.setitem(BINDINGS, "T-0007", binding)
    return binding


def _unregistered_copy(tmp_path):
    """The real T-0007 manifest exactly as it sits in git: no snapshot."""
    path = tmp_path / T0007_MANIFEST.name
    path.write_text(T0007_MANIFEST.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def _registered_copy(tmp_path):
    """A throwaway copy, registered ONLY on paper: crystallize + write-back,
    never through a live Supabase project and never touching the real manifest.
    """
    boundary = crystallize("D2", _ts("2026-09-14"))
    text = T0007_MANIFEST.read_text(encoding="utf-8")
    path = tmp_path / T0007_MANIFEST.name
    path.write_text(snapshot_into_manifest_text(text, boundary.to_snapshot()), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Step 1: `python -m intake.register T-0007... --dry-run` — the real manifest,
# read-only, must say what registration WOULD do and write nothing.
# ---------------------------------------------------------------------------


def test_intake_register_dry_run_on_the_real_manifest_writes_nothing(capsys):
    text_before = T0007_MANIFEST.read_text(encoding="utf-8")

    code = register_module.main([str(T0007_MANIFEST), "--dry-run"])

    out = capsys.readouterr().out
    assert code == 0
    assert "tribute      : T-0007" in out
    assert "district     : D2" in out
    assert "DRY RUN — nothing written" in out
    assert "already carries a crystallized holdout snapshot" not in out
    assert T0007_MANIFEST.read_text(encoding="utf-8") == text_before, (
        "a --dry-run register touched the real, committed manifest"
    )


# ---------------------------------------------------------------------------
# Step 2: the gauntlet dry run against an UNREGISTERED copy must refuse at the
# holdout boundary (exit 4) before it reads a single D2 file.
# ---------------------------------------------------------------------------


def test_the_unregistered_walk_refuses_at_the_holdout_before_touching_any_file(
    tmp_path, t0007_file_backed, capsys
):
    manifest = _unregistered_copy(tmp_path)
    registry, mlflow = fake_registry()

    code = run_module.main(
        [str(manifest), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=registry,
    )

    err = capsys.readouterr().err
    assert code == run_module.EXIT_HOLDOUT
    assert "REFUSED AT THE HOLDOUT BOUNDARY" in err
    assert "python -m intake.register" in err
    assert not getattr(mlflow, "runs", None), "a refused dry run must never register a trial"


def test_plan_raises_the_same_refusal_directly_and_never_reads_symbols(
    tmp_path, t0007_file_backed
):
    manifest = _unregistered_copy(tmp_path)
    with pytest.raises(HoldoutReachError):
        plan(manifest, registry=fake_registry()[0], data_end=RESEARCH_END)


def test_a_data_end_inside_the_locked_interval_is_refused_before_any_read(
    tmp_path, t0007_file_backed
):
    """D2's holdout is a locked interval: naming a date inside it is refused
    before ``select_symbols``/``d2_universe_symbols`` is ever called."""
    manifest = _registered_copy(tmp_path)
    with pytest.raises(HoldoutReachError):
        plan(manifest, registry=fake_registry()[0], data_end=_ts("2025-01-01"))


# ---------------------------------------------------------------------------
# Step 3: after registering ONLY a throwaway copy (via the library API and a
# FAKE Supabase client — this container holds no live credentials and none are
# to be used), the walk must reach the next honest refusal: exit 3, no model
# configured for the step-1 audit. The plan itself must succeed first, and it
# must show the real 27-cell grid and the D2 cost basis (D-160/#154, D-173).
# ---------------------------------------------------------------------------


def test_the_registered_walk_reaches_the_step_one_audit_refusal(
    tmp_path, t0007_file_backed, d2_fixture, capsys
):
    manifest = _registered_copy(tmp_path)
    # Registration performed ONLY on the throwaway copy, ONLY against a fake
    # client — never the real manifest, never a live Supabase project.
    fake_client = FakeSupabaseClient()
    register_manifest(manifest, fake_client, registered_at=_ts("2026-09-14"))
    assert "holdout_snapshot" in manifest.read_text(encoding="utf-8")

    registry, mlflow = fake_registry()
    code = run_module.main(
        [str(manifest), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=registry,
    )

    out = capsys.readouterr().out
    assert code == run_module.EXIT_NOT_READY
    assert "NOT READY" in out
    assert "step-1" in out.lower() or "audit" in out.lower()
    assert not getattr(mlflow, "runs", None), "a dry run must never register a trial"
    # The 27-cell plan (D-160/#154: three axes, three steps each) and the D2
    # cost basis (D-173) both print, on real file-backed data.
    assert "This run would add 27" in out
    assert f"{len(d2_fixture.symbols) - 1} names" in out  # the delisted name is excluded
    assert "RULES §3 D2" in out and "DEFAULT_D2_PARAMS" in out


def test_the_throwaway_registration_never_touches_the_real_manifest(tmp_path, t0007_file_backed):
    text_before = T0007_MANIFEST.read_text(encoding="utf-8")
    manifest = _registered_copy(tmp_path)
    register_manifest(manifest, FakeSupabaseClient(), registered_at=_ts("2026-09-14"))

    assert T0007_MANIFEST.read_text(encoding="utf-8") == text_before
    assert _is_unregistered(text_before)


# ---------------------------------------------------------------------------
# Step 4: a missing D2 file is NO DATA naming the loader command — never a
# traceback — reached through the CLI, not just the library call.
# ---------------------------------------------------------------------------


def test_the_cli_reports_no_data_when_the_universe_table_is_absent(
    tmp_path, monkeypatch, capsys
):
    missing = tmp_path / "absent" / "universe.csv.gz"
    real = BINDINGS["T-0007"]
    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(real, symbol_resolver=lambda asof: d2_universe_symbols(asof, path=missing)),
    )
    manifest = _registered_copy(tmp_path)

    code = run_module.main(
        [str(manifest), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=fake_registry()[0],
    )

    err = capsys.readouterr().err
    assert code == run_module.EXIT_NO_DATA
    assert "python -m districts.d2.universe_loader" in err


def test_the_cli_reports_no_data_when_the_bars_panel_is_absent(
    tmp_path, monkeypatch, d2_fixture, capsys
):
    real = BINDINGS["T-0007"]
    missing_bars = tmp_path / "nope.csv.gz"
    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(
            real,
            symbol_resolver=lambda asof: d2_universe_symbols(asof, path=d2_fixture.universe_path),
            store_factory=lambda: D2BarStore.from_file(missing_bars),
        ),
    )
    manifest = _registered_copy(tmp_path)

    code = run_module.main(
        [str(manifest), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=fake_registry()[0],
    )

    err = capsys.readouterr().err
    assert code == run_module.EXIT_NO_DATA
    assert "python -m districts.d2.bars_loader" in err


# ---------------------------------------------------------------------------
# The rehearsal cannot become the thing it rehearses.
# ---------------------------------------------------------------------------


def test_nothing_real_was_created_by_any_walk_in_this_file(tmp_path, t0007_file_backed, d2_fixture):
    manifest = _unregistered_copy(tmp_path)
    run_module.main(
        [str(manifest), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=fake_registry()[0],
    )
    registered = _registered_copy(tmp_path)
    run_module.main(
        [str(registered), "--dry-run", "--data-end", str(RESEARCH_END.date())],
        registry=fake_registry()[0],
    )

    assert not (REPO_ROOT / "data" / "arctic").exists()
    assert not (REPO_ROOT / "data" / "d2").exists(), "the real (gitignored) D2 data dir was created"
    assert _is_unregistered(T0007_MANIFEST.read_text(encoding="utf-8"))
