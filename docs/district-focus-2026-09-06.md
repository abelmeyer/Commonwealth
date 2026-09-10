---
title: "Which district first? Data cost, trading access and edge at our size — analysis and recommendation"
date: 2026-09-06
type: analysis
status: RATIFIED 2026-09-10 as DECISIONS D-143 ("D3 + D2"); the D-135 number named below was taken meanwhile
related: [D-007, D-032, D-036, D-063, D-116, D-122, D-127, D-130, D-134, RULES §3, RULES §6, SPEC §4, SPEC §14]
---

# Which district first?

**The operator's question (2026-09-06).** "The data issue is proving very challenging. I don't have
the money for a data subscription and want to focus on one of crypto, prediction markets, equities.
What is the easiest to get data for and trade with? Also consider options."

## The answer in one paragraph

**Focus live trading on District 3, Kalshi.** It is the only one of the four where the venue itself
gives us every byte we need for free (books, trades, resolutions, candlestick history over a public
API), where we can lawfully trade from both of the operator's states, where $500 is a meaningful
stake (contracts cap at $1), where the maker fee is about a quarter of a cent per contract instead of
25 basis points, and where the project already has two pre-registered hypotheses (H8 calibration
edges, H12 market-making) and a running poller. Crypto keeps recording in the background because the
recorder is built and free, and trial #1 (T-0002, order-flow imbalance on Kraken) still runs first
because the data for it already exists and running it proves the whole machine, but no more time
goes into crypto *data vendors*. Equities stay parked (paper-only in v1, and the one free source
just failed the survivorship test). Options are the most interesting and the slowest to money: they
become the Options Lab's research surface at $0 (London Strategic Edge's options prints plus our
QuantLib-validated pricers), never live in v1, as RULES §6 already says.

## The comparison, honestly

| | D1 · crypto (Kraken spot) | D3 · Kalshi (economic binaries) | D2 · US equities | Options |
|---|---|---|---|---|
| **Data we have free today** | Own L2/trades recorder (72h accepted, D-127; book-depth fix built, not redeployed); Kraken's full trade-history + OHLCVT CSVs since inception (C18); CryptoHFTData L2 trial pending (C17) | Own poller since 2026-08-06 (books + trades; interior holes are an open Phase-1 finding, D-127); Kalshi's public REST incl. candlestick history; resolutions | EDGAR fundamentals (PIT, D-055). Prices: LSE **failed** the delisted check (D-134); EODHD ≈ $22/mo is the cheapest honest source (D-007) | LSE options prints with IV/greeks 2014+ (free, no redistribution); Deribit history via Tardis (paid); live chains via a broker |
| **What is still hard** | L2 depth is the whole difficulty: the recorder has died three ways; vendors cost $300+ | Thin books in economic markets; poller holes to characterize; fills only at displayed size (RULES §3) | Paying for prices; survivorship-free coverage; no live trading in v1 anyway | OPRA-grade live data is expensive; Deribit excludes US persons; margin/tail risk |
| **Can the operator trade it lawfully?** | Yes, Kraken (D-036) | Yes, CFTC-regulated; WA and NC | Paper only (Alpaca), by design | Alpaca/IBKR offer options; **RULES §6: options paper-only in v1** |
| **Fees at our size** | 25/40 bps entry tier: D-122 showed even perfect foresight loses net at T-0002's frequency | Taker ≤ 1.75¢/contract at 50¢, **maker ≈ 0.44¢** (some markets zero) | n/a (paper) | Per-contract commissions + wide spreads at retail size |
| **Capital fit** | $1,500 graduation; fee drag dominates | **$500 graduation; contracts are $1, so position sizing works** | $0 (paper) | Tail risk exceeds bankroll (SPEC §14) |
| **Machinery already built** | Recorder, loaders, cost stack, Arena, T-0002 rehearsed (D-122) | Poller, Kalshi fee model, MiroFish harness (hash-chained), H8 scoring framework, D3 natively out-of-sample (RULES §1) | EDGAR loader only | BS/CRR/MC pricers validated vs QuantLib (D-054) |
| **Edge plausibility at $500–2k** | Low after fees; H11 pre-registered as the Cryochamber's fee-tier occupant | **Plausible**: calibration biases (H8) and spread capture with a release blackout (H12) are structural, not informational races | Research value only | Unknown; "edge smaller than friction" is the expected publishable outcome |
| **Jobs axis** | Market-maker audience: the cost stack is the showcase — already built, keeps its value | Hedge-fund/quant audience: forecasting, calibration, Brier scoring, a live record | Cross-sectional factor work (the classic interview material) — deferred, not lost | Derivatives desk appeal — strongest as a Lab with real prints, not as live trading |

## What changes if this is ratified

1. **SPEC §4**: D3 becomes the *primary live* district; D1 is "recorded, evaluated in the Arena,
   live deferred"; D2 unchanged (paper, deferred). RULES §4's slate is untouched — every hypothesis
   stays registered; the order of execution changes, not the pre-registration.
2. **Capital** (RULES §6 stands): $500 D3 graduation capital; D1's $1,500 stays in reserve until a
   D1 tribute passes the cost gate. No amendment needed.
3. **Phase 5 execution**: NautilusTrader has no Kalshi adapter, so the D3 execution shell is a thin
   client over Kalshi's official API under the Victors' Village safety primitives (mandate, kill
   switch, fail-closed gate, audit ledger — D-030). Reconciliation and attribution are venue-agnostic.
