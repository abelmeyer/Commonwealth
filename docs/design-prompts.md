---
title: "Claude Design prompts — copy, paste, refine"
date: 2026-09-07
type: how-to
status: living
related: [docs/capitol-pages.md, docs/visual-layer.md, D-136]
---

# Claude Design prompts — copy, paste, refine

*For the operator. Each block below is a complete prompt: paste one into Claude Design, get two
artboards (desktop + phone), click elements to adjust, then share the canvas link or export PNGs
here. One page per prompt. Start with the first two.*

## How to use Claude Design (five steps)

1. Open Claude Design and start a new canvas.
2. Paste **Prompt 0 (the rules)** first, then **one** page prompt in the same message.
3. Ask for exactly two artboards: desktop 1440×900 and phone 390×844, and for the **empty state**
   of every data element (the platform has little live data today, so the empty state is what you
   will actually see first).
4. Refine by clicking: move, resize, retype labels. Do not add data the platform does not have —
   every number must be able to name its source.
5. Share the canvas link (or export PNG/PDF) in this chat. I build it in the Capitol and you review
   it on your phone over Tailscale.

## Prompt 0 — the rules (paste before every page prompt)

```
You are designing pages for "The Commonwealth", a dark, serious research-and-trading platform
that runs in a browser on desktop and phone. Rules that must hold in every design:
- Dark-first palette: background #07090e, panels #0d111a, raised panels #121826, hairlines
  #1e2532, text #e9edf5 (dim #98a3b9, faint #616d85), gold #d9b46a for titles and chrome,
  green #57c98a = profitable/ok, red #e2635f = losing/bad, orange #e08a4c = accent/prototype.
- Type: serif small-caps with wide letter-spacing (Palatino/Iowan Old Style) for titles and
  labels; system sans for UI text; monospace for numbers and "source · as of" stamps.
- Every number shows a tiny stamp beneath or beside it: "source · as of <time>".
- Never show a backtest number next to a live number; paper (shadow) results are labelled
  "paper" and never summed with live money.
- Empty states are honest and specific: say what milestone fills them ("awaits trial #1"),
  never fake data.
- Read-only: no button changes anything in the system.
- A small chat pill "Quantbot" sits bottom-right on every page; it opens to a ~340×400 panel
  (a bottom sheet on phone).
- Phone-first: everything works at 390px wide.
Produce two artboards: desktop 1440×900 and phone 390×844. Show the empty state of every data
element, and one "populated" variant only where I explicitly ask for it.
```

## Prompt 1 — the Atlas (landing page)

```
Design the landing page, called the Atlas.
CENTRE: a circular dial with 72 tick marks; the words "COMMONWEALTH ATLAS" run together along
the top of the ring in gold serif caps. Inside the dial: a large number = "money in the system"
(total equity of the trading accounts), green if the system is up all-time, red if down, neutral
grey at $0.00; to its right, smaller, the all-time up/down (e.g. "+$0.00"). A red glowing needle
points from the dial's centre toward the mouse cursor. Clicking the number opens a small
breakdown panel beside the dial: Deposited · Trading P&L (live, after fees & slippage) · Running
costs (VPS, data, operations API) · All-time up/down. Today: $0.00 deposited, no trades, running
costs −$6.
AROUND THE DIAL: seven destinations on a ring, each a small gold medallion with a serif-caps label
and a one-line subtitle: TRADING (Village & Bench · positions, attribution), TESTING (Arena &
Gauntlet · eight gates, verdicts), RESEARCH (tributes, hypotheses, rules), GRAVEYARD (the kill
wall · causes of death), CRYOCHAMBER (frozen, with revival predicates), DATA (recorder, QC, costs
& calibration), LEDGER (spend & the hardware gate). Destinations with real content today
(Research, Data, Ledger) are filled discs; the rest are dashed hollow rings whose subtitle names
what lights them.
TOP-LEFT: a "Scoreboard" card: filter chips (All · Live · Paper · D1 · D3); rows with the strategy
name and a one-line description on the left and its PnL on the right, green if profitable, red if
losing; a row expands to show open positions and an "All transactions →" button. Today: five
draft strategies with "no record" on the right and a footer that says no strategy is trading or
shadow-trading yet.
BOTTOM-RIGHT: the Quantbot pill.
Phone: the scoreboard collapses to its header line; the ring fills the width.
```

## Prompt 2 — Trading

```
Design the Trading page (Victors' Village & the Bench).
Sections, top to bottom: (1) Positions per strategy — instrument, side, size, entry, mark,
unrealized, age — in TWO separate blocks, "Live" and "Paper", never one table. (2) Attribution
per fill: a table with rows Gross alpha, Fees, Slippage, Funding, Net and columns Predicted,
Realized, Gap, Explanation. (3) All-time transactions with filters: strategy, district, live/paper,
date range. (4) Risk: limits vs usage (gross, per-name, daily loss), staleness state, kill-switch
state, reconciliation status — displayed, not controllable. (5) Two equity curves, live and
paper, each on its own axis.
Empty state today for every block: "No pod is live. The first pod arms after Phase 4 acceptance
(human-approved)."
```

## Prompt 3 — Testing

```
Design the Testing page (the Arena & the Gauntlet). Show the global trial counter N prominently.
For each judged strategy: eight gates in order (LLM audit, purged CV, Deflated Sharpe, PBO, regime
splits, plateau, Prosecutor, holdout) as PASS/FAIL/COND chips; raw Sharpe NEXT TO deflated Sharpe
with N; the sweep-cell count; links to the Prosecutor and defence memos; holdout "not run" until
graduation. For every strategy that is alive, a small four-part line: N at judgment · bar then ·
bar today · still clears (yes/no) — the bar rises for everyone as N grows and an early pass is not
permanent. Empty state today: "Awaits trial #1 (T-0002)." Never show a synthetic run as a result.
```

## Prompt 4 — Research

```
Design the Research page. Three sections: (1) the slate of twelve pre-registered hypotheses with
district, predicted sign and status (registered · in arena · judged · cryo · graveyard);
(2) the tribute roster — id, name, family, district, status, and the mechanism paragraph shown
verbatim; (3) the rules record — the locked holdout summary and the list of dated amendments
(1–6). This page has real content today: twelve hypotheses, five draft tributes, six amendments.
```

## Prompt 5 — Graveyard and Cryochamber

```
Design the Graveyard (a wall of stones, one per dead strategy: name, date, cause of death from
{lookahead, no mechanism, failed holdout, PBO, leakage, shadow_refuted, other}, N at death, memo
link; filter by cause) and, as a second tab or page, the Cryochamber (frozen strategies with
their machine-checkable revival predicates and a gauge of distance to revival, e.g. "maker fee
25 bps vs 2 bps threshold"; the Warden's last check time). Empty states: "No deaths yet — the
first verdict lands with trial #1." and "Nothing frozen. H11 is pre-registered to arrive here."
```

## Prompt 6 — Data and Ledger

```
Design the Data page (recorder heartbeat and continuity clock; coverage per feed: rows,
first/last, gaps; QC verdict with an incident list where each incident expands to its fix; the
cost-calibration decision trail and fill-simulation validation scores) and the Ledger page (spend
by month and category: LLM-run, infra, data, fees; the standing subscriptions table; a gauge of
LLM spend against the $100/month × 3 hardware gate; the running-cost line that feeds the Atlas
dial). Both pages have real content today.
```
