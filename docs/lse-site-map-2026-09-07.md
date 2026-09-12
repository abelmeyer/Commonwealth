---
title: "London Strategic Edge, read column by column — what its site map means for us"
date: 2026-09-07
type: evaluation
status: living
related: [D-129, D-132, D-134, D-138, C11, C21, C23, C24, SPEC §4, SPEC §13, SPEC §14, SPEC §16, docs/resource-review-2026-09-06.md, tools/lse_probe.py]
---

# London Strategic Edge, read column by column

*The operator (2026-09-07): "The London Strategic Edge data looks really good. From my scan it
appears to have second by second data for crypto, stocks, forex, commodities, indices, futures.
Look into everything on the attached photo. Check the resources on their website if you can. Idk
exactly how we're using it right now but I think it could be really good."*

## The short answer

The second-by-second claim is true and the caveats are the same two the probe found on 2026-09-06:
the tape carries **no order-book depth** and, for crypto, **no venue**. So LSE is a price history,
not a fill history. That still makes it worth more than we are using it for today. Two new scoped
uses come out of this read (C23, C24 below); the backtester and the ML studio are the one part of
the site we must never touch for a tribute, for a reason that goes to the heart of the project.

## How this was checked, and what could not be

The vendor's site is blocked from this environment (egress policy; the same for archive copies).
What was read: the SDK README as shipped in `lse-data` 0.14.0 (2026-07-07; 14 releases since
2026-04-06), the PyPI metadata, search-engine copies of the site's own pages (data, API docs,
backtester, COT, calendar, ship tracking, news, company, FAQ, terms), and the probe result D-134
from the operator's own key. Pages I could only see in snippet form are listed at the end for the
operator to read in the browser — three of them settle numbers this document leaves as unknown.

## "Second by second": what is true and what is not

| Claim | True? | The caveat that matters |
|---|---|---|
| 1-second data across crypto, stocks, FX, commodities, indices, futures | **Yes.** Candles at 14 resolutions — `1s, 5s, 15s, 30s, 1m, 3m, 5m, 15m, 30m, 1h, 4h, 1d, 1w, 1mo` — for any instrument, and the raw tick tape by Parquet export (`client.history(symbol)`) | The site's own backtester page says "intraday resolutions from 1 minute", so whether **1s candles reach the whole tape or only a trailing window** is unknown. C23 tests it with one call on 2018-01-02 |
| Tick history | Yes: US stocks since 2003, FX 2009, crypto 2017-08-17 (BTC/USD 4.1B ticks), options prints 2014 | A tick is `symbol, price, bid, ask, volume, timestamp, name, replay` — **top of book, no depth, no trade/quote flag, no venue field**. Our Arena's fill simulation walks recorded L2 depth (RULES §3); this tape cannot feed it |
| Crypto | 58 instruments | `source: ""` in the catalog (D-134). If the BTC/USD tape is not Kraken, its prices are not our venue's prices; if it is an aggregate, they are nobody's. C23 settles this by matching prints against our own Kraken trades |
| Live WebSocket | Yes; replay of up to 24 h then live on one connection; free key streams 16 symbols at a time | Key-authenticated, so it can never be the browser's live-mark feed (D-136 uses the venues' public feeds). Fine for a server-side sanity feed |
| Free | Yes: one key for REST + WebSocket + exports; streaming and download share one allowance, exports have an hourly budget | **Allowance size unknown** (`/vault/usage` exists on the API; the 0.14 client has no wrapper). The operator can read it from the FAQ or hit the endpoint once |

## The site map, column by column (the photo)

