"""The Bench memo: what the operator actually reads before deciding.

Every exit in this package is a human decision (D-098), which makes the memo
part of the machinery rather than a nicety — a proposal nobody can evaluate is
a proposal that gets rubber-stamped. So the rendering here follows three rules,
each of which exists because its opposite is the easy default:

1. **The verdict never appears without its denominator.** "Daily Sharpe 0.41"
   is meaningless without "over 9 days, unannualised"; the two are never
   printed apart.
2. **The disqualifiers come before the numbers.** An incomplete record, a high
   blocked-order rate, or unmodelled fees appear at the top, where a reader who
   stops after one screen still sees them — not in a footnote under a table of
   P&L they have already believed.
3. **The absence of an action is stated, not implied.** Every rendered
   proposal ends with what has *not* happened and what the operator has to do
   to make it happen.

Markdown, because the repo is an Obsidian vault (CLAUDE.md) and the memo should
be as readable in a terminal as in a note. Nothing here computes: it renders
:mod:`bench.performance` and :mod:`bench.exit` values and adds no number of its
own — ``tests/bench/test_report.py`` pins that the figures in the memo are the
ones on the objects.
"""
from __future__ import annotations

from typing import Optional, Sequence

from bench.exit import (
    RECOMMEND_CONTINUE,
    RECOMMEND_EXIT,
    RECOMMEND_INSUFFICIENT,
    RECOMMEND_REPROMOTION,
    BenchReview,
    ExitProposal,
)
from bench.performance import ShadowPerformance
from bench.records import ShadowDay

_HEADLINES = {
    RECOMMEND_INSUFFICIENT: "INSUFFICIENT EVIDENCE — the record cannot yet argue anything",
    RECOMMEND_CONTINUE: "CONTINUE SHADOW-TRADING — the record argues for neither exit nor return",
    RECOMMEND_REPROMOTION: "RE-PROMOTION SUPPORTED — evidence for bench -> victor, not the move itself",
    RECOMMEND_EXIT: "EXIT PROPOSED — for a human to accept or refuse",
}


def _money(value: float) -> str:
    return f"{value:+,.2f}"


def _optional(value: "Optional[float]", fmt: str = "{:.3f}") -> str:
    return "n/a" if value is None else fmt.format(value)


def render_performance(
    performance: ShadowPerformance, days: "Optional[Sequence[ShadowDay]]" = None
) -> str:
    """The shadow record itself: caveats first, then the numbers, then the days.

    ``days`` is optional; supplying the daily records adds the per-day table,
    which is the only part of the memo where a reader can see *which* days did
    the damage rather than the aggregate.
    """
    lines = [
        f"# Shadow record — {performance.tribute_id}",
        "",
        f"Pod `{performance.pod_id}` · {performance.days} recorded day(s) · "
        f"{performance.first_date} .. {performance.last_date}",
        "",
    ]

    caveats = _caveats(performance)
    if caveats:
        lines.append("## Read these first")
        lines.append("")
        lines.extend(f"- {caveat}" for caveat in caveats)
        lines.append("")

    lines.extend(
        [
            "## Shadow performance",
            "",
            "Paper fills through the Victors' Village pre-trade gate, marked from the "
            "event stream's own reference prices. No annualisation, no trial deflation, "
            "no assumed capital base — see `bench/performance.py` for why each is absent.",
            "",
            "| Measure | Value |",
            "|---|---|",
            f"| Cumulative net P&L | {_money(performance.cumulative_net_pnl)} |",
            f"| Realized (net of fees) | {_money(performance.cumulative_realized_pnl)} |",
            f"| Fees paid | {performance.cumulative_fees:,.2f} |",
            f"| Mean daily P&L | {_money(performance.mean_daily_pnl)} |",
            f"| Daily stdev | {_optional(performance.stdev_daily_pnl, '{:,.2f}')} |",
            f"| Daily Sharpe (UNANNUALISED, n={performance.days}) | "
            f"{_optional(performance.sharpe_daily)} |",
            f"| Max drawdown (currency) | {performance.max_drawdown:,.2f} |",
            f"| Best / worst day | {_money(performance.best_day)} / "
            f"{_money(performance.worst_day)} |",
            f"| Winning / losing / flat days | {performance.winning_days} / "
            f"{performance.losing_days} / {performance.flat_days} |",
            f"| Hit rate (non-flat days) | {_optional(performance.hit_rate, '{:.1%}')} |",
            "",
            "## Order flow",
            "",
            "| Measure | Value |",
            "|---|---|",
            f"| Orders offered by the strategy | {performance.orders_offered} |",
            f"| Reached the adapter | {performance.orders_submitted} |",
            f"| Filled (fully or partially) | {performance.orders_filled} |",
            f"| Unpriceable (no touch on the order's side) | "
            f"{performance.orders_unpriceable} |",
            f"| Gate denials | {performance.gate_denials} |",
            f"| Blocked rate | {_optional(performance.blocked_rate, '{:.1%}')} |",
            f"| Days the strategy offered nothing | {performance.silent_days} |",
            "",
        ]
    )

    if days:
        lines.extend(_day_table(days))
    return "\n".join(lines).rstrip() + "\n"


