---
title: "How a strategy is tested here — the whole pipeline, in plain language"
date: 2026-09-14
type: explainer
status: living
related: [SPEC §7, SPEC §8, SPEC §9, RULES §1, RULES §2, RULES §7, D-120, D-135, D-137, D-156, docs/continuous-testing.md, docs/first-trial-runbook.md, funnel/README.md]
---

# How a strategy is tested here

*Owed since the 2026-08-12 handoff (operator answer #4: "outline the full testing
methodology so the LLM audit fits a complete system"). This is the map of the
whole road, hypothesis to live capital, written so that someone with no trading
or statistics background can follow which gate does what, what each one costs,
and which parts exist today. `docs/continuous-testing.md` explains why the
system keeps testing forever without cheating; this document explains what one
test is. `docs/first-trial-runbook.md` is the button-by-button version for
running one.*

## The idea in one paragraph

Try enough strategy variants and one will look brilliant by luck. Every gate
below exists to make luck expensive and honesty cheap. The single most
important mechanism is the **trial counter**: every configuration that is ever
evaluated is counted, permanently, before it runs, and every result is judged
*after dividing by that count*. A strategy does not have to beat zero; it has to
beat the best result that pure luck would have produced given how many times we
looked. Everything else — the locked exam, the adversarial prosecutor, the
kill list that is published rather than deleted — is scaffolding around that one
number.

## The road, stage by stage

The funnel (`funnel/`) walks one strategy through eight stages in a fixed order.
Two of them can stop the run early; the rest run to completion even after a
failure, so a death is always recorded with its full evidence.

### 1. Hypothesis → manifest

A strategy enters as a **tribute**: a markdown file with a YAML header
(`tributes/<family>/T-NNNN-<name>.md`). Before any number exists it must state,
in prose, its **mechanism** — *who pays us and why they keep doing it* — at
least 200 characters of it, enforced both by the manifest linter and by the
database's own constraint. No mechanism, no entry. It must also pre-register
its predicted **sign** (does the edge go up or down) and its **kill criteria**
(what result it agrees in advance would count as death). Everything the
strategy will later be judged on is written down before the judging.

*Cost: nothing but thought. Drafting is unlimited and free (D-135) — only
registration, below, spends anything.*

### 2. Registration — the irreversible moment

`python -m intake.register <manifest>` is a ceremony, not a form. At the
instant it runs, two things happen that cannot be undone:

- **The holdout is crystallized.** Every observation recorded *after this
  timestamp* becomes this tribute's final exam, permanently (RULES §1, D-120).
  The code enforces it at the read: loaders refuse to hand holdout data to
  anything before final judgment. There is deliberately no flag to choose the
  timestamp — choosing your own exam date is the exact move the rule forbids.
- **The tribute becomes able to spend trials.** Its counter scope (family +
  district) is now the denominator it will be judged against.

*Cost: this is what makes trial #1 a moment. The counter only goes up.*

### 3. The data door (mechanical, can stop the run)

Before anyone's opinion is asked, the frames the strategy will trade on are
checked for the **two-timestamp rule**: every event carries `event_ts` (when it
happened) and `known_ts` (when we could have known), and a signal may only ever
read `known_ts`. A violation here is arithmetic, not judgment, so it halts the
run: a sweep over leaked data would produce numbers describing a bug.

*Cost: seconds, local.*

### 4. The LLM audit checklist — SPEC §8 step 1 (can stop the run)

A **cheap-tier model** reads the manifest and the setup against a fixed
checklist: lookahead, survivorship, leakage, cherry-picked dates, unrealistic
fills, missing fees, too few trades, parameter fragility, regime dependence,
benchmark comparison. It returns a structured PASS / FAIL / FIX per item, filed
on the record. A FAIL halts; a FIX blocks without killing (the author must
address it). This is the gate that needs an API key: the adapter refuses to make
a live call unless `ANTHROPIC_API_KEY` and `LLMCLIENTS_LIVE_ENABLED=true` are set,
and it refuses *loudly* rather than skipping its own first gate.

This model has **zero write access** to anything — it files an opinion. The
mechanical data door above is the floor under it; the model can only add
objections, never waive one.

*Cost: a few cents per audit, charged to `ledger/` automatically. The only cash
in the whole pipeline.*

### 5. The sweep — where trials are spent

The tribute declares a **parameter grid** (the pre-registered ±50% range on each
parameter, in enough steps to reach both endpoints). The harness registers
**every cell as an MLflow trial before the first cell runs** (`sweep/`). The
order is the whole point: a cell that crashes was already counted, an aborted
sweep leaves its remaining cells counted, a power cut leaves every planned cell
counted. If registration itself fails part-way, the sweep refuses to run at
all — a result without a counted trial cannot exist. N can only over-count,
never under-count.

Each cell then runs through the **Arena** (`arena/` + `costs/`): an
event-driven backtest over the recorded tape, with fills walked against the
recorded order book, maker queue position, square-root impact, real fee tiers,
and post-fill adverse-selection markouts. The output is one returns series per
cell.

*Cost: trials — the statistical currency. Compute is local and free. A grid of
k cells raises N by k for every future tribute in the same family and district.
The bar rises slowly: roughly 2.1× between 10 and 1,000 trials (D-137). A trial
is never a reason not to test; it is the price that makes the result mean
something.*

### 6. The gauntlet — SPEC §8 steps 2–6 (`gamemaker/`)

Five statistical gates, in order, each with its threshold quoted verbatim from
RULES §2 on the record:

| step | gate | the question in plain words | pass |
|---|---|---|---|
| 2 | **purged K-fold CV with embargo** | Does it still work on data the fitting never touched, with a gap around each test period so yesterday's information cannot leak into today's answer? | required input for 3–4 |
| 3 | **Deflated Sharpe Ratio** | After accounting for how many things we have tried in total (N from the counter), is this still better than luck? | ≥ 0.80 (≥ 0.95 strong) |
| 4 | **PBO** (probability of backtest overfitting) | If we had picked the best variant on one half of history, how often would it have been below-average on the other half? | < 0.20 |
| 5 | **regime splits** | Did it fail catastrophically in any single market regime? | no catastrophic loss |
| 6 | **sensitivity plateau** | Is the result a broad hill or a single lucky spike? Move each parameter ±50%: the best point must sit within 30% of its neighbours' median, and that median must be positive (Amendment 3). | plateau |

Two rules of the gauntlet matter more than any threshold. **A gate that cannot
run returns NOT_RUN, never a pass** — RULES §2 is a conjunction, so an untested
condition blocks exactly like a failed one while staying visibly distinct on
the record. And **the locked holdout is unreachable from here**: there is no
input for it, no code path to it, and every verdict this module emits says
`holdout: not run` — the verdict object rejects any other value.

*Cost: seconds to minutes, local. No trials — the trials were spent in the sweep.*

### 7. The Prosecutor — SPEC §8 step 7 (`prosecutor/`)

A frontier model writes the strongest case that the result is an artifact,
from three fixed personas: **the statistician** (overfitting, multiple testing,
leakage), **the microstructure trader** (fills, costs, adverse selection,
capacity), **the macro skeptic** (regime dependence, crowding, hidden beta).
The author answers in writing. Both memos are stored forever. Charges map to
outcomes through a closed table (`funnel/disposition.py`): machine-confirmed
evidence outranks argued evidence, and an *unanswered material objection blocks
graduation* — it does not kill on its own. Each mapping declares whether it was
pre-registered or chosen by the funnel, and the flag rides on the record.

*Cost: one frontier-model call per prosecution, to `ledger/`. Still cents to
low dollars.*

### 8. Verdict and lifecycle — RULES §2, SPEC §9

The verdict is decided once, from all the evidence together, and lands in the
system of record (`public.verdicts`, with every gate's result queryable). Then
one legal transition is applied (`lifecycle/states.py`):

```
draft → in_arena → judged → victor → bench → (victor | cryo | graveyard)
                     ↓                    ↑
                 cryo ⇄ in_arena          └── standing re-check (C22, pending)
                     ↓
                 graveyard  (terminal)
```

- **judged** — survived steps 1–7. This is the best outcome a run can produce,
  and it is *not* a graduation: the holdout is always on the blocker list.
- **cryo** (the Cryochamber) — a conditional failure: sound idea, wrong season.
  It carries machine-readable **revival predicates** (the world-state that would
  bring it back); the Warden evaluates them nightly (D-155) and a trip
  re-enters it — as a new trial.
- **graveyard** — a structural failure, with the pre-committed cause named on
  the plaque. Terminal. Published.
- **victor → bench** — a live strategy breaching its drawdown rules is
  benched to shadow-trade; re-promotion requires a benched shadow record.

*Cost: none. A death is a result — RULES §7 commits us to publishing the kill
list, and a tribute that dies at PBO with a documented cause is real,
publishable work.*

### 9. The final holdout — SPEC §8 step 8, run once

The one thing no run above can touch. At graduation only, the locked window
crystallized at registration is read **exactly once**. The result is reported
regardless of outcome; a failed holdout is a *published* failure, not a quiet
retry. Nothing is ever re-run to a better seed or re-parameterized after seeing
it.

### 10. Live — Victors' Village (`village/`, `execution/`)

A graduated strategy trades real capital only behind four safety primitives: a
signed mandate, a filesystem kill switch, a fail-closed pre-trade gate, and an
append-only audit ledger. Feed staleness flattens positions automatically.
Capital is allocated by live performance (RULES §6), never by backtest
enthusiasm. **Live capital is $0 until Phase 4 acceptance, by rule.**

## What it all costs, in one table

| stage | statistical cost | money | time |
|---|---|---|---|
| draft | none — unlimited | none | thought |
| register | makes trials spendable; crystallizes the exam | none | seconds |
| data door | none | none | seconds |
| LLM audit | none | **cents** (cheap tier) | seconds |
| sweep | **k trials**, one per cell, counted before running | none (local) | minutes |
| gauntlet | none | none | minutes |
| prosecutor | none | cents–dollars (frontier tier) | minutes |
| verdict / lifecycle | none | none | seconds |
| holdout | none | none | once, ever |

The asymmetry is deliberate: the expensive thing is *looking*, not computing,
and looking is priced in the one currency that cannot be refunded.

## Why the count is "dynamic" and why that is not a loophole

The operator's standing instruction is continuous testing — always searching.
The system already is dynamic in the only safe direction: every cell registers,
and DSR deflates by whatever N has become at judgment. Two tempting shortcuts
were considered and declined in writing: counting only the passes (D-137 —
the inflation comes from the number of *looks*, so a hidden ticket is exactly
the selection bias the rule prices), and freezing each tribute's bar at its
judgment-time N (it would make early lucky passers permanent). What *was*
adopted: unbounded drafting with bounded registration (D-135), and a standing
nightly re-check of every alive tribute against the current N (C22, pending) so
a survivor that no longer clears moves to the Cryochamber rather than
coasting. `docs/continuous-testing.md` carries the plain-language argument.

## What exists today, and what does not

| piece | state |
|---|---|
| Manifest schema, linter, mechanism floor (code + DB) | built |
| Registration with holdout crystallization | built, rehearsed (D-156) |
| Two-timestamp data door | built, in CI |
| LLM audit adapter, key connected | built; key present in `.env` |
| Sweep with pre-registered cells → MLflow | built |
| Arena + full cost stack | built; **cost parameters are documented guesses** until a trustworthy BTC/ETH book exists (RULES Amendment 5; `docs/recorder-data-usability.md`) |
| Gauntlet steps 2–6 | built, unit-tested against synthetic cases with known answers |
| Prosecutor / defense | built |
| Verdict → `public.verdicts` incl. `judged` | built (migration applied 2026-09-06) |
| Lifecycle transitions, Cryochamber registry, Warden evaluator | built (D-155) |
| Standing re-check against current N (C22) | **pending** |
| Bench shadow-trading | **Phase 6** |
| Final holdout read | **never run** — by design, until the first graduation |
| Live execution primitives | built; **$0 at risk** until Phase 4 acceptance |
| A real verdict on a real tribute | **not yet** — trial #1 is T-0002, rehearsed end to end, blocked only on a trustworthy book for its fills |

The gauntlet has walked all eight stages on real recorded data without
touching the holdout. What has never happened is the thing the whole road leads
to: one real tribute, one real verdict, published either way.
