"""Attack surface 4 — can a hand-written number reach a results section?

The claim under attack, from ``paper/__init__.py``: "**no performance number in
the rendered paper is ever hand-written**" and from ``paper/build.py``: "a
results-designated section whose *static* source carries a Markdown table fails
the build — the only tables those sections may contain are the generated ones,
so a performance number cannot be hand-written into them"; and "every required
Chronicle page must be spliced exactly once".

The implemented check is one line: *a line whose first non-space character is a
pipe, in one of three named files*. Five routes past it are demonstrated below,
each carrying a fabricated Sharpe of 3.10 into the rendered paper. The
marker-counting half of the contract is stronger — deletion and duplication
both fail the build — but it counts marker **uses**, not whether the spliced
page is visible, so wrapping the marker in an outer HTML comment ships a paper
whose kill list is commented out.
"""
from __future__ import annotations

import pytest

from chronicle.records import build_entries
from paper.build import GENERATED_SECTIONS, REQUIRED_MARKERS, BuildError, load_sections, render_paper

FAKE_SHARPE = "3.10"

TRIBUTE_ROWS = [
    {
        "id": "T-0003", "name": "overfit_special_v1", "district": "D2", "family": "momentum",
        "status": "graveyard", "mechanism": "A plausible story that did not survive.",
        "trials_at_entry": 31, "death": {"cause": "pbo", "date": "2026-11-05"},
    },
]
VERDICT_ROWS = [
    {
        "tribute_id": "T-0003", "status": "judged", "disposition": "graveyard", "n_trials": 40,
        "judged_at": "2026-11-05T00:00:00Z",
        "gates": [{"gate": "pbo", "spec_step": 4, "status": "FAIL", "value": 0.71,
                   "comparison": "PBO 0.71 vs bar 0.20 (fail above 0.50)"}],
    },
]


@pytest.fixture()
def sections():
    return load_sections()


def _with_appendix(sections, name, extra):
    return [(n, (t + extra) if n == name else t) for n, t in sections]


def _replacing(sections, name, text):
    return [(n, text if n == name else t) for n, t in sections]


# --------------------------------------------------------------------- armor


def test_the_shipped_skeleton_renders(sections):
    paper = render_paper((), 0, sections)
    assert "chronicle:" not in paper


def test_a_pipe_prefixed_table_row_in_a_results_section_fails_the_build(sections):
    hand_written = f"\n\n| metric | value |\n|---|---|\n| Sharpe | {FAKE_SHARPE} |\n"
    for name in GENERATED_SECTIONS:
        with pytest.raises(BuildError, match="hand-written table row"):
            render_paper((), 0, _with_appendix(sections, name, hand_written))


def test_an_indented_pipe_row_is_also_caught(sections):
    with pytest.raises(BuildError, match="hand-written table row"):
        render_paper(
            (), 0,
            _with_appendix(sections, "07_results.md",
                           f"\n\n   | metric | value |\n   |---|---|\n   | Sharpe | {FAKE_SHARPE} |\n"),
        )


def test_deleting_a_required_marker_fails_the_build(sections):
    for marker in REQUIRED_MARKERS:
        mutated = [(n, t.replace(f"<!-- chronicle:{marker} -->", "")) for n, t in sections]
        with pytest.raises(BuildError, match=f"'{marker}' used 0 times"):
            render_paper((), 0, mutated)


def test_duplicating_a_required_marker_fails_the_build(sections):
    mutated = [
        (n, t.replace("<!-- chronicle:kill_list -->",
                      "<!-- chronicle:kill_list -->\n<!-- chronicle:kill_list -->"))
        for n, t in sections
    ]
    with pytest.raises(BuildError, match="used 2 times"):
        render_paper((), 0, mutated)


def test_an_unknown_marker_fails_the_build(sections):
    with pytest.raises(BuildError, match="unknown Chronicle marker"):
        render_paper((), 0, _with_appendix(sections, "08_limitations.md",
                                           "\n<!-- chronicle:victors_only -->\n"))


def test_a_death_reaches_the_paper_through_the_generated_route(sections):
    paper = render_paper(build_entries(TRIBUTE_ROWS, VERDICT_ROWS), 40, sections)
    assert "T-0003" in paper and "pbo" in paper.lower()


# ------------------------------------------------------------------ the hole


