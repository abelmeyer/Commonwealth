---
id: T-0004
name: liquidation_cascade_reversal
district: D1
family: reversal
author: human
status: draft
created: 2026-08-09
mechanism: >
  RULES §4 H3, verbatim — mechanism: "Forced deleveraging is
  price-insensitive; liquidity providers demand compensation." Predicted
  sign: "Post-cascade short-horizon reversal." Expansion (elaboration only,
  not improvement): the forced party is a leveraged account whose margin
  equity has fallen below maintenance. It is not the trader who submits the
  closing order — the venue's liquidation engine does, on the trader's
  behalf and against their preference, because the venue's own solvency
  depends on closing the position before it goes past bankruptcy price.
  That engine has no price opinion and no discretion to wait: waiting is
  not an instruction it possesses, and every second it waits raises the
  chance the loss exceeds the posted collateral and lands on the insurance
  fund. So it sends marketable orders sized to the position, not to the
  book, and it keeps sending them while accounts keep breaching — each fill
  pushes price further, which pushes the next tier of accounts below
  maintenance, which is what makes a cascade a cascade rather than a single
  print. The other side is taken by market makers and opportunistic takers
  who must warehouse inventory they did not want, at the exact moment
  realized volatility is highest, the direction of the next tick is least
  knowable, and the rest of the maker population has widened or pulled. A
  rational absorber therefore bids only at a concession to pre-cascade fair
  value, and the size of the concession is the price of the inventory risk
  and the option they are writing to the flow. That concession is our
  revenue: it is compensation for a service, not a forecast, so it does not
  require us to know anything the market does not. It keeps being paid for
  a structural reason rather than a behavioural one — the payers are the
  liquidated, who pay the liquidation penalty plus the slippage their own
  forced flow creates, and the population of liquidatable accounts is
  continuously rebuilt: leverage is re-levered after every flush, venues
  keep offering it, and maintenance-margin mechanics guarantee that the
  same forced, price-insensitive flow recurs the next time price moves far
  enough fast enough. Because the displacement is a liquidity premium and
  not new information, it is not permanent: once the forced queue is
  exhausted there is no further supply at that price, resting depth
  re-forms, and price returns toward its pre-cascade level over the
  following minutes. Standing on the other side of the cascade supplies the
  demanded liquidity and earns that displacement back as it decays.
predicted_sign: positive
horizon: 30m
universe: kraken_spot_btc_eth_sol
entry_rules: >
  Detect a cascade from trade prints: over the last burst_window (10)
  trades vs the baseline_window (50) before them, require burst volume >=
  burst_mult (3.0) x baseline per-trade mean x burst_window, dominant-side
  share >= one_sided_frac (0.8), and price displacement >= displacement
  (0.5%) in the dominant direction. On detection from flat, enter opposite
  the cascade side. Implementation:
  tributes/reversal/liquidation_cascade_reversal.py (computes on
  EventContext trade events only).
exit_rules: >
  Flatten on the first event at or after entry + hold (30 minutes on
  known_ts). Re-entry requires the detection window to refill from empty
  after an exit, so one cascade cannot double-trigger.
sizing: fixed_units_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
  - cascade_events_below: 30
  - net_edge_bps_below: 0.0
  - conditional_lift_ratio_below: 1.5
  - severity_slope_below: 0.0
  - reversal_half_life_above_min: 120
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0004 — Liquidation-cascade reversal (H3)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot, and there
is deliberately no `holdout_snapshot` key — the boundary is crystallized BY
intake from the registration instant and written back into this file
(D-120). A snapshot typed here by an author would be overwritten anyway,
and typing one would misrepresent a draft as a registered tribute.

T-0003 is deliberately NOT used by this tribute: PROGRESS.md reserves it
for H5 residual momentum (D2).

## Why each pre-committed threshold is where it is

These are pre-registration commitments. They are worth nothing if chosen
after seeing results, so every one below is derived from the mechanism
paragraph, not from any observed performance — none of this tribute's
parameters or thresholds has ever been fitted to a return series.

