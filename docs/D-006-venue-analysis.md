---
title: D-006 venue analysis — D1 trading venue for a New York resident
date: 2026-08-02
status: analysis complete — awaiting user decision
supersedes_scope_of: D-006 (original scope "Binance vs. Bybit" invalidated by D-032)
related: D-025, D-032, RESEARCH_QUEUE 2026-08-02
---

# D-006 — Which venue can District 1 actually trade?

**Why this was reopened.** D-006 was written as "Binance vs. Bybit." D-032 established that a
US person can lawfully trade neither. This rebuilds the candidate list from the binding constraint
inward: the operator is a **New York resident**, which is stricter than "US" and eliminates
candidates that pass a US-only filter.

**What this document is not.** It does not pick the venue. It narrows five candidates to one
recommendation plus one contingency, and states exactly what must be measured before the choice
is ratified in DECISIONS.

---

## 1. Candidate screen

| Venue | Lawful for a NY resident? | Evidence | Verdict |
|---|---|---|---|
| **Binance** (global perps) | **No** | Restricted locations are US, Malaysia, Ontario. Confirmed empirically: `fapi.binance.com` returned **HTTP 451** from the home node (D-032) | **Data only**, via a permitted-jurisdiction node. Never a trading venue |
| **Bybit** | **No** | US is one of 14 fully restricted jurisdictions in Bybit's service agreement | **Eliminated** |
| **Kraken Derivatives US / Bitnomial** | **No** | Kraken holds neither a NY BitLicense nor a NY trust charter and is not authorised to operate in New York *at all*; NY and Maine residents cannot open accounts. The CFTC-regulated futures arm inherits this | **Eliminated** — passes a US filter, fails the NY filter. This is precisely why the screen had to be NY-first |
| **Coinbase Financial Markets** | **Yes** | Holds a **NY BitLicense**; registered CFTC **futures commission merchant**; nano BTC-PERP / ETH-PERP live since 2026-07-21 | **RECOMMENDED** |
| **Kalshi** (BTCPERP) | **Yes, but contested** | CFTC-approved 2026-05-29 and nationally available. However **CME Group is suing the CFTC over that approval**, and the **NY AG filed a $36B enforcement action against Kalshi on 2026-07-31** | **Contingency only** — see §4 |

## 2. Recommendation — Coinbase Financial Markets

It is the only candidate that is simultaneously lawful in New York, federally regulated, and
operating without an active challenge to the product itself.

It also clears a constraint most venues fail at this project's size. Contracts are **nano**: lot
size **0.01 BTC** and **0.10 ETH**, up to **10× leverage**, 24/7, no monthly expiry. Against the
~$1,500 D1 graduation capital in SPEC §19, a 0.01 BTC lot is a tradeable unit rather than a
rounding problem. A venue with a 1 BTC minimum would have made the whole live phase theatre.

## 3. The risk that actually matters

BRIEFING §2 justifies District 1 on the grounds that crypto is *"the only class where a solo
researcher gets free full-fidelity L2 + real fills."* That premise was formed against Binance.
Coinbase's US perps launched 2026-07-21 and their book is near-certainly **far thinner**.

This is not a footnote — it is load-bearing for the whole project:

- The **Arena's cost stack** (SPEC §6) — taker fill walk, maker queue position, adverse selection —
  needs real depth to be more than a simulation of a simulation.
- The **flagship artifact** is the per-fill predicted-vs-realised attribution table (SPEC §12). It
  is only meaningful if predictions come from the *same book* the fills happen on.

Which yields the governing rule for this decision:

> **Calibrate the cost model on the venue you trade.** Recording Binance and trading Coinbase would
> produce attribution gaps that are not *explainable* — merely wrong. Binance data is legitimate for
> breadth, H10/Kronos work, and comparison against the microstructure literature. It must never be
> the calibration source for live execution.

### Must be measured before ratifying (none of it needs capital)

1. **Depth and update rate** of Coinbase nano BTC-PERP / ETH-PERP L2 vs. recorded Binance — the
   direct test of whether the §6 cost stack has enough to model.
