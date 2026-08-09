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
}


def test_expected_manifest_count():
    assert len(MANIFESTS) == 4, f"expected the four slate drafts, found {MANIFESTS}"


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
