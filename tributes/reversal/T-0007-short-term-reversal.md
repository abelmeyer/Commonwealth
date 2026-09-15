---
id: T-0007
name: short_term_reversal
district: D2
family: reversal
author: human
status: draft
created: 2026-09-14
mechanism: >
  RULES §4 H7, verbatim — mechanism: "Liquidity provision to
  non-informational demand." Predicted sign: "Reversal stronger when move
  was NOT volume-confirmed." Expansion (elaboration only, not
  improvement): a stock that fell hard over the past week fell for one of
  exactly two reasons, and the whole hypothesis is the claim that they can
  be told apart before the fact. Either somebody learned something — an
  earnings miss, a downgrade, a guidance cut, a regulatory surprise — in
  which case the new price is the market's considered estimate and there
  is nothing to collect by standing against it. Or somebody simply needed
  to sell: a fund meeting redemptions on a schedule set by its
  shareholders rather than by this company's prospects; a portfolio
  liquidated by an estate or a divorce; an index fund forced to sell a
  deletion at whatever the close is; a taxable account harvesting a loss
  before year end; a margin clerk closing a position that has nothing to
  do with this name except that it was in the account. That seller is not
  expressing a view. They are buying immediacy, and immediacy is a
  service with a price. Whoever takes the other side accepts inventory
  they did not want, at a moment when they cannot know whether the seller
  is informed, and must be compensated for that risk or they will not
  take it. The compensation is the concession in price, and it is
  returned as the concession decays: once the forced supply is exhausted,
  there is no further seller at that level, other buyers return, and the
  price recovers toward where it was. That recovery is our revenue. It is
  payment for a service rendered, not a forecast, so earning it does not
  require us to know anything about the company that the market does not.
  The payers keep paying because the things that force them are
  structural features of how money is managed rather than mistakes anyone
  can learn out of: redemption windows, index reconstitution calendars,
  maintenance-margin arithmetic and the tax year all recur on schedules
  nobody sets to suit us, and the population subject to them is
  continuously replenished. Volume is what separates the two cases, which
  is why the condition sits inside the registered hypothesis and not in a
  filter added afterwards. Information arrives with participation: when
  the market is genuinely repricing a company, many participants trade,
  and volume rises alongside the move. Liquidity demand has the opposite
  signature — one motivated participant pushing price through a book
  nobody else is attending, on volume no greater than any ordinary week.
  So a large move on ordinary volume is the observable form of the case
  we want to be paid for, and a large move on heavy volume is the
  observable form of the case that will run us over.
predicted_sign: positive
horizon: 5d
universe: crsp_common_shares
entry_rules: >
  On each of the asset's daily bars, the last lookback (5) sessions form
  the formation window and the 60 sessions before it form the volume
  baseline (a fixed denominator, not a swept parameter). Enter only when BOTH hold: (a) the formation
  return is at least move_threshold (0.05) in magnitude; (b) mean volume
  over the formation window is no more than volume_ratio_max (1.0) times
  mean volume over the baseline window. On entry from flat, take the side
  opposite the move — a fall is bought, a rise is sold. Implementation:
  tributes/reversal/short_term_reversal.py (computes on d2_daily_bars
  events only, on known_ts).
exit_rules: >
  Flatten after as many of this asset's own subsequent sessions as the
  formation window is long (hold = lookback: a move that took five
  sessions to form is faded over five). The
  holding period is counted in sessions, never in wall-clock time: a
  calendar hold on daily data spans one bar across a long weekend and
  three across a midweek stretch, which is two different holding periods
  wearing one number. Re-entry requires the formation window to refill
  from empty after an exit, so one move cannot double-trigger.
sizing: fixed_units_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
  - reversal_events_below: 100
  - net_edge_bps_below: 0.0
  - volume_conditional_lift_ratio_below: 1.5
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0007 — Short-term reversal, volume-conditioned (H7)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot, and there
is deliberately no `holdout_snapshot` key — the boundary is crystallized BY
intake from the registration instant and written back into this file
(D-120). A snapshot typed here by an author would be overwritten anyway,
and typing one would misrepresent a draft as a registered tribute.

T-0003 is deliberately NOT used by this tribute: it is reserved for H5
residual momentum, which needs the Phase 7 factor model. H3 took T-0004,
H4 took T-0005, and H8's first limb took T-0006.

## Why this is the tribute that could run first

