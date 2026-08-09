---
title: The Bench — shadow-trading, daily P&L, and the D-098 exit hooks
date: 2026-08-09
status: build-only
related: [SPEC-9, SPEC-12, SPEC-18, D-098, D-089, D-030, D-005]
---

# `bench/` — demoted victors, trading paper against live data (SPEC §9)

A **victor** is a strategy running with real capital. When it breaches the
drawdown ladder or is demoted by a regime tilt, it does not stop existing — it
goes to the **Bench**, where it keeps making the same decisions it would have
made with money, and those decisions are executed on paper.

That is worth doing for one reason: it is free out-of-sample evidence. A
backtest can be re-run, re-tuned, and quietly improved. A shadow record cannot:
it accumulates one day at a time against data nobody had seen when the strategy
was written. SPEC §9 is explicit that this, and not a backtest, is what a
re-promotion rests on.

SPEC §9 v1.4 (D-098) adds the other half: a benched tribute that shadow-trades
badly forever must have somewhere to go, or the Bench becomes a retirement home
full of immortal zombies. Two exits — Cryochamber if the failure is
*conditional*, Graveyard with cause `shadow_refuted` if the shadow record
refutes the edge. **Every one of them is a human decision.** This package files
the argument; it does not act on it.

| Module | Job |
|---|---|
| `bench/shadow.py` | `ShadowRunner` — drives the shared strategy through the gate and the paper adapter |
| `bench/records.py` | `ShadowDay` — one benched tribute, one UTC day, one record |
| `bench/journal.py` | `ShadowJournal` — append-only, hash-chained, one day written once |
| `bench/performance.py` | `ShadowPerformance` — the evidence, computed from shadow days and nothing else |
| `bench/exit.py` | `ExitPolicy`, `ExitProposal`, `review_bench` — the D-098 hooks |
| `bench/report.py` | The memo an operator reads before deciding |
| `bench/clock.py` | `EventClock` — one clock the gate, the adapter and the runner agree on |

## In plain English

**Shadow trading** means the strategy runs for real, and the orders are
pretend. Every order still goes through the same pre-trade gate a live order
would — the mandate, the risk limits, the kill switch — and is then filled
against the order book as it actually was at the moment of the decision. If the
gate would have refused a live order, it refuses this one, and the record says
so.

**The daily record** is the unit of evidence: one row per tribute per UTC day,
carrying not just the P&L but *how many orders the strategy offered and what
happened to each*. That matters more than it sounds. A day with zero P&L has at
least four different causes — the strategy had no view, no price could be
quoted, the gate denied everything, or the market had nothing at the price —
and only the first says anything about the strategy. Collapse them and twenty
days of "nothing happened" reads like twenty days of flat performance.

**A proposal is a memo, not a button.** When the shadow record is bad enough
under thresholds an operator has written down, this package produces a document:
what the record showed, which exit it argues for, and what has *not* happened.
Applying it is somebody else's code and a human's decision — exactly like the
allocator, which computes portfolio weights and never places an order.

## Which exit, and why it turns on a claim rather than a number

A P&L series cannot tell you whether a strategy failed *conditionally*. "Fees
ate the edge at this tier" and "there was never an edge" produce identical
losing days. What separates them is whether anyone can state a condition whose
change would make the strategy worth running again — and state it in the
machine-checkable form the Warden already needs (`lifecycle.cryo` refuses a
freeze with no thaw predicate).

So an exit is proposed as **cryo** only when a reviewer supplies a
`ConditionalExplanation`: a Cryochamber cause plus at least one
`RevivalPredicate`. With none, the proposal is **graveyard / `shadow_refuted`**,
which is SPEC §9's own wording read literally — *sustained shadow losses that
the mechanism cannot explain away* means nobody could write down what would
explain them away.

That makes the harsher exit the default, which is deliberate. Cryo is the
*softer* outcome: it queues the tribute for revival. Claiming it should take
positive work, not silence. And the harsh default costs nothing in safety,
because neither exit happens without a human — the worst case is an operator
reading a Graveyard memo and filing a Cryochamber record instead, which is the
decision they were going to make anyway.

