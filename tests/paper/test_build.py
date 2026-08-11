"""Tests for the paper assembler's honesty invariants (paper/build.py).

Central claim under test: the rendered paper cannot hand-write a performance
number and cannot silently omit a results page — and the zero-tribute edition
(the "everything died" paper, RULES §7) renders cleanly from the sections as
shipped. Run with ``python -m pytest tests/paper``; they are pure-Python, so
pytest.ini's ``testpaths`` covers them and CI runs them on every push
(see paper/README.md).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from chronicle.records import build_entries
from paper.build import (
    GENERATED_SECTIONS,
    REQUIRED_MARKERS,
    BuildError,
    load_sections,
    render_paper,
)

# ---------------------------------------------------------------------------
# Fixture rows: the SPEC §7 / gamemaker.verdict shapes chronicle.records
# consumes, one tribute per lifecycle outcome. Mechanisms are abbreviated —
# intake's 200-char floor (D-057) is enforced at intake, not here.
# ---------------------------------------------------------------------------

TRIBUTE_ROWS = [
    {
        "id": "T-0001",
        "name": "funding_carry_xs_v1",
        "district": "D1",
        "family": "carry",
        "status": "victor",
        "mechanism": "Leveraged longs pay financing; we are the counterparty.",
        "trials_at_entry": 12,
    },
    {
        "id": "T-0002",
        "name": "ofi_alpha_v1",
        "district": "D1",
        "family": "microstructure",
        "status": "cryo",
        "mechanism": "Mechanical impact of net aggressive flow.",
        "trials_at_entry": 20,
        "cryo": {
            "frozen": "2026-11-02",
            "reasons": ["fees_exceed_edge"],
            "revival_predicates": [
                {"metric": "maker_fee_tier", "op": "<=", "value": 0.0}
            ],
        },
    },
    {
        "id": "T-0003",
        "name": "overfit_special_v1",
        "district": "D2",
        "family": "momentum",
        "status": "graveyard",
        "mechanism": "A plausible story that did not survive.",
        "trials_at_entry": 31,
        "death": {"cause": "pbo", "date": "2026-11-05"},
    },
]

VERDICT_ROWS = [
    {
        "tribute_id": "T-0001",
        "status": "judged",
        "disposition": "victor",
        "n_trials": 40,
        "holdout": "consistent",
        "judged_at": "2026-11-01T00:00:00Z",
        "gates": [
            {
                "gate": "dsr",
                "spec_step": 3,
                "status": "PASS",
                "value": 0.9612,
                "comparison": "DSR 0.9612 vs bar 0.80",
                "detail": {"sharpe": 1.8437},
            }
        ],
    },
    {
        "tribute_id": "T-0003",
        "status": "judged",
        "disposition": "graveyard",
        "n_trials": 40,
        "judged_at": "2026-11-05T00:00:00Z",
        "gates": [
            {
                "gate": "pbo",
                "spec_step": 4,
                "status": "FAIL",
                "value": 0.71,
                "comparison": "PBO 0.71 vs bar 0.20 (fail above 0.50)",
            }
        ],
    },
]


def _mixed_entries():
    return build_entries(TRIBUTE_ROWS, VERDICT_ROWS)


# ---------------------------------------------------------------------------
# The zero-tribute edition — the skeleton's acceptance criterion.
# ---------------------------------------------------------------------------

class TestZeroTributeEdition:
    def test_renders_cleanly_from_shipped_sections(self):
        paper = render_paper((), 0)
        assert paper.startswith("---\n")
        assert "edition: zero-tribute skeleton" in paper
        assert "n_trials_global: 0" in paper

    def test_empty_states_are_generated_not_asserted(self):
        paper = render_paper((), 0)
        # chronicle's own empty-state strings, proving the splice happened
        assert "Nobody has died yet" in paper
        assert "No tribute has a Deflated Sharpe Ratio gate on record yet" in paper
        # the appendix's generated empty state
        assert "No tribute records on the appendix yet" in paper

    def test_no_unresolved_markers_survive(self):
        paper = render_paper((), 0)
        assert "chronicle:" not in paper

    def test_every_shipped_section_present(self):
        paper = render_paper((), 0)
        for heading in (
            "# The Trading Games",
            "# 1 · Motivation",
            "# 2 · Pre-registration",
            "# 3 · Data",
            "# 4 · The gauntlet",
            "# 5 · Costs",
            "# 6 · The kill list",
            "# 7 · Results",
            "# 8 · Limitations",
            "# 9 · Capacity",
            "# Appendix · Per-tribute records",
        ):
            assert heading in paper, f"missing section heading: {heading}"

    def test_single_frontmatter_block_at_top_only(self):
        paper = render_paper((), 0)
        # Exactly one YAML frontmatter open at the very top; section files'
        # own frontmatter must have been stripped (no other line-anchored
        # '---' pair immediately following a blank line then key: value is
        # cheap to over-fit; instead assert none of the per-section
        # frontmatter keys leaked through).
        assert paper.count("paper_section:") == 0

    def test_deterministic(self):
        assert render_paper((), 0) == render_paper((), 0)


# ---------------------------------------------------------------------------
# With records: every tribute appears; numbers flow only from the records.
# ---------------------------------------------------------------------------

class TestWithRecords:
    def test_every_tribute_appears(self):
        paper = render_paper(_mixed_entries(), 40)
        for tribute_id in ("T-0001", "T-0002", "T-0003"):
            assert tribute_id in paper, f"{tribute_id} dropped from the paper"

    def test_death_carries_its_cause(self):
        paper = render_paper(_mixed_entries(), 40)
        assert "pbo" in paper
        assert "Graveyard" in paper

    def test_cryo_predicates_render(self):
        paper = render_paper(_mixed_entries(), 40)
        assert "fees_exceed_edge" in paper
        assert "maker_fee_tier" in paper

    def test_numbers_come_from_the_records(self):
        # These values exist ONLY in the fixture rows, not in any section
        # source — their presence proves the tables are generated.
        paper = render_paper(_mixed_entries(), 40)
        assert "0.9612" in paper  # deflated Sharpe from the verdict row
        assert "1.8437" in paper  # raw Sharpe from the dsr gate detail
        assert "n_trials_global: 40" in paper

    def test_edition_flips_with_records(self):
        paper = render_paper(_mixed_entries(), 40)
        assert "edition: with-records" in paper
        assert "n_graveyard: 1" in paper
        assert "n_cryo: 1" in paper
        assert "n_victor: 1" in paper


# ---------------------------------------------------------------------------
# Fail-closed assembler: the invariants must be able to fail.
# ---------------------------------------------------------------------------

def _sections_with_all_markers():
    """A minimal valid section set: all four markers, one use each."""
    return [
        ("00_front.md", "# Paper\n"),
        ("06_kill_list.md", "# Kill list\n\n<!-- chronicle:kill_list -->\n"),
        (
            "07_results.md",
            "# Results\n\n<!-- chronicle:index -->\n\n<!-- chronicle:sharpe_comparison -->\n",
        ),
        ("10_appendix_tributes.md", "# Appendix\n\n<!-- chronicle:tribute_pages -->\n"),
    ]


class TestFailClosed:
    def test_minimal_marker_set_builds(self):
        assert render_paper((), 0, sections=_sections_with_all_markers())

    def test_missing_kill_list_marker_fails(self):
        sections = [
            (name, text)
            for name, text in _sections_with_all_markers()
            if name != "06_kill_list.md"
        ]
        with pytest.raises(BuildError, match="kill_list"):
            render_paper((), 0, sections=sections)

    def test_duplicated_marker_fails(self):
        sections = _sections_with_all_markers() + [
            ("99_extra.md", "<!-- chronicle:kill_list -->\n")
        ]
        with pytest.raises(BuildError, match="kill_list"):
            render_paper((), 0, sections=sections)

    def test_unknown_marker_fails(self):
        sections = _sections_with_all_markers() + [
            ("99_extra.md", "<!-- chronicle:equity_curve -->\n")
        ]
        with pytest.raises(BuildError, match="unknown Chronicle marker"):
            render_paper((), 0, sections=sections)

    def test_handwritten_table_in_generated_section_fails(self):
        sections = _sections_with_all_markers()
        sections[1] = (
            "06_kill_list.md",
            "# Kill list\n\n| id | sharpe |\n|---|---|\n| T-9999 | 3.0 |\n\n"
            "<!-- chronicle:kill_list -->\n",
        )
        with pytest.raises(BuildError, match="hand-written table"):
            render_paper((), 0, sections=sections)

    def test_generated_table_in_nongenerated_section_is_allowed(self):
        # Methodology sections may carry tables (e.g. the RULES §4 slate);
        # the guard is scoped to results-designated sections only.
        sections = _sections_with_all_markers() + [
            ("02_pre.md", "| hypothesis | sign |\n|---|---|\n| H1 | positive |\n")
        ]
        assert render_paper((), 0, sections=sections)


# ---------------------------------------------------------------------------
# The shipped section files themselves.
# ---------------------------------------------------------------------------

class TestShippedSections:
    def test_generated_sections_carry_no_handwritten_tables(self):
        for name, text in load_sections():
            if name in GENERATED_SECTIONS:
                table_rows = [
                    ln for ln in text.splitlines() if ln.lstrip().startswith("|")
                ]
                assert table_rows == [], f"{name} carries hand-written table rows"

    def test_all_required_markers_present_once_across_shipped_sections(self):
        joined = "\n".join(text for _, text in load_sections())
        for marker in REQUIRED_MARKERS:
            assert joined.count(f"chronicle:{marker}") == 1


# ---------------------------------------------------------------------------
# The amendment record must stay complete.
#
# §2 claims to walk "every amendment made since" the pre-registration was
# committed. That claim decays silently: RULES.md gains an amendment, the
# paper keeps telling the older story, and the decay is invisible because
# nothing in the build knows how many amendments exist. This test makes the
# paper fail loudly instead — the same failure mode the rest of the build's
# invariants exist to prevent (RULES §7).
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Matches both amendment heading styles RULES.md uses ("**Amendment 1 · …"
#: and "## Amendment 3 — …") as well as in-text references; the maximum is
#: what identifies the newest amendment, not the individual hits.
AMENDMENT_RE = re.compile(r"Amendment (\d+)")


def _section(name: str) -> str:
    return dict(load_sections())[name]


class TestAmendmentRecord:
    def test_every_rules_amendment_appears_in_the_preregistration_section(self):
        rules = (REPO_ROOT / "RULES.md").read_text(encoding="utf-8")
        newest = max(int(n) for n in AMENDMENT_RE.findall(rules))
        prereg = _section("02_preregistration.md")
        for n in range(1, newest + 1):
            assert f"Amendment {n}" in prereg, (
                f"RULES.md has Amendment {n} but paper §2 never mentions it — "
                "§2 claims to walk the amendment record in full (RULES §7)"
            )

    def test_the_section_does_not_claim_an_amendment_rules_does_not_have(self):
        rules = (REPO_ROOT / "RULES.md").read_text(encoding="utf-8")
        newest = max(int(n) for n in AMENDMENT_RE.findall(rules))
        prereg = _section("02_preregistration.md")
        assert f"Amendment {newest + 1}" not in prereg

    def test_amendment_5_is_recorded_as_a_rescission_not_a_tightening(self):
        # The direction is the load-bearing part: Amendment 5 undoes part of
        # Amendment 4's application (D-117). A future edit that files it as an
        # ordinary tightening would misstate the chain.
        prereg = _section("02_preregistration.md")
        assert "rescission" in prereg or "rescinds" in prereg

    def test_limitations_state_the_residual_optimism_the_revert_does_not_cover(self):
        # D-117's honest statement: the restored 2.0 bps guess does not cover
        # the measured +4.7 bps of optimism, so verdicts produced before the
        # recorder fix carry the caveat. §8 must say so.
        limitations = _section("08_limitations.md")
        assert "+4.7" in limitations
        assert "2.0 bps" in limitations
        assert "caveat" in limitations

    def test_costs_section_reports_the_validation_that_forced_the_rescission(self):
        costs = _section("05_costs.md")
        for figure in ("+4.708", "+4.365", "9 of 200", "3 of 200", "248"):
            assert figure in costs, f"§5 no longer reports {figure!r}"