4. **Data work that stops**: Tardis quote, Crypto Lake. **Data work that continues, cheaply**: the
   recorder (redeploy the book fix behind healthchecks, C16), Kraken CSV backfill (C18), the
   CryptoHFTData overlap (C17 — one half-day, then done), the release-calendar loader (C21, needed
   by H12), the D3 poller-hole characterization (D-127's open finding).
5. **First live pod**: a D3 tribute (H8 or H12) after Phase 4 acceptance — RULES §6's $0-until-then
   rule is unchanged.
6. **Options**: Options Lab (SPEC §14) proceeds as paper research using LSE prints as the surface
   data and our pricers for greeks; the GS Marquee tools cannot help (institutional credentials), and
   the resume line comes from the Lab's write-up, not from a login we cannot get.

## What does not change

Everything statistical: the trial counter, DSR/PBO bars, the holdout, the gauntlet. The Kalshi fee
model already implements the published schedule; C12 makes the maker fee explicit. The recorder
stays primary for D1 (record-what-you-trade, D-035/D-036); it simply stops being the critical path.

## Decision requested

Reply "D3 first" (or an alternative) and this becomes DECISIONS D-135 with the SPEC §4 changelog
entry; nothing in RULES changes.

## Addendum 2026-09-07 — the equities answer changes: Duke's library subscribes to WRDS, and WRDS carries CRSP

**Why the free source failed, in plain words.** A price dataset that only contains companies which
still exist today makes every backtest a liar: the bankruptcies, frauds and failed mergers (Lehman,
WorldCom, Enron, SVB, Bed Bath) have vanished from it, so a strategy tested on it never had to hold
a loser to zero. That is *survivorship bias*, and it is the single hard requirement D-007 set. London
Strategic Edge has none of those six tickers (D-134). Free sources that scrape current listings
(yfinance-style) have the same defect plus licence problems.

**The way out costs $0 and is the industry standard.** Duke's library subscribes to **Wharton
Research Data Services (WRDS)** — 55 datasets including **CRSP** (the Center for Research in Security
Prices: every NYSE/AMEX/Nasdaq security with *delisting returns*, the survivorship-free gold standard
that hedge funds and academics both use) and, in most university packages, **Compustat**
fundamentals. Current Duke students are eligible for an account; masters/undergraduate accounts are
restricted in summer unless enrolled or an RA, and it is September. Access is through
`library.fuqua.duke.edu/databases/wrdsinfo.htm` → request an account at WRDS with a `@duke.edu`
address; approval by Duke's WRDS representative typically takes a few days; then the `wrds` Python
package queries CRSP daily prices (`crsp.dsf`), delisting events (`crsp.dsedelist`) and Compustat
(`comp.funda`) directly into our store.

**The licence, honestly.** WRDS data is for **academic research and teaching, not commercial use**,
and may not be redistributed. That fits District 2 exactly as designed: D2 is *paper-only in v1*
(SPEC §4), its output is research and the write-up, and no CRSP row ever enters the repository (the
same rule LSE and Tardis carry). Trading real money on CRSP-derived signals would breach the licence
and is not planned; if D2 ever goes live it needs a commercial data source first (EODHD, D-007).

**Employer axis.** This is the strongest resume line available to the project: cross-sectional
factor research on CRSP/Compustat with EDGAR point-in-time fundamentals, run through the same
gauntlet as everything else, with a pre-registered holdout (RULES §1: 2024-07-01 → 2026-06-30).
Interviewers at hedge funds recognise CRSP; none of them will ask which prediction-market API we used.

**gs-quant, verified from its source (2026-09-07).** `gs_quant/session.py` authenticates with an
OAuth `client_id`/`client_secret` against Marquee; every `measures_*` module, portfolio analytics and
derivative pricing go through that session and are unavailable without a GS client login — the
Marquee tools in the operator's links are the same wall. Runs offline over pandas: `timeseries.
algebra / analysis / statistics / econometrics / technicals / datetime`, **`event_study`** (relevant
to H6 PEAD and H9 13F event studies) and **`tca`** (transaction-cost analysis). Verdict: reference as a
differential oracle for our own event-study and TCA arithmetic (the empyrical pattern, D-095),
never a runtime import. Nothing more is publicly unlocked; there is no free developer tier.

**Revised recommendation — two tracks, one machine.**
- **D3 Kalshi — the live district** (unchanged): free venue data, lawful, $500 fits, maker fee ≈ ¼¢,
  H8/H12 pre-registered. This is where the working system and the first real P&L come from.
- **D2 US equities — the research district, at $0 via WRDS** (new): un-deferred *conditionally on the
  operator obtaining a WRDS account*; paper-only; H5/H6/H7/H9 as pre-registered; Open Source Asset
  Pricing (Chen–Zimmermann) as the free baseline library; the Options Lab can later read US options
  prints from LSE for the derivatives write-up. This is where the employer-facing work comes from.
- **D1 crypto** keeps recording; trial #1 still runs; no vendor spend.

Decision requested: "D3 live + D2 research via WRDS" (or an alternative) → DECISIONS D-135; D-007's
EODHD path becomes the fallback if the account is refused.

**Outcome (2026-09-10).** The operator chose "D3 + D2". Recorded as **D-143** (D-135 had been used by
the Mentors' cap on 2026-09-07); the WRDS account was approved the same day (D-142). One change from
the recommendation above: the operator also asked to focus the VPS on the traded district, so the D1
recorder on the VPS is paused rather than kept running in the background.