**`horizon: 30m`.** The mechanism says the displacement decays as resting
depth re-forms after the forced queue is exhausted. Book replenishment on a
liquid spot venue is a seconds-to-minutes process, so 30 minutes is a
deliberate over-cover: long enough that a slow refill still completes
inside the hold, short enough to remain "short-horizon" as RULES §4 H3
registers it. It is not a tuned parameter and must not become one.

**`reversal_half_life_above_min: 120`.** The complement of the horizon
choice, and the sharpest single test of the mechanism. If the reversal is
liquidity provision, it is fast — the premium is paid back while the book
is refilling. If the reversal only materializes hours later, whatever we
found is drift or unconditional mean reversion wearing the cascade's
clothes, and the registered mechanism is false even if the PnL is positive.
Two hours is four times the hold: past that, the story no longer fits.

**`conditional_lift_ratio_below: 1.5`.** The registered claim is
specifically *post-cascade* reversal, not reversal in general. If windows
carrying no cascade signature show the same 30-minute reversal, then the
detector is contributing nothing and H3 has been confused with H7-style
generic short-term reversal. The tribute must show at least 1.5x the
unconditional same-horizon reversal measured on the same tape. This can
kill a profitable strategy, on purpose: profit from the wrong mechanism is
a mis-registered hypothesis, and RULES §7 says we publish that.

**`severity_slope_below: 0.0`.** The mechanism says the displacement *is*
the compensation demanded, so a bigger, more one-sided, more displacing
cascade should pay more. Regress realized post-cascade reversal on cascade
severity (burst multiple x displacement); a slope that is zero or negative
means the size of the concession does not predict the size of the payback,
which contradicts the only economic reason the payback should exist.

**`net_edge_bps_below: 0.0`.** RULES §2 already requires positive expected
net edge under the Arena cost model at intended size; this restates it as a
kill because it is the criterion most likely to bind here. The edge is a
few tens of basis points of displacement, captured with a round trip that
crosses the spread at the single worst moment for spreads — and D1 costs
are frozen by RULES §3, with BTC-USD and ETH-USD spreads reverted to the
conservative pre-registered guesses by Amendment 5. If the gross reversal
does not clear that, the idea is dead as a tradeable claim regardless of
its statistical significance.

**`cascade_events_below: 30`.** A refusal-to-judge floor, not a death
sentence: below 30 detected cascades in the evaluation window there is no
sample from which DSR or PBO means anything, and running the judgment
anyway would burn a trial to produce a number nobody should believe. 30 is
chosen as the conventional floor at which a Sharpe-like statistic stops
being dominated by one or two events; it is stated here, before any data,
precisely so it cannot be lowered later to let a thin result through. As
§"Runnability" below records, the recorded tape currently yields **zero**.

**`dsr_below: 0.0`, `pbo_above: 0.5`, `live_dd_pct: 8`.** The standard
structural-death thresholds carried by every tribute in this package.
These mark *dead*, not *not-alive*: RULES §2's alive bar is far higher
(DSR ≥ 0.80, PBO < 0.20), and the band between is the Cryochamber. A
negative deflated Sharpe means the result does not survive the trial count
at all; PBO above one half means the in-sample selection is worse than a
coin flip out of sample; the 8% drawdown matches RULES §6's pod bench
level.

## Detection proxy (flagged for the integrator)

No liquidation feed is recorded — Kraken spot has no forced liquidations —
so the cascade is identified by its trade signature (one-sided volume
burst + displacement), which is the registered mechanism's own observable:
forced, price-insensitive flow. Real cascade-rich perp data awaits the
Phase 4 Kraken Derivatives US connector; until then the signature detector
is also what the D1 spot data can support.

This is a venue mismatch as well as a feed mismatch, and the manifest
should say so plainly rather than bury it: the mechanism's population is
margin liquidations, and a spot venue has none. What spot can contain is
the same *shape* of flow from a different cause (a fund unwinding, a
stop-loss cluster, an arbitrageur hedging a perp liquidation that happened
elsewhere). That is a defensible proxy — the mechanism is about forced,
price-insensitive flow, not about the paperwork that forces it — but it is
a proxy, and whether to register against spot or wait for perps is a
registration-time decision for the operator, in the same class as T-0002's
OFI-form decision.

