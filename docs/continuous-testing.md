---
title: "How the Commonwealth tests strategies continuously — and stays honest doing it"
date: 2026-09-07
type: explainer
status: living
related: [SPEC §3, SPEC §8, SPEC §9, SPEC §10, RULES §2, RULES §4, D-011, D-085, D-089, D-095, D-121, D-130, docs/turning-point.md]
---

# How the Commonwealth tests strategies continuously

*The operator's ask (2026-09-07): "I want the system to be constantly testing new and revived
strategies to give us the best edge. Two ideas: I periodically give the system a list of strategies
to test; or an agent constantly searches and produces strategies to test. I'd prefer automated but
high-quality."*

## The trap, first

A system that "constantly tests tons of strategies" is, by default, a machine for fooling
yourself: test enough random ideas and one will look brilliant by luck. That is not a risk to
manage later; it is the reason this project exists. The Commonwealth's answer is not to test less
but to **count every test** — the trial counter (Sacred N) rises with every backtest, sweep cell and
revival, and the bar a strategy must clear (the Deflated Sharpe Ratio) rises with N. So both of the
operator's ideas are welcome, and both are priced: every idea you hand the system makes the bar
higher for every other idea. Quality therefore beats quantity by construction, and the automation
is designed to produce *few, well-argued* candidates rather than many.

## The loop, in plain steps (what exists today is marked ✔)

1. **Propose.** A candidate arrives as a *tribute manifest*: a mechanism paragraph ("who pays us and
   why they keep paying"), predicted sign, entry/exit rules, sizing, and **kill criteria written
   before any test**. No mechanism, no entry — the linter refuses it ✔ (`tools/lint_manifests.py`).
   Sources of candidates:
   - **You** (idea one): a list of strategies → each becomes a manifest via `python -m intake.register`
     ✔. Registration snapshots the holdout dates and the current N (D-120/D-121) ✔.
   - **The Mentors** (idea two, the agent): a *hypothesis grammar* — signal family × universe ×
     horizon × conditioning variable × sizing scheme — draws structured candidates mechanically, and
     a cheap-tier LLM drafts the mechanism paragraph ✔ (`mentors/`, drafts only, zero data access at
     runtime). **Rate-limited to K submissions per week** so the grammar cannot be mined; every
     submission is auto-registered as a trial. The live LLM client seam is the one missing piece
     (turning-point C19, LiteLLM). From Phase 6 the Steward (Hermes) hosts this loop
     (`docs/steward-mandate.md`).
   - **Literature seeds**: the multiple-testing and market-impact packs and the pre-registered slate
     (RULES §4, twelve hypotheses) are the Mentors' reading list — not free-form web browsing.
2. **Test.** The Arena backtests over our own recorded, point-in-time data with the real cost stack ✔;
   parameter sweeps run through the harness that registers every cell *before* execution ✔ (D-085),
   so a crash cannot hide trials. Adaptive search (Optuna-style) is banned: it breaks the count
   (D-095).
3. **Judge.** The eight-gate gauntlet ✔: LLM audit, purged cross-validation, DSR with N read from
   MLflow, PBO, regime splits, parameter plateau, the Prosecutor's written attack and the author's
   written defence, and the single holdout run at graduation.
4. **Kill or freeze.** Structural failures go to the **Graveyard** for good ✔. Conditional failures
   ("costs exceed edge at today's fee tier", "wrong regime") go to the **Cryochamber** with
   *machine-checkable revival predicates* ✔ (`lifecycle/`).
5. **Revive automatically.** The **Warden** evaluates every frozen tribute's predicates nightly ✔
   (`flows/warden`); a trip re-enters the tribute into the Arena as a *new trial* (N rises), with the
   full gauntlet on data that includes its death period. This is the "revived strategies" part of the
   operator's ask, and it is already built and tested (D-089: backdated predicate trip → automatic
   re-entry).
6. **Promote, demote, shadow.** Survivors go live at minimum capital; victors that breach the
   drawdown ladder go to the **Bench** and shadow-trade on paper against live data (pending, Phase 6);
   re-promotion needs a shadow record, never a backtest.

## What "automated but high-quality" means concretely

- **Cadence** (operator, 2026-09-07: no weekly limit): the Mentors draft **continuously and without
  limit**; drafts wait, ranked, in the Research page's waiting room at zero trial cost. **Promotion** into
  the Arena is what is bounded — a pre-registered rubric auto-promotes a default of five per week (a
  knob the operator can raise, with the resulting bar shown on the Testing page), and the operator can
  promote any draft manually at any time. The Warden runs nightly. Everything promoted lands in the
  same intake and the same counter (SPEC §10 v1.6, D-135).
- **Quality gates before a test is even run**: a mechanism paragraph of at least 200 characters that
  names the counterparty; a predicted sign; kill criteria; a declared universe and horizon; a
  district whose data we actually have. A grammar draw that cannot produce these is discarded
  without spending a trial.
- **Diversity over volume**: the grammar is sampled to cover families (carry, momentum, reversal,
  microstructure, event, vol, calibration), not to hill-climb the last week's winner.
- **Every verdict is public**: alive, frozen or dead, with its N (RULES §7). The Graveyard is the
  product.

## What the operator's two ideas turn into

| Idea | Becomes | What to expect |
|---|---|---|
| "I give the system a list of strategies to test" | Manifests through intake, batched; the Research page shows the roster and each one's state | Each one raises N; the Prosecutor will ask you for the mechanism, in writing |
| "An agent constantly searches and produces strategies" | The Mentors (built) hosted by the Steward (Phase 6), drafting continuously, grammar-constrained, mechanism-required; promotion budget default 5/week auto + unlimited manual | Most drafts die; a few freeze with predicates; the Warden revives them when the world changes |

## Where this shows up on the platform

Testing: the gauntlet queue, gates per tribute, N. Research: the roster with sources (you / mentor /
revived) and each draft's mechanism. Graveyard and Cryochamber: the dead and the frozen with their
predicates and revival gauges. The dial and scoreboard never show a backtest number.
