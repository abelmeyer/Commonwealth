---
id: T-0008
name: kalshi_15m_favourite
district: D3
family: calibration
author: human
status: draft
created: 2026-09-14
mechanism: >
  RULES §4 H8, verbatim — mechanism: "Retail lottery preference; slow
  updating vs. public nowcasts; segmented markets pricing the same event."
  Predicted trade: "Fade extremes; follow nowcast gaps; trade cross-market
  disagreement toward the deeper market." This tribute registers the FIRST
  limb only — longshot bias — on Kalshi's 15-minute crypto up/down series
  (KXBTC15M, KXETH15M, KXSOL15M), which D-162 added to the recording
  universe. It is T-0006's hypothesis on a different set of markets, not a
  new hypothesis: narrowing to one named limb of H8, never widening it.
  Expansion (elaboration only, not improvement): with eight minutes left
  in a fifteen-minute window, one side of an up/down contract is usually
  priced near ninety cents and the other near ten. The ten-cent side is a
  lottery ticket on Bitcoin reversing course inside eight minutes, and the
  buyers of lottery tickets systematically overpay for the small chance of
  a large payoff — the favourite-longshot bias measured in parimutuel
  betting for fifty years and in prediction markets since Intrade. Who
  pays us: the retail buyer of the cheap side, purchasing the shape of the
  payoff rather than its expectation, and on a market that re-opens every
  quarter hour they can do it ninety-six times a day. Why they keep doing
  it: the preference is a taste, not an error to be learned out of, and
  the correcting trade — posting ninety cents to win nine, ninety-six
  times a day, with no exit until settlement — is capital-hungry and
  boring, which is exactly why the bias survives. The published "v5" bot
  that prompted this tribute trades the same side of the same markets but
  adds a stop-loss at forty cents and a take-profit at plus ten. Those
  exits are the reason it is NOT this hypothesis: a stop converts a
  calibration bet into a five-to-one momentum bet whose entire edge lives
  on where a collapsing binary actually fills, and a take-profit forfeits
  the settlement payout the bias is measured in. This tribute holds to
  settlement, which is the only way to collect a calibration edge if one
  exists and the only way to find out honestly if one does not.
predicted_sign: positive
horizon: to_settlement
universe: kalshi_15m_crypto_series
entry_rules: >
  For every market in the observed 15-minute crypto series (KXBTC15M,
  KXETH15M, KXSOL15M, membership as our own recording saw it), at the
  last recorded book snapshot with known_ts at or before T minus
  lead_minutes (8) before the settlement time we ourselves recorded, read
  the favourite side's ask (YES ask = 100 minus best NO bid; NO ask = 100
  minus best YES bid — the recorder stores each side's bids raw in its own
  cents). Enter when that ask is inside the band [band_lo (85), band_hi
  (93)] cents by buying the favourite at its ask. One position per market,
  entered once, at the first poll at which the band is satisfied; never
  averaged, never re-entered. Equal contracts per position. Held to
  settlement at fair odds, every entry loses exactly the fee, so the fee
  IS the hurdle the bias must clear: 1.12 cents (points) at 80, 0.90 at
  85, 0.74 at 88, 0.46 at 93. The band is where that hurdle sits under the
  one-point calibration floor this tribute pre-commits to; below 84 cents
  it does not, and the top is the published bot's own range.