2. **What the API actually publishes**: full L2 or top-of-book only; websocket vs. poll; whether
   funding and open interest are exposed.
3. **Fee tier** at ~$1,500 notional, including the FCM commission layer that offshore venues lack.
4. **Feed adapter cost** — see §5.

## 4. Contingency — Kalshi

Attractive on paper because Kalshi is **already District 3**: one account and one API could serve
D1 and D3. But two live legal actions make it unfit as the primary venue today.

- **CME Group v. CFTC** attacks the BTCPERP approval itself. If it succeeds the instrument may not
  survive in its current form.
- **NY AG v. Kalshi** ($36B, 2026-07-31) targets *sports* contracts. SPEC §4 already excludes sports
  on exactly this reasoning — that instinct was correct and the situation has since escalated.

**Consequence for D3, which is a separate decision this analysis surfaces:** the plan to trade
Kalshi economic contracts is not directly attacked by either suit, but platform risk is materially
higher than when SPEC was written. Four states (MA, MI, NV, WA) have won orders restricting Kalshi
activity, and a NY federal judge denied Kalshi's request to block state enforcement on 2026-07-08.
D3 should be re-examined at the Phase 5 boundary rather than assumed intact.

## 5. Implementation cost — not a config change

The recorder is built on cryptofeed with `BinanceFutures` and `Bybit` exchange classes. Coinbase
Financial Markets futures is a **different API surface** from Coinbase spot, and cryptofeed does not
support it out of the box. Adopting Coinbase means **writing a new feed adapter**, not editing
`config/d1_universe.yaml`.

The existing architecture absorbs this cleanly, which is the payoff from how the recorder was built:
`normalize.py` is pure and venue-agnostic, the pandera schemas are the contract, and `build_feeds()`
already isolates venues. A new adapter has to produce canonical rows honouring the two-timestamp
rule and everything downstream is unchanged. Estimate: one focused session, plus tests.

## 6. What this unblocks immediately

**The critical-path recorder no longer needs a VPS.** Coinbase is reachable from the home node, so
the venue the project intends to *trade* can be recorded from the apartment starting now. The Tokyo
VPS reverts to what SPEC §16 originally called it — redundancy — plus an optional Binance research
tap. That removes the VPS from the Phase 0 critical path entirely and stops the L2 clock bleeding
while hardware decisions are made.

## 7. Recommendation summary

1. **Adopt Coinbase Financial Markets as the D1 trading venue**, conditional on the §3 measurements.
2. **Write the Coinbase feed adapter next**, and start recording from the home node.
3. **Keep Binance as a research-only tap**, explicitly barred from cost-model calibration, recorded
   from a Tokyo node if and when one exists.
4. **Hold Kalshi as contingency for D1**, and separately **re-examine D3** at the Phase 5 boundary.
5. **Do not buy a VPS** for Phase 0.

## Sources

- Binance restricted locations / HTTP 451 — <https://dev.binance.vision/t/http-451-error-and-vps-location/14685>
- Bybit restricted jurisdictions — <https://www.datawallet.com/crypto/bybit-restricted-countries>
- Kraken NY unavailability — <https://support.kraken.com/articles/where-is-kraken-licensed-or-regulated>
- Kraken/Bitnomial US perps launch — <https://coincentral.com/kraken-launches-u-s-perpetual-futures-through-cftc-licensed-bitnomial/>
- Coinbase US perpetual-style futures — <https://www.coinbase.com/blog/perpetual-futures-have-arrived-in-the-us>, <https://www.theblock.co/post/363796/coinbase-launches-perpetual-futures>
- CFTC approval of Kalshi BTCPERP — <https://www.cftc.gov/PressRoom/PressReleases/9240-26>
- CME Group v. CFTC over Kalshi perps — <https://www.courthousenews.com/cftc-faces-suit-over-approving-kalshi-bid-to-list-perpetual-futures-contracts/>
- NY AG action against Kalshi — <https://ny1.com/nyc/all-boroughs/news/2026/07/31/breaking-down-new-york-s-lawsuit-against-prediction-market-kalshi>
