"""The memo: the numbers are the objects', and the caveats come first.

An exit is a human decision, so the memo is part of the machinery. These tests
pin the two ways a memo silently misleads: a figure that is not the one on the
object, and a disqualifier printed after the reader has already believed the
P&L.
"""
from __future__ import annotations

import pytest

from bench.exit import RECOMMEND_EXIT, ConditionalExplanation, review_bench
from bench.performance import shadow_performance
from bench.report import render_performance, render_proposal, render_review
from lifecycle.predicates import RevivalPredicate

from tests.bench.conftest import INSTRUMENT, TRIBUTE, a_policy, losing_days, make_day


@pytest.fixture
def bleeding_days():
    return losing_days(8, per_day=-200.0)


@pytest.fixture
def review(bleeding_days):
    return review_bench(
        shadow_performance(bleeding_days), a_policy(), reviewed_on="2026-08-09"
    )


def test_the_memo_prints_the_figures_that_are_on_the_object(bleeding_days):
    performance = shadow_performance(bleeding_days)

    memo = render_performance(performance, bleeding_days)

    assert f"{performance.cumulative_net_pnl:+,.2f}" in memo
    assert f"{performance.max_drawdown:,.2f}" in memo
    assert str(performance.days) in memo


def test_the_sharpe_never_appears_without_its_denominator(bleeding_days):
    memo = render_performance(shadow_performance(bleeding_days))

    assert "UNANNUALISED, n=8" in memo


def test_an_incomplete_record_says_so_before_it_says_anything_else():
    days = [
        make_day("2026-08-03", realized_pnl=-100.0),
        make_day(
            "2026-08-04",
            realized_pnl=-100.0,
            positions=((INSTRUMENT, 1.0),),
            marks=(),
            unmarked_instruments=(INSTRUMENT,),
        ),
    ]

    memo = render_performance(shadow_performance(days), days)

    caveat = memo.index("day(s) are unmarked")
    numbers = memo.index("Cumulative net P&L")
    assert caveat < numbers, "the disqualifier must precede the number it disqualifies"


def test_unmodelled_fees_are_flagged_because_a_zero_fee_fill_is_a_flattering_fill():
    days = [make_day(f"2026-08-{3 + i:02d}", fees_modelled=False) for i in range(3)]

    memo = render_performance(shadow_performance(days))

    assert "no modelled fee" in memo
    assert "flattering by an unmeasured amount" in memo


def test_the_daily_table_shows_which_days_did_the_damage(bleeding_days):
    memo = render_performance(shadow_performance(bleeding_days), bleeding_days)

    for day in bleeding_days:
        assert day.date in memo
    assert "| Date | Net P&L |" in memo


def test_the_proposal_memo_ends_with_what_has_not_happened(review):
    memo = render_proposal(review.proposal)

    assert "## What has NOT happened" in memo
    assert "still benched" in memo
    assert "No status changed" in memo
    assert memo.index("What has NOT happened") < memo.index("To act on this")


def test_the_proposal_memo_names_the_policy_and_its_author(review):
    memo = render_proposal(review.proposal)

    assert "operator (test fixture)" in memo
    assert "2026-08-09" in memo
    assert "exit ceiling / re-promotion floor" in memo


def test_a_graveyard_memo_tells_the_reader_how_to_make_it_a_cryo_memo(review):
    """The Graveyard is the default only because nobody argued otherwise. The
    memo has to say that, or the default reads as a finding."""
    memo = render_proposal(review.proposal)

    assert "ConditionalExplanation" in memo
    assert "Silence is what makes it the Graveyard" in memo


def test_a_cryo_memo_prints_the_predicates_the_warden_will_evaluate(bleeding_days):
    explanation = ConditionalExplanation(
        reason="wrong_regime",
        predicates=(
            RevivalPredicate(metric="regime_label", op="==", value=1.0),
            RevivalPredicate(metric="funding_8h", op=">", value=0.0),
        ),
        stated_by="operator",
    )
    review = review_bench(
        shadow_performance(bleeding_days),
        a_policy(),
        reviewed_on="2026-08-09",
        explanation=explanation,
    )

    memo = render_proposal(review.proposal)

    assert "`regime_label == 1.0`" in memo
    assert "`funding_8h > 0.0`" in memo
    assert "all of which must hold together" in memo


def test_the_full_review_memo_carries_verdict_evidence_and_proposal(review, bleeding_days):
    memo = render_review(review, bleeding_days)

    assert review.recommendation == RECOMMEND_EXIT
    assert "EXIT PROPOSED" in memo
    assert "# Shadow record" in memo
    assert "PROPOSED (not applied)" in memo
    assert TRIBUTE in memo


def test_a_review_with_no_proposal_renders_without_one():
    performance = shadow_performance(losing_days(3, per_day=-10.0))
    review = review_bench(performance, a_policy(), reviewed_on="2026-08-09")

    memo = render_review(review)

    assert "INSUFFICIENT EVIDENCE" in memo
    assert "PROPOSED (not applied)" not in memo