exit_rules: >
  Hold to settlement: the position closes on the resolution row we
  ourselves recorded (channel kalshi_resolutions, on its known_ts, never
  the venue's settlement stamp). NO stop-loss, NO take-profit, NO
  intra-window exit of any kind — structurally, not as a parameter. A
  result that depends on an intra-window exit is a different hypothesis
  (a momentum bet on the binary's path) and is not this one. A position
  still open at the end of the evaluation window is marked UNRESOLVED,
  valued at its last recorded book mid, and reported separately from the
  settled book.
sizing: fixed_contracts_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
  - settled_positions_below: 500
  - calibration_gap_pp_below: 1.0
  - net_edge_bps_below: 0.0
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0008 — Kalshi 15-minute crypto favourite, held to settlement (H8, first limb)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot, and there
is deliberately no `holdout_snapshot` key — intake crystallizes it (D-120).

## Where this came from, and what was changed

The operator brought a published Kalshi bot ("Process Over Profit v5"): in
the last 8 minutes of a 15-minute crypto market, buy whichever side is priced
80–93¢, take profit at +10¢, stop out below 40¢. Worked through with this
project's own fee model, it has a real structure and a fatal dependency:

| | published bot | this tribute |
|---|---|---|
| entry | favourite at 80–93¢, last 8 min | favourite at 85–93¢, T−8 |
| take-profit | fill + 10¢ | **none** |
| stop-loss | below 40¢ | **none** |
| exit | whichever first, else settlement | settlement, always |
| risk:reward | ~5:1 against | ~8:1 against, but paid at the bias |
| edge depends on | where a collapsing binary fills a stop | whether favourites win more than their price |
| paper mode can measure it | **no** (books every stop at 40¢) | yes (settlement is a fact) |

The stop is what turns a calibration bet into a momentum bet. Below 40¢ the
underlying has crossed the strike with minutes left; the "stop" does not
limit the loss, it sells at the worst tick. The sensitivity is brutal: at an
88¢ entry, a stop that really fills at 40¢ leaves a 5pp cushion; one that
fills at 10¢ leaves nothing. That number is unmeasured — the published paper
mode books every stop at exactly 40¢ — and `tools/kalshi_15m_calibration.py`
now measures it from our own tape, outcome-agnostically, as a cost input.

Removing the exits makes the trade what it actually is: a bet that Kalshi's
15-minute favourites resolve YES more often than their price implies. That
is H8's first limb, already registered, already implemented as T-0006 on the
economic series, and this manifest is its sibling. **No RULES amendment is
needed**, which is not a convenience — it is the evidence that the reframe
lands on a hypothesis the slate already committed to.

## Why each pre-committed threshold is where it is

Derived from the mechanism and from arithmetic done before any of this tape
existed. **No value below has been chosen after looking at a result.**

**`lead_minutes: 8`.** The published bot's activation window, quoted. Late
enough that the favourite is well-formed (most of the window's information
is in the price), early enough that a book still exists to enter against.
Not tuned, and must not become so.

**`band: [85, 93]`.** The arithmetic boundary. Held to settlement, the
break-even win rate is `(entry + fee) / 100`, so at fair odds every entry
loses exactly the fee — the fee is the hurdle, and it shrinks as the
favourite gets more certain: 1.12pp at 80¢, 0.90 at 85, 0.74 at 88, 0.46 at
93. The band is where that hurdle is under the 1pp floor
`calibration_gap_pp_below` commits to, so a bias that clears the floor also
clears the fee. Below 84¢ it does not: the published bot's 80¢ bottom needs
1.12pp of bias just to reach zero, before any edge is asked for. The top is
the published range's own; above it the win shrinks toward nothing.

**`calibration_gap_pp_below: 1.0`.** The mechanism's own test. The tribute
must show the favourite's realised win rate exceeding its fee-adjusted
break-even by at least one percentage point over the settled sample. One
point is small on purpose: this is a floor below which the "edge" is
indistinguishable from the fee arithmetic, not a target. A gap of zero means
the market is calibrated and the bias does not exist on these series — the
expected and publishable null.

**`settled_positions_below: 500`.** A refusal-to-judge floor. At ~96
markets per series per day and three series, 500 in-band settlements is
roughly two to four days of tape depending on how often the band is hit.
Set higher than T-0006's 200 because a 1pp calibration gap at a 90% base
rate needs a larger sample to separate from noise: the binomial standard
error at n=500, p=0.9 is 1.3pp, so 500 is where a 1pp floor stops being
meaningless, not where it becomes decisive.

**`net_edge_bps_below: 0.0`.** RULES §2 restated as a kill. Net of the
fee at intended size and the real entry spread `tools/kalshi_15m_calibration.py`
measures — not the published bot's assumed 2¢.

**`dsr_below: 0.0`, `pbo_above: 0.5`, `live_dd_pct: 8`.** The standard
structural-death thresholds carried by every tribute in this package.

## What would make this hypothesis false

Stated before the run:

1. **The market is calibrated.** Favourites at 85–93¢ win 85–93% of the
   time. The bias does not exist on a CME-index-settled binary that reopens
   every quarter hour — plausible, since the correcting trade is cheap to
   automate. This is the most likely outcome and it is publishable.
2. **The bias points the other way.** Favourites win *less* than their
   price — late-window favourites are over-bet by momentum chasers. Then
   the published bot loses from both ends.
3. **The edge exists and the spread eats it.** The favourite's real ask at
   T−8 is wide enough that `net_edge_bps_below` binds first.

## Runnability

No occurrence census has been run and none should be run casually: RULES
Amendment 6 records that an exploratory read is a read. What
`tools/kalshi_15m_calibration.py` does read is deliberately outcome-free —
entry counts, spreads, and stop-fill paths — because those are cost inputs
RULES §3 says must come from our own recording, and none of them is the
answer this tribute asks. The answer is the funnel's job, once, and the
counter moves.