## No default thresholds, on purpose

D-098: *"Encoding a threshold today would be inventing a number with zero
shadow-trading data to calibrate it, exactly the kind of silent methodology
invention this project exists to prevent."*

`ExitPolicy` therefore has **no default on any field**, and there is no default
policy instance anywhere in the module. Constructing one requires an operator to
have written down every number, plus their name and the date — which then travel
into every memo the policy frames. `tests/bench/test_exit.py` asserts the
absence against the live module, so a convenience default fails a test rather
than passing review.

## What this package will not do

* **Reimplement a strategy.** It drives the same `arena.engine.Strategy`
  callable the Arena scored, over the same `MarketEvent` stream, into the same
  `arena.portfolio.Portfolio` (CLAUDE.md: one shared package, no
  reimplementation).
* **Trade anywhere but on paper.** `ShadowRunner` requires
  `execution.paper.PaperExecutionAdapter` by *type*. A structural-protocol check
  would let a live adapter in by changing one argument at one call site.
* **Read a backtest.** `bench/performance.py` and `bench/exit.py` import no
  Arena module, no sweep, no Gamemaker statistic, no MLflow — there is no path
  along which a backtested number could reach a re-promotion or an exit
  argument. `tests/bench/test_evidence_is_shadow_only.py`.
* **Transition anything.** `lifecycle.states.is_legal_transition` is used to
  *check* a proposal is sayable; `transition`, which applies one, is never
  imported. `tests/bench/test_no_capital_access.py`.
* **Annualise a Sharpe ratio.** √252 on a twelve-day record turns −0.82 into
  −13, which reads like a year of evidence. The daily ratio and the day count
  are printed together, always.
* **Schedule itself.** No loop, no Prefect flow, no cron — the same shape as
  `lifecycle.warden`, which is the pure function at the centre of a nightly job
  and not the job.

## Three honest limits

1. **A market order has to be given a price**, because the gate values an
   order's notional at its limit price. `MarketablePricing` derives one from the
   touch on the order's own side plus an operator-stated cap. No touch, no
   order — there is no fallback to the mid or the last trade, and the order is
   counted as `orders_unpriceable` so the day reads as *no evidence* rather than
   *no performance*.
2. **IOC only.** The paper adapter rests nothing, so a limit order that would
   have sat in a live book expires here. For a passive strategy the shadow
   record is therefore not the experiment `arena.fills.QueueFillModel` ran — but
   the difference is conservative, and it never invents a queue position.
3. **No latency.** Orders are judged and worked at the event's `known_ts`. A
   real venue sees them later, and later is worse; these fills are optimistic by
   one round trip, the same admission `execution/paper.py` makes.

## Wiring

```python
clock   = EventClock(start=first_event.known_ts)
gate    = PreTradeGate(mandate, risk, kill_switch, ledger, positions, clock=clock)
adapter = PaperExecutionAdapter(gate, book, positions, ledger, fee_model=..., clock=clock)
runner  = ShadowRunner(
    tribute_id="T-0002-...",
    strategy=MomentumStrategy("BTC-USD-PERP", window=10),   # the shared one
    adapter=adapter,
    position_book=positions,
    journal=ShadowJournal(ledger),
    pricing=MarketablePricing(slippage_cap_bps=25.0),
    clock=clock,
)

runner.run(events)      # writes each day whose boundary it observed
runner.finalize()       # the caller asserting the last day is over

record = shadow_performance(journal.days("T-0002-..."))
review = review_bench(record, policy, reviewed_on="2026-08-16")
print(render_review(review, journal.days("T-0002-...")))
```

One `EventClock` read by three things and written by one. In live shadow
trading, pass no clock: the gate and adapter use the wall clock, which is
correct there and wrong for a replay (every order would deny as stale, and the
record would look like a strategy that could not trade).

A day is written **only when a later day is observed** — you do not know a day
is over until something later arrives, the same discipline `arena.book` applies
to a book tick. `finalize()` is the caller taking responsibility for that claim.
