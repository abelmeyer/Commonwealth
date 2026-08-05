---
title: D-007 analysis — survivorship-free daily equity data source for District 2
date: 2026-08-04
status: analysis complete — awaiting user decision
related: D-007 (DECISIONS.md, OPEN), SPEC §4 (District 2), SPEC §5 (Cornucopia, D2 line), D-046 (budget doctrine)
---

# D-007 — Which daily equity data source for District 2?

**What this document is not.** It does not pick the vendor. Per the Track B charter
(docs/parallel-tracks.md) this is analysis only — candidates, cost, delisted coverage, and a
recommendation for the user to ratify (or reject) as a dated DECISIONS.md entry. This worker
session does not have write access to DECISIONS.md.

**The binding constraint.** SPEC §4 requires District 2's universe to be "liquid US equities incl.
delisted (survivorship-free source required)." A backtest built on a data source that silently
drops delisted names is not honest — it can only ever show what survived, which is exactly the
self-deception the whole project's Gamemaker apparatus exists to catch (D-001, D-003). This is not
a nice-to-have; a source that fails this test is disqualified regardless of price or ease of use.

**The pre-registered budget.** DECISIONS.md already stubs D-007 with a constraint: **"must include
delisted names; budget ≈ $0–30/mo."** That number was set before this research and materially
narrows the field below — several data-quality leaders (Norgate, Polygon/Massive's full-history
tier) clear the delisted-coverage bar comfortably but not the budget bar. Closing D-007 means either
ratifying a sub-$30/mo vendor or explicitly amending the budget stub, and only the user can do the
latter.

---

## 1. Candidate screen