## Runnability against the recorded tape (2026-08-11)

Checked before proposing this tribute as a trial, on `fixtures/real/`
(Kraken spot, D-096 export). This is an **occurrence census only**: it
counts how often the registered signature fires and which of its three
legs binds. It computes no post-cascade return, no PnL and no edge — that
is the funnel's job, spends a trial, and is operator-gated.

**Verdict: the inputs exist, the events do not.** H3 needs only trade
prints, and those are present and well-formed. The recorded trade tape is
also far longer than the book tape usually quoted for this fixture: the
book stream reconstructs to ~54 contiguous minutes per symbol, but trades
give **19.2h (BTC-USD), 18.2h (ETH-USD), 17.6h (SOL-USD)** of contiguous
coverage, in six recording segments separated by five outages. H3 reads
trades only, so the 54-minute figure does not bind it.

What binds it is that the tape contains no cascades. Feeding the registered
detector at its registered defaults over the gap-segmented tape:

| symbol | trades | contiguous | vol-burst leg | + one-sided leg | + displacement leg |
|---|---|---|---|---|---|
| BTC-USD | 29,622 | 19.2h | 4,430 | 4,077 | **0** |
| ETH-USD | 13,967 | 18.2h | 1,768 | 1,599 | **0** |
| SOL-USD | 9,262 | 17.6h | 1,090 | 985 | **0** |

The first two legs fire constantly — roughly one window in seven carries a
one-sided volume burst of 3x the trailing norm. The displacement leg fires
never, and not marginally: among the thousands of windows that clear the
volume and one-sidedness tests, the largest in-direction displacement is
**11.3 bps (BTC), 16.8 bps (ETH), 20.2 bps (SOL)** against the registered
50 bps threshold — short by a factor of 2.5 to 4.4.

The reason is regime, not detector. The whole window is a calm market:
peak-to-trough range over the entire tape is 1.29% (BTC), 1.69% (ETH),
4.90% (SOL, and that number is an artifact — see below), and the 99th
percentile of the absolute 10-trade price move is 5.0 / 11.9 / 13.8 bps.
A liquidation cascade is a tail event of exactly the kind this recording
window does not contain. **The mechanism needs a longer or more volatile
window than we have recorded.** The detector is not broken and must not be
loosened to find events — lowering the displacement threshold to 5 bps
manufactures 5-17 "cascades" per symbol out of ordinary two-sided churn,
which is the failure mode this tribute's three-leg conjunction exists to
prevent, and doing it after looking at this census would be exactly the
post-hoc fitting pre-registration forbids.

**Consequence for sequencing.** H3 cannot be trial #2. On the tape we have,
`cascade_events_below: 30` is violated by 30 events to nil, so the run
would produce no judgeable sample and would spend a trial to learn what
this census just established for free. H3 becomes runnable when either
(a) the recorder has accumulated a materially longer window that includes
at least one stress episode, or (b) the Phase 4 perp connector lands and
supplies the venue where the mechanism's actual population lives. (b) is
much the stronger option: perps have real liquidations, and a perp feed
would let the signature detector be validated against the venue's own
liquidation events instead of standing in for them.

**Latent defect found by the census, flagged for the funnel.** The strategy
has no outage awareness: it holds a rolling deque of trades and cannot see
that its baseline and its burst sit on opposite sides of a multi-hour
recorder gap. In this fixture that hazard is real but does not bite at the
registered thresholds — a gap-blind pass still detects zero. It bites one
step down: at a 0.2% displacement threshold, a gap-blind pass fires a
spurious detection at `2026-08-07 01:02:10Z`, reading the 4.7-hour gap
between recording segments as a burst displacement, and SOL's headline
"437 bps 10-trade move" is likewise entirely the 2026-08-07 02:20 →
2026-08-09 04:55 outage, not a real move. Whoever runs H3 for real must
segment on recording gaps before feeding the detector. That is a harness
concern, not a change to the registered hypothesis, so it is recorded here
rather than patched into the strategy on this branch.