| Column · item | What it actually is | For us | Verdict |
|---|---|---|---|
| **Backtesting · Backtester** | Form-based strategy builder (RSI, MACD, Bollinger, MAs, 20+ indicators; entry, exit, stop, take-profit); equity curve, max drawdown, Sharpe, profit factor, trade table; free plan 50 jobs/day, 10 stored reports; "tick-level on thirty years" | Every run there is a **trial our counter never sees**, on a cost model we did not fix (RULES §3), with no holdout lock (RULES §1). A strategy screened there and then registered here arrives with a hidden N — the exact selection bias the Gamemakers exist to price | **Never for tributes.** If the operator plays with it to learn indicators, the resulting manifest must say so in its mechanism paragraph; the Prosecutor will ask |
| **Backtesting · Machine Learning** | "ML studio": LSTM, XGBoost, CatBoost, Random Forest, transformers trained on the tick layer; price forecasting | Adaptive search with an unknowable trial count (D-095's trap), on features we cannot audit for lookahead | **Never** for tributes. Kronos (§10) remains the only forecasting-model input, and only as a feature under the gauntlet |
| **Markets · Forex / Commodities / Crypto / Stocks / Indices / Futures** | The tape by asset class: 62 FX pairs, 23 commodities, 58 crypto, 3,979 stocks (current listing only — DELISTED FAIL), 19 indices, 54 futures, 25 ETFs | **Cross-asset daily prices for the Observatory** (yields, dollar, gold, crude, equity indices, the `volatility` category): known at event time, so the two-timestamp rule holds with `known_ts = event_ts + 1 day` for backfilled history — unlike the macro series | **Adopt, scoped → C24.** Futures + COT could seed a fourth district one day; not now (three districts are fixed in SPEC §4) |
| **Data · Databank** | Bulk Parquet/CSV export of any slice; "118,000 datasets" | The loader path for C23/C24; every row through the ArcticDB store so the D-120 holdout guard governs reads; no LSE row in the repo (licence) | Adopt as the transport |
| **Data · WebSocket Docs** | `/docs/websocket`: auth, subscribe/unsubscribe, replay, option ticks | Server-side sanity feed at most | Reference |
| **Charts · Live / FX / Equities / Heatmap / Correlations** | Browser charting on the same tape | Nothing for the pipeline; the correlations view is a decent reference for our own cross-asset chart (Observatory page) | Ignore |
| **Tools · Model Visualisation** | Plots of the ML studio's outputs | Same as the ML studio | Ignore |
| **Tools · COT Data** | CFTC Commitments of Traders by futures code (`client.cot("GC")`): commercial / non-commercial / speculative positioning, weekly | Public CFTC data (released Fridays 15:30 ET for Tuesday positions); LSE is a convenient copy. Needs `known_ts = release time`, which is deterministic. Only relevant to a futures district | Reference; queue if D4 ever opens |
| **Macro Data · Bond Yields** | 202 government-yield series (`US10Y`, `DE10Y`, …) | Observatory inputs; prices, so C24 covers them | Adopt → C24 |
| **Macro Data · Inflation Map** | Choropleth of CPI by country | Visual only; the underlying series are the MACRO FAIL set (reference-period keyed, no release stamp) | Ignore |
| **Macro Data · Ship Tracking** | Live AIS vessel map: positions, routes, port congestion | No API in the SDK; a "trade-flow" signal would need history we cannot get and a mechanism we do not have | Ignore |
| **Macro Data · Economic Calendar** | US release schedule with UTC datetimes, actual/consensus/previous, revision flags — **CALENDAR PASS** | H12 blackout windows and the Observatory's release-timestamp join | **In use → C21** (loader queued) |
| **Macro Data · News** | Aggregated headlines with "AI sentiment" | LLM-derived scores with no provenance and no point-in-time guarantee | Reject |
| **Screeners · Stock Screener** | Filters over the current listing | Survivorship-biased by construction | Reject |
| **Screeners · Financials** | `financial_reports` with `filing_date` and `accepted_date` — **PIT PASS** | Free cross-check of EDGAR, which stays authoritative (D-055) | In use (cross-check only) |
| **Screeners · Insider Trading** | Form 4 purchases/sales by ticker | Filing-date keyed, so PIT-capable; but the universe is the current listing, so an insider-purchase hypothesis would be biased. EDGAR direct if ever wanted | Reference |
| **Screeners · Dividends** | Dividends and splits | Corporate actions for total returns — CRSP does this properly and survivorship-free; LSE copy for a sanity diff at most | Reference (WRDS pending) |
| **My Account** | Dashboard, layouts, backtests, alerts, databank usage | Nothing | — |
| **Company · API Docs / FAQ; Policies · Terms** | The HTTP grammar; allowance and plan limits; licence | The three pages that settle this document's unknowns (below) | Operator reads |

## What we use it for — today, and after this read

1. **Release calendar** (C21, queued): H12's pre-registered blackout windows; the Observatory's macro join.
2. **Fundamentals cross-check** of EDGAR by filing date (D-134).
3. **US options prints with implied vol and greeks** (SPEC §14): the Options Lab's US surface, later.
4. **New — C23, crypto venue attribution and 1-second regime backfill.** The one experiment that
   changes LSE's value for District 1: pull LSE's BTC/USD 1s candles for a day our recorder
   covered and match prints to our Kraken trades. If they match, LSE's 2017→2026 crypto tape *is*
   Kraken's price history at a resolution we cannot buy elsewhere for free, and it backfills the
   regime engine and the volatility/volume cross-checks (C18 does the same job from Kraken's own
   coarser CSVs). If they do not match, the tape stays unattributed and C18 carries the backfill.
   Same probe answers whether 1s reaches 2018. Nothing is stored until MATCH.
5. **New — C24, cross-asset daily inputs for the Observatory.** Yields, dollar pairs, gold, crude,
   equity indices, volatility: prices are known when they print, so backfilled daily bars carry
   `known_ts = event_ts + 1 day` and the two-timestamp rule holds without a release join. This is
   the data the regime engine (SPEC §13) was always going to need and that our own recorder,
   which sees only Kraken, cannot supply.

## What we will not use, and why it is not caution for its own sake

The backtester and the ML studio are the project's thesis in negative. A form that runs 50 free
backtests a day on 16,000 instruments is a machine for finding the luckiest of 50 tries; our
counter cannot see those tries, our cost model is not the one they used, and our locked holdout is
not locked there. The right use of a tool like that is to teach yourself what an indicator does,
never to pick what enters the Arena. Screeners and the inflation map inherit the two probe FAILs
(delisted names absent; macro without release stamps). News sentiment is an LLM's opinion with no
as-of, which the Capitol's "every number carries provenance" rule cannot render.

## Licence, allowance, fragility

- **Licence** (README + terms): data may be used for own research, trading and model training,
  commercial use included; **no redistribution**, no competing feed. Rule stands: no LSE row in
  the repo or fixtures; loaders write through the store.
- **Allowance**: unknown (D-134). Streaming and download share one budget; exports are rate-limited
  hourly. Space bulk pulls; never fire a burst.
- **Fragility**: a young company (£1.5M raised 2025-11; ~35,000 sign-ups by 2026-03; SDK at 0.14
  after four months). SPEC §16 already says "treat as a source that can vanish". Pin the client
  version; keep C18 (Kraken CSVs) and, for equities, WRDS/CRSP as the paths that do not depend on it.

## Three pages for the operator to read (browser, ten minutes)

Not commands — the site is blocked to me, not to you. Paste back the sentences you find.

1. **FAQ** (`/faq/`) and **API docs** (`/docs/api/`): the free key's allowance — requests per
   minute or day, the hourly export budget, and whether 1-second candles cover the full history.
2. **WebSocket docs** (`/docs/websocket`): whether crypto ticks name an exchange anywhere (they do
   not in the SDK schema; if the raw protocol carries a `source` we will read it).
3. **Terms** (`/terms/`): confirm the redistribution clause matches the README's summary above.
