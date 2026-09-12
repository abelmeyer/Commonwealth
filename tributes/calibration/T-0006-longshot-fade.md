---
id: T-0006
name: kalshi_longshot_fade
district: D3
family: calibration
author: human
status: draft
created: 2026-09-12
mechanism: >
  RULES §4 H8, verbatim — mechanism: "Retail lottery preference; slow
  updating vs. public nowcasts; segmented markets pricing the same event."
  Predicted trade: "Fade extremes; follow nowcast gaps; trade cross-market
  disagreement toward the deeper market." This tribute registers the FIRST
  limb only — longshot bias — because it is the only one the recorded tape
  can serve: the nowcast limb needs a public nowcast feed nobody records
  here, and the cross-market limb needs a second venue. Narrowing the
  registered hypothesis to one of its named limbs, never widening it.
  Expansion (elaboration only, not improvement): a contract that pays $1 on
  a rare outcome is a lottery ticket, and buyers of lottery tickets
  systematically overpay for the small chance of a large payoff — the
  favourite-longshot bias measured in parimutuel betting for fifty years
  and in prediction markets since Intrade. Who pays us: the retail buyer of
  the cheap side, who is purchasing the shape of the payoff rather than its
  expectation. Why they keep doing it: the preference is a taste, not an
  error to be learned out of — the same buyer returns for the next event —
  and the side of the trade that corrects it (posting most of a dollar to
  win a few cents) is capital-hungry and unexciting, which is exactly why
  the bias survives.
predicted_sign: negative
horizon: to_settlement
universe: kalshi_observed_series_d3
entry_rules: >
  At each recorded poll, for every market in the observed D3 universe
  (config/d3_universe.yaml series, membership as our own recording saw it),
  read the last book snapshot with known_ts <= asof. Enter when the YES
  side is in the longshot band [0.02, 0.06] by taking the OTHER side: buy
  NO at (1 - yes). One position per market, entered once, at the first poll
  at which the band is satisfied; never averaged, never re-entered after an
  exit. Equal contracts per position. The trade is deliberately the
  expensive-capital, cheap-fee direction: Kalshi's fee is 0.07·C·P·(1−P)
  rounded up, so 100 contracts of a 5¢ YES costs 680 bps of its $5
  notional, while the same trade taken as NO at 95¢ costs 36 bps of its $95
  — identical dollars of fee, a twentieth of the drag, because the notional
  is twenty times larger. Any result that depends on buying the cheap side
  is therefore not this hypothesis.
exit_rules: >
  Hold to settlement: the position closes on the resolution row we
  ourselves recorded (channel kalshi_resolutions, on its known_ts, never
  the venue's settlement stamp). No discretionary exit, no stop. A position
  still open at the end of the evaluation window is marked UNRESOLVED,
  valued at its last recorded book mid, and reported separately from the
  settled book — pre-committed here so that an unresolved tail cannot be
  quietly valued in whichever direction flatters the result.
sizing: fixed_contracts_draft_v1
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
  - settled_positions_below: 200
holdout_period: LOCKED
trials_at_entry: 0
capacity_estimate_usd: null
---

# T-0006 — Kalshi longshot fade (H8, first limb)

**DRAFT — not registered.** No intake, no trial spend; `trials_at_entry: 0`
is a placeholder until the operator-gated registration snapshot. The Phase 3
slate (D-148) reserves one D3 tribute; this is it.

## What the tape can serve, and what it cannot

H8 names three limbs. Only the first is implementable on what this project
records:

| limb | needs | status |
|---|---|---|
| longshot bias — fade extremes | our own book snapshots + our own settlements | **this tribute** |
| nowcast underreaction | a public nowcast feed (e.g. GDPNow, CPI nowcasts) recorded two-timestamped | no feed; not registered here |
| rates-implied vs Kalshi-implied | a second venue's prices (fed funds futures) | no feed; not registered here |

Registering the narrow limb is the honest move: a tribute that claimed all
three and then tested one would be reporting a different hypothesis from the
one it pre-registered.

## Three things that decide whether this is measurable at all

1. **Settlements must be on the tape.** The `kalshi_resolutions` channel
   exists (D-151) but records nothing until the droplet runs the new poller.
   Until then this tribute has no outcome variable and cannot be judged.
   `settled_positions_below: 200` is in the kill criteria for exactly that
   reason: a calibration claim measured on a handful of resolved markets is
   not a measurement, and the tribute should die of insufficient evidence
   rather than be rescued by a lucky tail.
2. **The universe is what we observed.** D3 membership begins 2026-08-06,
   when our recorder did, and a market enters it at our first sighting
   (D-151). Asking Kalshi today which markets exist would quietly drop every
   market that has already expired — the survivorship trap this project
   spends a whole module avoiding in D2.
3. **The fee is the hypothesis's main adversary.** See `entry_rules`: the
   same economic trade costs 680 bps or 36 bps depending on which side of
   the book it is written as. That is not an implementation detail to be
   optimised later; it is the difference between a testable edge and a
   guaranteed loss, so it is registered now.

## Next steps before this can be registered

- The strategy module (`tributes/calibration/longshot_fade.py`) computing
  the signal on `EventContext` book events through the D3 district, plus its
  binding in `funnel/bindings.py`.
- Enough recorded settlements to clear the `settled_positions_below` floor.
- The operator's read of this manifest, then `python -m intake.register`,
  which crystallises the holdout and is irreversible.
