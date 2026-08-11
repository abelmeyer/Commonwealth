---
paper_section: 0
title: "The Trading Games — front matter"
status: written-now
---

# The Trading Games: a statistically honest strategy tournament

**A research log with a kill list.** Three asset classes — crypto spot/perps (D1), US
equities (D2, paper), Kalshi event markets (D3) — through one pipeline, every strategy a
pre-registered, trial-counted entrant in a validation gauntlet whose bar rises with the
number of competitors (SPEC §1; DECISIONS D-003).

## Abstract

We built a cross-sectional systematic research platform whose product is the platform
itself, not the alpha (D-001). Every hypothesis was pre-registered with a mechanism, a
predicted sign, and kill criteria before any related data analysis began (RULES §4);
the final holdout was locked before the first tribute existed and is never read before
a single, final judgment run (RULES §1, D-027). Every backtest, sweep cell, and revival
increments a trial counter that the validation layer reads as infrastructure, not honor
system (SPEC §3; D-039, D-085), and the Deflated Sharpe Ratio bar rises with it. This
paper reports **every judged strategy — alive, frozen, or dead — with its trial count
and cause of death** (RULES §7). Nothing here is deleted, re-run to a better seed, or
quietly re-parameterized.

No performance number in this document is hand-written. Every result table is generated
at build time from the system of record by the Chronicle (`chronicle/`, RULES §7 as
code), whose renderers structurally cannot drop a dead tribute
(`tests/chronicle/test_honesty.py`), and the paper's assembler fails closed if a results
section carries a hand-written table or omits a generated page (`paper/build.py`,
`tests/paper/test_build.py`).

## How to read this paper in ten minutes

1. **The kill list** (§6) — the centerpiece. What died, of what, at what trial count.
2. **Pre-registration** (§2) — what was locked before any analysis, and the amendment
   record showing every change to the rules was dated, directional, and justified,
   including the one amendment that had to be partly rescinded when the measurement
   behind it was proven broken (§2.4).
3. **The gauntlet** (§4) — the eight gates and their actual thresholds, including one
   worked example (D-092) of how a threshold change was itself evidence-gated.
4. **Limitations** (§8) — what this platform measured about its own blind spots.

Everything else is depth for the reader who wants it.

## A note on the edition you are reading

This skeleton was written and committed **before any tribute was registered or judged**
(D-096 records that no tribute existed at the first real-data export; the git history of
this file is the proof, per RULES.md's own pre-registration mechanism). The methodology
sections (§1–§5, §8–§9) are written and dated before any result exists. They are revised
only when the platform measures something new **about itself** — as §2, §3, §5 and §8
were on 2026-08-09, when a fill-simulation validation overturned part of the cost
calibration and RULES gained a fifth amendment rescinding it (§2.4, §5.5) — and never in
response to a result, which is a distinction the git history makes checkable rather than
merely asserted. The results sections (§6, §7, appendix) are generated and fill as
tributes are judged. If every hypothesis dies, the generated
sections will say exactly that — **the "everything died" edition is a legitimate final
paper** (RULES §7: failed holdouts are published; the Graveyard is a public page).