def _caveats(performance: ShadowPerformance) -> "list[str]":
    caveats = []
    if performance.unmarked_days:
        caveats.append(
            f"**{performance.unmarked_days} day(s) are unmarked** — a held instrument had no "
            "reference price, so that day's unrealized P&L is unknown, not zero. Every "
            "aggregate below has a hole in it."
        )
    if performance.missing_days:
        caveats.append(
            f"**{performance.missing_days} calendar day(s) inside the span have no record** — "
            "a gap, not a flat day. Shadow trading is meant to be continuous."
        )
    if performance.traded_days and performance.fee_modelled_traded_days < performance.traded_days:
        caveats.append(
            f"**{performance.traded_days - performance.fee_modelled_traded_days} of "
            f"{performance.traded_days} traded day(s) had fills with no modelled fee** — the "
            "record is flattering by an unmeasured amount."
        )
    blocked = performance.blocked_rate
    if blocked is not None and blocked > 0:
        caveats.append(
            f"{blocked:.1%} of offered orders never reached the market "
            f"({performance.orders_unpriceable} unpriceable, {performance.gate_denials} "
            "gate-denied). That is a fact about the shadow environment, not the edge."
        )
    if performance.days < 2:
        caveats.append(
            "A single day has no dispersion, so no Sharpe and no drawdown are meaningful."
        )
    return caveats


def _day_table(days: "Sequence[ShadowDay]") -> "list[str]":
    lines = [
        "## Daily record",
        "",
        "| Date | Net P&L | Realized | Fees | Offered | Filled | Denied | Marks |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for day in days:
        marks = "complete" if day.mark_complete else f"MISSING {','.join(day.unmarked_instruments)}"
        lines.append(
            f"| {day.date} | {_money(day.net_pnl)} | {_money(day.realized_pnl)} | "
            f"{day.fees:,.2f} | {day.orders_offered} | {day.orders_filled} | "
            f"{day.gate_denials} | {marks} |"
        )
    lines.append("")
    return lines


def render_proposal(proposal: ExitProposal) -> str:
    """The exit memo. Ends with what has not happened, and who must act."""
    lines = [
        f"# {proposal.headline}",
        "",
        f"Filed {proposal.proposed_on} · `bench` -> `{proposal.to_status}` · cause "
        f"`{proposal.cause}`",
        "",
        "## Findings",
        "",
    ]
    lines.extend(f"{index}. {finding}" for index, finding in enumerate(proposal.findings, start=1))
    lines.extend(
        [
            "",
            "## Policy this was read against",
            "",
            f"Set by **{proposal.policy.set_by}** on {proposal.policy.set_on}"
            + (f" — {proposal.policy.note}" if proposal.policy.note else ""),
            "",
            f"- minimum shadow days: {proposal.policy.min_shadow_days}",
            f"- exit ceiling / re-promotion floor: "
            f"{_money(proposal.policy.net_pnl_ceiling)} / "
            f"{_money(proposal.policy.repromotion_net_pnl_floor)}",
            f"- maximum blocked-order rate: {proposal.policy.max_blocked_rate:.1%}",
            f"- maximum missing days: {proposal.policy.max_missing_days}",
            f"- complete marks required: {proposal.policy.require_complete_marks}",
            "",
        ]
    )

    if proposal.explanation is not None:
        predicates = "\n".join(
            f"- `{p.metric} {p.op} {p.value}`" for p in proposal.explanation.predicates
        )
        lines.extend(
            [
                "## Conditional explanation (why cryo, not graveyard)",
                "",
                f"Stated by **{proposal.explanation.stated_by}**: "
                f"`{proposal.explanation.reason}`"
                + (f" — {proposal.explanation.note}" if proposal.explanation.note else ""),
                "",
                "Revival predicates, all of which must hold together before the Warden "
                "re-enters this tribute:",
                "",
                predicates,
                "",
            ]
        )

    lines.extend(
        [
            "## What has NOT happened",
            "",
            f"- `{proposal.tribute_id}` is **still benched**. No status changed.",
            "- Nothing was written to any manifest, and no capital moved.",
            "- This package cannot apply a Bench exit; it has no code that transitions a "
            "tribute (D-098: every Bench exit is a human decision until Phase 6 policy "
            "exists).",
            "",
            "## To act on this",
            "",
        ]
    )
    if proposal.to_status == "cryo":
        lines.append(
            "1. Refuse, or accept and build the record: "
            "`proposal.to_cryo_record(approved_by=..., frozen=...)`."
        )
    else:
        lines.append(
            "1. Refuse, or accept and build the record: "
            "`proposal.to_death_record(approved_by=..., date=...)`."
        )
    lines.extend(
        [
            "2. Apply the transition and record the approval in DECISIONS.md (dated, with "
            "the reasoning) — the transition itself lives outside `bench/`.",
            "3. If you disagree with the *cause* rather than the exit: supplying a "
            "`ConditionalExplanation` with revival predicates turns a `shadow_refuted` "
            "Graveyard proposal into a Cryochamber one. Silence is what makes it the "
            "Graveyard.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def render_review(review: BenchReview, days: "Optional[Sequence[ShadowDay]]" = None) -> str:
    """The whole memo: verdict, evidence, and the proposal when there is one."""
    lines = [
        f"# Bench review — {review.tribute_id}",
        "",
        f"Reviewed {review.reviewed_on} · **{_HEADLINES[review.recommendation]}**",
        "",
        f"Action taken by this package: {review.action_taken}.",
        "",
        "## Findings",
        "",
    ]
    lines.extend(f"{index}. {finding}" for index, finding in enumerate(review.findings, start=1))
    lines.extend(["", render_performance(review.performance, days)])
    if review.proposal is not None:
        lines.extend(["", render_proposal(review.proposal)])
    return "\n".join(lines).rstrip() + "\n"
