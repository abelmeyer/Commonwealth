"""The draft manifests are linter-clean and carry the RULES §4 text verbatim.

Two properties: (1) every manifest under ``tributes/`` passes
``tools.lint_manifests`` (SPEC §7 schema, mechanism floor, pre-committed
kill criteria, LOCKED holdout); (2) each manifest's mechanism contains its
hypothesis's RULES §4 mechanism sketch VERBATIM — the charter's "as
registered, never improved" made checkable. If someone rewords the
registered mechanism in a manifest, (2) fails.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tools.lint_manifests import lint_file, parse_frontmatter

REPO_ROOT = Path(__file__).resolve().parents[2]
TRIBUTES = REPO_ROOT / "tributes"

MANIFESTS = sorted(TRIBUTES.rglob("*.md"))

# RULES §4, verbatim: (manifest name, mechanism sketch, predicted sign).
RULES_TEXT = {
    "funding_carry_xs": (
        "Leveraged retail longs pay financing; we are the counterparty",
        "Short crowded-funding side earns carry",
    ),
    "order_flow_imbalance_cks": (
        "Mechanical price impact of net aggressive flow",
        "OFI positively predicts short-horizon returns",
    ),
    "liquidation_cascade_reversal": (
        "Forced deleveraging is price-insensitive; liquidity providers demand compensation",
        "Post-cascade short-horizon reversal",
    ),
    "cross_venue_lead_lag": (
        "Deepest venue impounds information first",
        "Thin venues follow; likely NOT tradeable after fees",
    ),
    # H8's registered row names three limbs; T-0006 implements the first and
    # says so. Quoting the whole row verbatim is what keeps a narrowing
    # honest: a tribute may take one of the named limbs, never add one.
    # H7's registered row, both halves. The predicted-sign half is the one
    # that matters here: "stronger when NOT volume-confirmed" is a comparative
    # claim, so a manifest that quoted only "reversal" would be registering a
    # different, older and much weaker hypothesis.
    "short_term_reversal": (
        "Liquidity provision to non-informational demand",
        "Reversal stronger when move was NOT volume-confirmed",
    ),
    # T-0008 is T-0006's sibling: the same first limb of H8 on the 15-minute
    # crypto series D-162 added. Same row, quoted whole, for the same reason.
    "kalshi_15m_favourite": (
        "Retail lottery preference; slow updating vs. public nowcasts; segmented markets pricing the same event",
        "Fade extremes; follow nowcast gaps; trade cross-market disagreement toward the deeper market",
    ),
    "kalshi_longshot_fade": (
        "Retail lottery preference; slow updating vs. public nowcasts; segmented markets pricing the same event",
        "Fade extremes; follow nowcast gaps; trade cross-market disagreement toward the deeper market",
    ),
}


def test_every_manifest_is_a_registered_slate_draft():
    """One map, one count. A new manifest lands here or fails — which is the
    point: a tribute whose name is not a registered hypothesis has no
    pre-registration behind it."""
    assert len(MANIFESTS) == len(RULES_TEXT), (
        f"expected one manifest per registered slate draft ({sorted(RULES_TEXT)}), "
        f"found {[p.name for p in MANIFESTS]}"
    )


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_manifest_is_linter_clean(path):
    assert lint_file(path) == []


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_manifest_mechanism_quotes_rules_verbatim(path):
    data = parse_frontmatter(path.read_text(encoding="utf-8"))
    name = data["name"]
    assert name in RULES_TEXT, f"manifest {name!r} is not a registered slate hypothesis"
    mechanism_sketch, predicted_sign_text = RULES_TEXT[name]
    assert mechanism_sketch in data["mechanism"], (
        f"{path.name}: RULES §4 mechanism text is not quoted verbatim"
    )
    assert predicted_sign_text in data["mechanism"], (
        f"{path.name}: RULES §4 predicted-sign text is not quoted verbatim"
    )


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_manifest_is_a_draft_that_never_registered(path):
    """No manifest in this package may claim any post-intake status or a
    nonzero trial snapshot — drafts spend nothing."""
    data = parse_frontmatter(path.read_text(encoding="utf-8"))
    assert data["status"] == "draft"
    assert data["trials_at_entry"] == 0
    assert data["capacity_estimate_usd"] is None  # filled by the Arena, later


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_draft_manifest_carries_no_holdout_snapshot(path):
    """The holdout boundary is crystallized BY intake at registration and
    written back into the file (D-120). A draft that ships one is either
    claiming a registration that never happened or asserting a boundary it
    chose for itself — and RULES §1 exists so nobody chooses their own."""
    data = parse_frontmatter(path.read_text(encoding="utf-8"))
    assert "holdout_snapshot" not in data
    assert data["holdout_period"] == "LOCKED"


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_kill_criteria_are_machine_readable_single_key_thresholds(path):
    """Kill criteria are pre-registration commitments, so they have to be
    checkable without a human reading prose: each entry is one
    ``{name: threshold}`` mapping."""
    data = parse_frontmatter(path.read_text(encoding="utf-8"))
    criteria = data["kill_criteria"]
    assert isinstance(criteria, list) and criteria
    for entry in criteria:
        assert isinstance(entry, dict) and len(entry) == 1, entry
        [(name, value)] = entry.items()
        assert isinstance(name, str) and name
        assert isinstance(value, (int, float)) and not isinstance(value, bool), entry


def test_h3_kill_criteria_are_pinned_at_their_pre_registered_values():
    """H3's thresholds were derived from its mechanism paragraph before any
    return series was computed (manifest, "Why each pre-committed threshold
    is where it is"). Pinning them here makes a later quiet loosening — the
    single most valuable thing a pre-registration can prevent — show up as a
    failing test rather than as a diff nobody reads."""
    [path] = [p for p in MANIFESTS if p.name.startswith("T-0004")]
    data = parse_frontmatter(path.read_text(encoding="utf-8"))
    merged = {k: v for entry in data["kill_criteria"] for k, v in entry.items()}
    assert merged == {
        "dsr_below": 0.0,
        "pbo_above": 0.5,
        "live_dd_pct": 8,
        "cascade_events_below": 30,
        "net_edge_bps_below": 0.0,
        "conditional_lift_ratio_below": 1.5,
        "severity_slope_below": 0.0,
        "reversal_half_life_above_min": 120,
    }
    assert data["predicted_sign"] == "positive"
    assert data["horizon"] == "30m"