| Candidate | Delisted coverage | Cost | Verdict |
|---|---|---|---|
| **EODHD** (EOD Historical Data API) | Documented: "delisted tickers are available in any of our packages" | **€19.99/mo** (~$22) cheapest tier that includes it | **RECOMMENDED** — inside budget, coverage is a written vendor claim, not an upsell |
| **Tiingo** | Unconfirmed — an open, unanswered community question | $30/mo (Power, individual) | **Contingency** — at the top edge of budget with the one thing D-007 requires unverified |
| **Sharadar** (SEP + SF1, via Nasdaq Data Link) | Strong: 16,000+ US companies incl. delisted, EOD prices since 1998, PIT by construction | **Unpublished** — quote/account-gated | **Cannot rank without a quote** — historically reported by the community in the $50–150+/mo range, likely over budget, but this project could not confirm a current figure |
| **Norgate Data** | Best-in-class: purpose-built for survivorship-bias-free backtesting, US coverage to 1950 | **$52.50–57.75/mo** (Platinum, 6/12-mo terms only, no monthly plan) | **Over budget** — the domain gold standard; fallback if EODHD's data quality disappoints and the user approves a budget amendment |
| **Polygon.io / Massive** (rebranded Oct 2025) | Weak: community reports describe delisted-ticker metadata as "spotty" | $199/mo (Advanced tier) for full history | **REJECTED** — fails both the coverage bar and the budget bar |
| **Alpaca Market Data API** | Not survivorship-free by itself — sourced from IEX/SIP feeds oriented at currently-tradable symbols; no confirmed delisted-history endpoint | Free (already in the stack — District 2's paper execution venue per SPEC §4) | **Not a universe source** — see §4 below for what it's still good for |
| **Yahoo Finance / yfinance** | Explicitly NOT survivorship-free — delisted tickers vanish from the public site | Free | **REJECTED on data-integrity grounds** — the free option is the textbook survivorship-bias trap this project's own thesis (D-001) warns against |
| **CRSP** | Academic gold standard, the standard finance-research literature benchmarks against | Institutional licensing, commonly quoted five figures/yr | **REJECTED** — wildly over the $0–30/mo budget; a university/employer-licensed seat would change this, but nothing in this project's stack provides one |
| **IEX Cloud** | N/A | N/A | **REJECTED — defunct.** Retired by IEX Group between May and Aug 2024; do not build against it |

---

## 2. Recommendation — EODHD, EOD Historical Data ("All World") tier

**€19.99/mo (~$22 at current FX), inside the pre-registered $0–30/mo budget**, with delisted-ticker
coverage stated directly in the vendor's own documentation rather than buried in an enterprise tier:
"Delisted tickers are available in any of our packages." Plain REST API, no desktop client required
— fits the same poll-and-normalize shape this project already built for D3 (`cornucopia/kalshi/`),
so a future D2 daily-bars loader can reuse that pattern rather than inventing a new one.

**What must happen before this is trusted, not just believed.** Every other data-source decision in
this repo was settled by empirical verification, not vendor copy — D-032 (Binance 451, discovered by
actually trying), D-038/D-049 (Kalshi tickers/fields, discovered by an actual `--once` run). D-007
should get the same treatment before a subscription is paid for: sign up for EODHD's free/trial tier
and pull a handful of *known* delisted names — e.g. a company that went bankrupt or was acquired
years ago (Lehman Brothers, Bear Stearns, a recent 2024/2025 delisting) — and confirm the daily bars
actually come back with real history, not just an active ticker list that happens to mention them.
If that check fails, fall back to Tiingo's equivalent trial before spending anything.

**Runner-up — Tiingo Power ($30/mo).** Same budget ballpark, a longer track record in the retail-quant
community and the IEX-Cloud-alternatives conversation, but delisted-stock coverage for its EOD
dataset is an open question this research could not close (an unanswered forum thread asking exactly
that was the most direct evidence found). Worth the same trial-and-verify treatment if EODHD's
coverage or data quality disappoints — do not pay for a full month of either without first confirming
delisted history comes back for a real ticker.

**If neither survives verification.** Sharadar and Norgate are both credible on data quality — Norgate
in particular is the domain-specific standard precisely for this problem — but both look to exceed
the $0–30/mo stub (Norgate confirmed at $52.50+/mo; Sharadar's current price could not be confirmed
without an account). Escalating to either is a budget-amendment decision, not a data decision, and
per D-046 (budget doctrine) needs the user's explicit ratification before any spend — this document
does not make that call.

## 3. What Alpaca still covers (already in the stack)

SPEC §4 already names Alpaca as District 2's **paper execution venue** — that is unaffected by this
analysis. What Alpaca's market data API does *not* appear to solve is D-007's actual ask: a
survivorship-free universe for backtesting. Its historical bars are not documented as covering names
that have since delisted, which is precisely the gap D-007 exists to close. Recommendation: keep
Alpaca for paper order execution and same-day daily bars on the live-selected universe; source the
point-in-time, delisted-inclusive backtesting universe from whichever vendor D-007 settles on.

## 4. What this analysis could not verify

Flagged explicitly rather than papered over, per this project's own "no silent gaps" standard
(D-047, D-049):

- **Sharadar's actual current price.** Nasdaq Data Link's public pages did not surface a self-serve
  number during this research; closing this needs a Nasdaq Data Link account or a direct quote.
- **Tiingo's delisted-stock coverage for EOD data.** Not confirmed either way by vendor
  documentation found in this research.
- **EODHD's actual data quality/depth for a specific, real delisted name.** The vendor's *policy*
  is documented; this analysis did not have EODHD account access to pull a live sample. §2 above
  makes this the first thing to check, not the last.
- **All prices are as observed 2026-08-04** and vendor pricing pages change; confirm current pricing
  before committing to a subscription.

---

## Sources

- [Norgate Data — Overview](https://norgatedata.com/)
- [Norgate Data Review – Alvarez Quant Trading](https://alvarezquanttrading.com/blog/norgate-data-review/)
- [EODHD — Free and paid plans for Historical Prices and Fundamental Financial Data API](https://eodhd.com/pricing)
- [EODHD — How to Find Historical Stock Prices for Delisted Companies?](https://eodhd.com/financial-academy/financial-faq/historical-stock-prices-for-delisted-companies)
- [EODHD — Delisted Stock Companies Data](https://eodhd.com/financial-apis/delisted-stock-companies-data)
- [Tiingo — Stock Market Tools pricing](https://www.tiingo.com/pricing)
- [Tiingo and delisted stocks — AmiBroker Community Forum](https://forum.amibroker.com/t/tiingo-and-delisted-stocks/26140)
- [QuantRocket — Sharadar Data: US Fundamentals, Insider Holdings, ... End-of-Day Prices](https://www.quantrocket.com/sharadar/)
- [Sharadar Alternative: $49/mo PIT Fundamentals API — tradevodata.com](https://tradevodata.com/alternatives/sharadar)
- [Polygon.io is Now Massive — massive.com blog](https://massive.com/blog/polygon-is-now-massive)
- [A Complete Review of the Polygon.io API — Medium](https://medium.com/@yolotrading/a-complete-review-of-the-polygon-io-api-everything-you-wanted-to-know-c79e992a74ff)
- [IEX Cloud Has Shut Down: Analysis & Migration Guide — Alpha Vantage](https://www.alphavantage.co/iexcloud_shutdown_analysis_and_migration/)
- [Alpaca — Historical bars API reference](https://docs.alpaca.markets/us/reference/stockbars)
