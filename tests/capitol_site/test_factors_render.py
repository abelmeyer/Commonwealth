"""SPEC §11 factor attribution on the Tribute dossiers page — rendered by the
SHIPPED JavaScript, not re-implemented here (same discipline as
``test_render_states.py``).

Three claims, matching ``funnel.attribution``'s own contract:

1. **Honest-empty, distinctly worded.** The populated world has a registered
   tribute and no verdict yet, so factor attribution has nothing to report —
   and the page must say so in words that could not be mistaken for "could
   not read the file".
2. **A live attribution renders real bars.** alpha, the R² bar, the largest
   exposure and the repackaged-beta flag all reach the page.
3. **`unavailable` reads as could-not-read, never as the empty case.**
"""
from __future__ import annotations

import html as htmllib
import json
import shutil
import subprocess

import pytest

from tests.capitol_site.conftest import FIXTURES, NOW_ISO, REPO_ROOT, HARNESS, node_binary, requires_node

pytestmark = requires_node


def _render_dir(directory):
    proc = subprocess.run(
        [node_binary(), str(HARNESS), str(directory), NOW_ISO],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _populated_copy(tmp_path, name="world"):
    world_dir = tmp_path / name
    shutil.copytree(FIXTURES / "populated", world_dir)
    return world_dir


def test_no_verdict_yet_reads_as_nothing_to_attribute_not_could_not_read(tmp_path):
    result = _render_dir(_populated_copy(tmp_path))
    markup = htmllib.unescape(result["pages"]["tributes"])

    assert result["factors"]["state"] == "empty"
    assert "no factor attribution yet" in markup
    assert "runs after this tribute's verdict" in markup
    # never the could-not-read wording in this world
    assert "factor attribution could not be read" not in markup


def test_a_live_attribution_renders_alpha_r_squared_and_the_largest_exposure(tmp_path):
    world_dir = _populated_copy(tmp_path)
    verdicts_doc = json.loads((world_dir / "verdicts.json").read_text())
    verdicts_doc["provenance"]["status"] = "live"
    verdicts_doc["provenance"].pop("note", None)
    verdicts_doc["data"]["verdicts"] = [{
        "tribute_id": "TG-001", "outcome": "no_graduation", "holdout_status": "not_run",
        "graduation_blockers": ["holdout locked (RULES §1)"],
        "gates": [{"gate": "dsr", "status": "PASS"}],
    }]
    (world_dir / "verdicts.json").write_text(json.dumps(verdicts_doc, indent=2, sort_keys=True))

    factors_doc = json.loads((world_dir / "factors.json").read_text())
    factors_doc["provenance"]["status"] = "live"
    factors_doc["provenance"].pop("note", None)
    factors_doc["data"]["factors"] = [{
        "tribute_id": "TG-001",
        "ran": True,
        "alpha": 0.00041,
        "loadings": {"market": 0.87, "size": -0.05, "momentum": 0.11, "carry": None},
        "r_squared": 0.732,
        "factor_contribution": {"market": 0.014, "size": -0.001, "momentum": 0.002, "carry": None},
        "residual_contribution": 0.0008,
        "total_return": 0.0169,
        "n_periods": 48,
        "is_repackaged_beta": True,
    }]
    (world_dir / "factors.json").write_text(json.dumps(factors_doc, indent=2, sort_keys=True))

    result = _render_dir(world_dir)
    markup = result["pages"]["tributes"]
    plain = htmllib.unescape(markup)

    card = result["factors"]["byTribute"]["TG-001"]
    assert card["ran"] is True
    assert card["r_squared_pct"] == pytest.approx(73.2)
    assert card["largest_exposure"] == {"name": "market", "value": "0.870"}
    assert card["is_repackaged_beta"] is True

    assert "width:73.2%" in markup
    assert "0.0004" in plain  # alpha, 4dp
    assert "market (0.870)" in plain
    assert "mostly known factors" in plain


def test_a_ran_false_attribution_names_the_reason_not_a_could_not_read(tmp_path):
    world_dir = _populated_copy(tmp_path)
    verdicts_doc = json.loads((world_dir / "verdicts.json").read_text())
    verdicts_doc["provenance"]["status"] = "live"
    verdicts_doc["provenance"].pop("note", None)
    verdicts_doc["data"]["verdicts"] = [{
        "tribute_id": "TG-001", "outcome": "no_graduation", "holdout_status": "not_run",
        "graduation_blockers": ["holdout locked (RULES §1)"], "gates": [],
    }]
    (world_dir / "verdicts.json").write_text(json.dumps(verdicts_doc, indent=2, sort_keys=True))

    factors_doc = json.loads((world_dir / "factors.json").read_text())
    factors_doc["provenance"]["status"] = "live"
    factors_doc["provenance"].pop("note", None)
    factors_doc["data"]["factors"] = [{
        "tribute_id": "TG-001", "ran": False,
        "error": "InsufficientDataError: factor_return_panel needs at least 2 assets, got 0",
    }]
    (world_dir / "factors.json").write_text(json.dumps(factors_doc, indent=2, sort_keys=True))

    markup = htmllib.unescape(_render_dir(world_dir)["pages"]["tributes"])
    assert "could not compute a result" in markup
    assert "InsufficientDataError" in markup


def test_unavailable_factors_reads_as_could_not_read_distinct_from_empty(tmp_path):
    world_dir = _populated_copy(tmp_path)
    factors_doc = json.loads((world_dir / "factors.json").read_text())
    factors_doc["provenance"]["status"] = "unavailable"
    factors_doc["provenance"]["note"] = "no Supabase credentials configured"
    factors_doc["data"] = {"factors": []}
    (world_dir / "factors.json").write_text(json.dumps(factors_doc, indent=2, sort_keys=True))

    result = _render_dir(world_dir)
    markup = htmllib.unescape(result["pages"]["tributes"])

    assert result["factors"]["state"] == "unavailable"
    assert "factor attribution" in markup
    assert "no Supabase credentials configured" in markup
    assert "no factor attribution yet" not in markup