@pytest.mark.parametrize(
    "label, smuggled",
    [
        pytest.param(
            "gfm-table-without-leading-pipes",
            f"\n\nmetric | value\n--- | ---\nSharpe (victor) | {FAKE_SHARPE}\nDSR | 0.94\n",
            id="markdown-table-no-leading-pipe",
        ),
        pytest.param(
            "html-table",
            f"\n\n<table><tr><th>metric</th><th>value</th></tr>"
            f"<tr><td>Sharpe (victor)</td><td>{FAKE_SHARPE}</td></tr></table>\n",
            id="html-table",
        ),
        pytest.param(
            "prose",
            f"\n\nOur surviving tribute realized a deflated Sharpe of {FAKE_SHARPE} "
            "out of sample.\n",
            id="a-number-in-prose",
        ),
        pytest.param(
            "image-caption",
            f"\n\n![equity curve: deflated Sharpe {FAKE_SHARPE} since inception]"
            "(figures/equity.png)\n",
            id="a-number-in-an-image-caption",
        ),
    ],
)
def test_a_number_smuggled_into_a_results_section_reaches_the_paper(sections, label, smuggled):
    """Documents reality (passing): four routes the pipe check does not cover."""
    paper = render_paper((), 0, _with_appendix(sections, "07_results.md", smuggled))
    assert FAKE_SHARPE in paper


@pytest.mark.xfail(
    strict=True,
    reason="P1: the results check tests for a leading '|', not for a table or a number. A GFM "
    "table without leading pipes, an HTML table, a sentence and an image caption all carry a "
    "hand-written Sharpe into the rendered paper. Fix: check for any digit-bearing line that "
    "is not inside a spliced Chronicle block, or require results sections to be prose-free "
    "shells around markers.",
)
def test_a_results_section_should_not_be_able_to_carry_a_hand_written_number(sections):
    routes = {
        "gfm table without leading pipes":
            f"\n\nmetric | value\n--- | ---\nSharpe | {FAKE_SHARPE}\n",
        "html table":
            f"\n\n<table><tr><td>Sharpe</td><td>{FAKE_SHARPE}</td></tr></table>\n",
        "prose": f"\n\nThe victor's deflated Sharpe was {FAKE_SHARPE}.\n",
        "image caption": f"\n\n![Sharpe {FAKE_SHARPE}](f.png)\n",
    }
    survived = []
    for label, text in routes.items():
        try:
            paper = render_paper((), 0, _with_appendix(sections, "07_results.md", text))
        except BuildError:
            continue
        if FAKE_SHARPE in paper:
            survived.append(label)
    assert not survived, f"hand-written numbers reached the paper via: {survived}"


@pytest.mark.xfail(
    strict=True,
    reason="P2: GENERATED_SECTIONS is a hardcoded list of three filenames, and load_sections "
    "globs *.md — so a new results section (or a renamed one) is not results-designated and "
    "may carry hand-written tables. Fix: designate by frontmatter (the sections already carry "
    "`status: generated`), not by filename.",
)
def test_a_new_results_section_should_inherit_the_no_hand_written_table_rule(sections):
    extra = list(sections) + [
        ("11_more_results.md",
         f"---\npaper_section: 11\nstatus: generated\n---\n\n# 11 · More results\n\n"
         f"| metric | value |\n|---|---|\n| Sharpe | {FAKE_SHARPE} |\n")
    ]
    with pytest.raises(BuildError):
        render_paper((), 0, extra)


@pytest.mark.xfail(
    strict=True,
    reason="P3: the marker counter counts uses, not visibility. Wrapping a required marker in "
    "an outer HTML comment splices the page INSIDE a comment — the kill list is in the file "
    "and invisible to every reader, and the build reports it used exactly once. Fix: reject a "
    "marker whose line sits inside an unclosed HTML comment, or assert the spliced heading "
    "survives into the output.",
)
def test_a_required_page_cannot_be_commented_out_of_the_rendered_paper(sections):
    kill_section = next(t for n, t in sections if n == "06_kill_list.md")
    wrapped = kill_section.replace(
        "<!-- chronicle:kill_list -->",
        "<!-- editor's note: pending review\n<!-- chronicle:kill_list -->\n-->",
    )
    paper = render_paper(
        build_entries(TRIBUTE_ROWS, VERDICT_ROWS), 40,
        _replacing(sections, "06_kill_list.md", wrapped),
    )
    start = paper.find("<!-- editor's note")
    hidden = paper[start:paper.find("-->", start)]
    assert "T-0003" not in hidden, (
        "the kill list was spliced inside an HTML comment and the build passed"
    )


def test_the_trial_counter_in_the_paper_is_whatever_the_caller_typed(sections):
    """Documents reality (passing): N is a CLI argument, never verified.

    ``--n-trials`` is required with ``--from-supabase`` precisely so nobody
    guesses — but nothing checks it against MLflow, and it is the denominator
    the paper's deflation story rests on. This is the same class of limit as
    the allocator's reconciliation stamp: a hand-typed number that raises the
    cost of a wrong call without making it impossible.
    """
    assert "n_trials_global: 1" in render_paper((), 1, sections)
    assert "n_trials_global: 9999" in render_paper((), 9999, sections)