Every other hypothesis on the slate is waiting for a feed. H1 needs
funding, which nobody records. H3's events have never occurred on the
recorded tape (T-0004's own census: zero cascades). H4 needs a second
venue. H5 needs a factor model that is three phases away. H2 is ready but
its District 1 recorder has to prove seventy-two unbroken hours first.

H7 needs none of that. District 2's data is CRSP, it reaches back to 1945,
and it is already on the research machine — `districts/d2/universe_loader.py`
wrote 78,716 listing intervals (26,010 tickers, 74,912 ended, 3,804 still
open) and `districts/d2/bars_loader.py` pulls the matching price panel. The
research window runs from whatever start is declared to **2024-06-30**, the
day before D2's locked holdout opens. Nothing about this tribute waits on a
recorder, which is the entire reason it exists as a candidate now.

## Why each pre-committed threshold is where it is

These are pre-registration commitments. They are worth nothing if chosen
after seeing results, so every one below is derived from the mechanism
paragraph or from the published literature that named the effect, never
from any observed performance. **No parameter here has been fitted to a
return series, and no value below has been chosen after looking at one.**

**`lookback: 5` and `horizon: 5d`.** One trading week, each way. The
formation window is the canonical short-term reversal horizon — Jegadeesh
(1990) and Lehmann (1990) named the effect at weekly and monthly frequency
— and taking it from the literature rather than from a sweep is the point:
a window chosen here would be a window chosen by us, and the first thing a
reader should be able to verify is that it was not. The holding period is
set equal to the formation window because the mechanism says the
concession decays as forced supply is exhausted and ordinary buyers
return, which is a process on the same timescale as the selling that
created it. Symmetric is the assumption that needs no justification;
anything else would need one.

**`move_threshold: 0.05`.** Five percent over a week is roughly two
standard deviations for a typical US common share, so it selects moves
large enough to be an event rather than noise, while staying far short of
the tail where a move is almost certainly information. It is a
round number chosen for being round, which is the honest way to pick a
threshold you have no prior about, and it is stated here so that lowering
it later to find more trades is visible as what it would be.

**`volume_ratio_max: 1.0`.** The registered condition is "NOT
volume-confirmed", and the natural boundary of that phrase is *no more
volume than usual* — a ratio of one. Any other number would be a claim
about how much extra volume still counts as unconfirmed, which the
hypothesis does not make and we have no basis to invent. One is the
boundary the words already imply, and putting it anywhere else would be
choosing a parameter while appearing to read a definition.

**`baseline_window: 60`.** About a quarter of trading sessions: long
enough that the volume norm is not itself moved by the week being judged,
short enough to track a name whose typical activity genuinely changes
(a company that grows, or is added to an index, does not have the same
normal volume it had five years ago). It is a denominator, not a signal.

**`volume_conditional_lift_ratio_below: 1.5`.** The sharpest test of the
mechanism, and the one most likely to kill a profitable strategy on
purpose. H7 does not claim that short-term reversal exists — that is
fifty years old and thoroughly arbitraged. It claims that reversal is
**stronger when the move was not volume-confirmed**. So the tribute must
show at least 1.5x the reversal of the *same* rule run without the volume
condition, on the same names over the same window. If the unconditional
version does as well, we have rediscovered generic short-term reversal,
the volume condition is contributing nothing, and the registered mechanism
is false even if the equity curve is pleasant. Profit from the wrong
mechanism is a mis-registered hypothesis, and RULES §7 says we publish it.

A note on reading that ratio, recorded here because it will matter when
the number comes back. A lift ratio below 1.0 — the conditional version
doing *worse* than the unconditional one — is not a weak result that fell
a little short of the bar. It is a refutation: H7 predicts the sign of the
difference, and that sign would have come out backwards. It needs no
separate kill criterion, because the 1.5 floor already catches it, but it
must not be reported as a near miss when it is the hypothesis being wrong.

**`net_edge_bps_below: 0.0`.** RULES §2 already requires positive expected
net edge under the Arena cost model at intended size; it is restated as a
kill because it is plausibly the binding constraint here. The edge is a
few hundred basis points of weekly reversal, but it is collected with a
round trip in names selected *for having just moved a long way*, which is
when spreads are widest and impact is worst, and D2 costs include the
short-side borrow that a symmetric long/short rule incurs on half its
positions. A gross reversal that does not clear that is not a tradeable
claim regardless of its t-statistic.

**`reversal_events_below: 100`.** A refusal-to-judge floor, not a death
sentence: below 100 qualifying entries there is no sample from which DSR
or PBO means anything, and running the judgment anyway would spend a trial
to produce a number nobody should believe. It is set higher than T-0004's
30 because this is a cross-sectional daily strategy over hundreds of names
rather than a rare-event detector — 100 entries is a low bar for this
design, and a window that cannot clear it is too short to judge.

**`dsr_below: 0.0`, `pbo_above: 0.5`, `live_dd_pct: 8`.** The standard
structural-death thresholds carried by every tribute in this package.
These mark *dead*, not *not-alive*: RULES §2's alive bar is far higher
(DSR ≥ 0.80, PBO < 0.20), and the band between is the Cryochamber.

## What would make this hypothesis false

Stated before the run, so it cannot be renegotiated after one:

1. **The volume condition does nothing.** Conditional and unconditional
   reversal come out within 1.5x of each other. This is the most likely
   failure and the one the design is built to catch.
2. **The sign reverses.** Large moves on quiet volume *continue* rather
   than revert — which would mean quiet-volume moves are the informed
   ones, and the mechanism has the causality backwards.
3. **The edge is real and smaller than the cost.** The most likely
   *honest* outcome for a fifty-year-old published effect, and a perfectly
   publishable one under RULES §7.

## Runnability against the available data

Unlike T-0004, no occurrence census has been run for this tribute, and
none should be run casually: RULES Amendment 6 records that an exploratory
read is a read, and the `reversal` family's trial count is what pays for
it. What can be said without looking at a return series is structural:
the panel exists (CRSP daily bars, 1945→2024-06-30, the holdout refused at
the source), the two-timestamp rule holds by construction (`event_ts` is
the session close, `known_ts` adds the vendor publication lag), and
`districts/d2/universe_loader.py`'s point-in-time membership means a
backtest sees the names that existed on each decision date, delisted ones
included. Whether the events clear `reversal_events_below: 100` is a
question for the funnel, and answering it spends a trial.
