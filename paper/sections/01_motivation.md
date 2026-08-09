---
paper_section: 1
title: Motivation
status: written-now
---

# 1 · Motivation

## The problem is not finding strategies

Strategies are cheap and almost always fake; the scarce skill is a process that reliably
detects fake ones (D-001). A naive strategy tournament is a selection-bias engine: run
enough entrants and the "winner" is the luckiest overfit, and its backtest is the least
trustworthy number in the room — the winner's curse, industrialized (D-003). A survey of
the open-source systematic-trading ecosystem (~120 libraries) found a hundred backtesting
frameworks and **not one implementation of the Deflated Sharpe Ratio, PBO via CSCV, purged
K-fold CV with embargo, or a trial counter** — the ecosystem is built to *find* strategies,
almost none of it to *disbelieve* them (D-095). That absence is the gap this project fills.

So the tournament here is adversarial toward its own entrants. Every strategy ("tribute")
is a logged trial; the bar for victory — the Deflated Sharpe Ratio — rises with the number
of competitors, and the count is read live from MLflow rather than self-reported (SPEC §1,
§3 hard rule 2). The validation layer, not any strategy, is the star of the project.

## The identity being optimized

IR ≈ IC × √Breadth × TC (SPEC §1). This project deliberately does not chase raw IC. It
optimizes **Breadth** — three districts, many small bets, one pipeline proven three times
over (D-002) — and **Transfer Coefficient** — cost models simulated from recorded L2 order
books, a queue-position fill model, and an execution path shared between backtest and live
so there is exactly one implementation to be wrong about (SPEC §6, §12; D-005).

## Why publish the failures

Because a kill list is the only artifact that cannot be produced by luck. A live track
record can be survivorship; a single good backtest can be selection; but "N hypotheses
entered, most dead, each with a documented cause of death and its trial count" is evidence
about the *process* (D-001). RULES §7 makes this binding: every judged tribute is reported
— alive, cryo, or dead — failed holdouts are published, and no result is deleted, re-run
to a better seed, or quietly re-parameterized. Several pre-registered hypotheses carry an
**expected null** on the record (H4, H9, H10 in RULES §4 / Amendment 1): publishing those
nulls is a designed outcome, not a consolation.

## What the money is for

Capital rules are pre-registered and small by design: $0 at risk until the validation
layer itself passed acceptance (Phase 4), roughly $1,500 + $500 of graduation capital
after, ≥50% always in reserve, scaling on live performance only (RULES §6; SPEC §19).
The stated realistic outcome is a small monetary loss and a large data gain: **the P&L is
measurement, not income** (SPEC §19). Live fills exist to close the loop — recalibrating
the impact model and reconciling predicted against realized costs per fill (SPEC §12) —
not to fund anything.

## Who this is written for

A reader deciding whether the author can be trusted with research (D-013): the claim this
paper defends is not "we found alpha" but "when this platform says a strategy is real or
fake, the verdict is reproducible, trial-counted, and was reached under rules written down
before the data was looked at." Every claim in the methodology sections cites a binding
document (RULES, SPEC), a dated decision record (DECISIONS.md, append-only), or a test in
this repository.
