---
title: "Operator-supplied resource review — 2026-09-06"
date: 2026-09-06
type: review
status: adopted (operator authorization in-session, 2026-09-06)
decisions: [D-128, D-129]
related: [RESEARCH_QUEUE.md, docs/external-libraries.md, D-005, D-009, D-021, D-028, D-029, D-030, D-095, D-116]
---

# Operator-supplied resource review — 2026-09-06

**Charter.** The operator supplied nineteen resources (two Google Docs, one article, five
screenshots, eleven links) with the instruction: evaluate each against three axes — **jobs**
(does it make the project stronger for hiring), **profitability** (does it help the project make
money, "even by simplifying the smallest thing"), **experience** — and with explicit permission to
rewrite conditions, rules, guidelines and plans where the project is better afterwards. Verdicts
below are therefore **ratified, not proposed** (the 2026-08-30 block in RESEARCH_QUEUE.md remains
PROPOSED — it was not part of this instruction). Every change still goes through the project's own
integrity mechanisms: dated RULES amendments, SPEC changelog, append-only DECISIONS.

**Method.** Each resource was read from its primary source where the network allowed (GitHub,
PyPI, Google Drive) and from search snippets where the proxy blocked the domain (quantframe.io,
londonstrategicedge.com, docs.tardis.dev); every claim below marked *unverified* is one the
operator can settle in minutes with a browser. Idea-integrity check first: D-001..D-127,
RESEARCH_QUEUE.md and `docs/external-libraries.md` were re-read so nothing already decided is
re-litigated without a new fact.

## The one-paragraph answer to "will this make money?"

Plainly: **none of these nineteen resources adds alpha, and five of them would make the project
worse at making money** by adding untested strategy generators (AutoHedge, Freqtrade/FreqAI,
Hummingbot's Condor harness, TradingView parameter sweeps, London Strategic Edge's ML price
forecasting) — each is the selection-bias engine the Gamemakers exist to disbelieve. At $1–10k
of capital the project has exactly three money levers, and this review moves two of them:

1. **Fees.** Kraken's entry tier (25 bps maker / 40 taker) is the single largest cost in every D1
   backtest — D-122 found even perfect foresight loses money net at that tier. Kalshi's maker
   fee is ~25% of its taker fee (≈0.44¢/contract at 50¢) and zero on many markets. The cheapest
   edge a small account can own is therefore **passive, on Kalshi** — which is why this review
   adds **H12 (Kalshi binary-market making)** to the slate (RULES Amendment 6) and registers
   **H11 (Kraken passive quoting)** as the Cryochamber's first real occupant: dead at today's
   fee tier, revivable by a machine-checkable fee/spread predicate. That is the honest version
   of "make money by simplifying": stop paying the taker fee.
2. **Breadth.** More independent bets. London Strategic Edge can, *if its delisted-ticker
   coverage checks out*, un-defer District 2 at $0 (D-007 needed $22/mo; D-063 deferred it on
   budget). D2 stays paper — its money value is indirect (factor breadth, the IB memo) but its
   **jobs** value is the largest single item in this review.
3. **Not losing.** The Gamemakers. Unchanged, and every resource that would weaken them is
   rejected below.

The single biggest simplification with money impact is not on this list: **run trial #1**
(Station 1 of `docs/turning-point.md`). Nothing has been judged yet; no allocation of effort to
new tools beats turning the machine on.

## Verdict table

Legend: **adopt** (enters the plan now, with a DECISIONS record) · **reference** (bookmarked,
not integrated) · **reject** (declined with reason) · **stands** (a prior decision already
covers it; re-checked for new facts). Axes: J = jobs, P = profitability, E = experience.

| # | Resource | Verdict | J / P / E | Why (one line) |
|---|---|---|---|---|
| 1 | **Quant Repos doc** — hftbacktest | stands (D-095 reference) | – | Read-the-queue-model, never a second execution path; no new facts |
| 2 | — VectorBT | reject; SPEC §6 corrected | – | D-085 built `sweep/` instead; SPEC still named vectorbt — text fixed to reality |
| 3 | — KalshiMarketMaker (rodlaf) | **reference → seeds H12** | J+ P+ E+ | MIT Avellaneda-Stoikov quoter for Kalshi binaries, live-only, no backtest, no fee model; the *idea* enters the slate, the code does not |
| 4 | — TensorTrade | stands (D-009 reject) | – | RL trading; sample-inefficient distraction; nothing new |
| 5 | — NautilusTrader | adopted (D-005) + **new facts** | J+ E+ | Kraken Spot **and** Futures adapters now *stable* (May–Aug 2026 releases), plus Tardis, Coinbase, Deribit, Hyperliquid, Polymarket, Databento, IBKR; Phase 5 de-risked, SPEC §12 updated |
| 6 | **Open-Source Hedge Fund Stack** (quantframe) | reference | J0 P0 E0 | "Kronos forecasts, skfolio allocates, Nautilus executes, an LLM journals" — three of four are already ours; the stack has no validation layer, which is our differentiator, so it is a mirror, not a pivot |
| 7 | **Hermes Agent** | **adopt — scope extended (D-021 → "Steward")** | J+ E+ | Read-only watcher + Mentor host under a written mandate; never an optimizer of anything gated; sequenced after trial #1; runs off the tape box |
| 8 | **Obsidian** | stands (D-015 adopted) | E+ | Vault = repo since day 0; the only missing step is the operator opening it |
| 9 | **TradingView MCP doc** | reject (engine) / reference (protocol) | J0 P− | 17,920 Pine configs per idea with no trial counter, no L2 fills, no `known_ts`, on undocumented internals; the guide's own discipline (freeze spec, keep losers, rank regions) is convergent evidence for the gauntlet — cite it |
| 10 | **AutoHedge** | stands (D-030 reject) | – | Re-checked 2026-09-06: 37 commits, Solana/Jupiter only, no backtesting; no new facts |
| 11 | **NVIDIA Quantitative Portfolio Optimization** | stands (D-029) | – | Mean-CVaR formulation adopted; GPU rejected at ~100-asset scale; nothing changes |
| 12 | **Kronos** (photo) | stands (D-028, H10) | – | The screenshot's "cumulative return with cost" is the paper's in-pretraining-window backtest — inadmissible under Amendment 1; H10 stays deferred (C9) |
| 13 | **Freqtrade** (photo) | reject / reference | P− | GPLv3 bot with adaptive hyperopt (the D-095 trap) and Telegram-controlled live trading (violates D-019); its Kraken exchange notes are worth reading at Phase 5 |
| 14 | **Hummingbot** (photo) | **reference → seeds H11** | J+ E+ | Apache-2.0 market-making framework; read its PMM/Avellaneda inventory-skew logic; Condor "AI harness" is the rejected LLM-decides-trades family; no Kalshi connector |
| 15 | **skfolio** (photo) | **adopt — Phase 7 toolkit** | J+ E+ | BSD-3, sklearn-native: Mean-CVaR, HRP/HERC/NCO, Ledoit-Wolf/OAS/denoising, CPCV + walk-forward, vine-copula stress paths; replaces the D-095 riskfolio-lib flag; the cvxpy pod optimizer keeps our √-cost turnover penalty |
| 16 | **London Strategic Edge** | **adopt (trial), scoped** | J++ P0 E+ | Free 133B-tick archive, MIT client, no-redistribution licence: **not** a D1 L2 source (no depth data) — a $0 candidate for D2 prices + corporate actions, Observatory macro series, and Options Lab US-options prints, *gated on a delisted-ticker check and crypto venue attribution* |
| 17 | **gs-quant** | reference | J+ | Apache-2.0, but pricing/data/portfolio analytics need GS institutional credentials; read the `timeseries`/`markets` API design; resume familiarity only |
| 18 | **GS Marquee Portfolio Analytics** | reject (inaccessible) | – | Institutional clients only; the capability (factor attribution + risk decomposition) is SPEC §11 already |
| 19 | **GS Visual Structuring** | reject (inaccessible) → idea captured | J+ | Institutional-only; the *idea* — a payoff/greeks "structuring lite" page — goes to the Options Lab wing of the Capitol (visual-layer operator idea #2) |
| 20 | **Kite MCP / Groww MCP** | reject | – | India-only brokers, no account possible; the read-only broker-MCP *pattern* is noted for a future Commonwealth MCP over Capitol snapshots |
| 21 | **Hyperliquid** | reject as venue / reference as tap | P0 | US persons are Restricted Persons (ToS §1.5, geo-blocked, VPN forbidden) — same class as Binance/Bybit under D-032/D-035; public data could serve H4 as a signal tap, pending a legal read |
| 22 | **Alpaca** | stands (SPEC §4 D2 paper) | – | Crypto now in 49 states incl. WA/NC but the venue is thin; no change |
| 23 | **MetaTrader 5** | reject | – | Windows-only Python API, forex/CFD (CFDs illegal for US retail), no FX district, another backtest engine |

## Per-resource notes (the parts a verdict line cannot carry)

### London Strategic Edge — what it is and what it is not
**Facts (2026-09-06).** LONDON STRATEGIC EDGE LTD, UK company 16555440, founder Falak Khan
(ex-Optiver), £1.5M raised Nov 2025, ~35k signups by Mar 2026. Free API key, one allowance
shared by streaming and downloads (`GET /vault/usage` reports it; size *unverified*), 5,000
rows/request paged, WebSocket replay ≤24h. Open-source MIT client `lse-data` (PyPI 0.14.0,
2026-07-07; first release 2026-04-06). Vault: US stocks tick since 2003, FX 2009, crypto 2017,
options prints (IV + greeks) 2014, 14,640 macro series, plus dividends/splits/financial
statements/insider trades/COT. **Data licence:** own research, trading and model training incl.
commercial use; **no redistribution** in any form.

**What it does NOT solve.** The operator's note was "solution to our data recording issues". Our
D1 recording problem is *Kraken L2 order-book depth*. LSE serves ticks with bid/ask/volume and
candles — **no order-book depth is mentioned anywhere** in the README, PyPI page or site copy, and
the crypto venue is unattributed. It cannot feed the maker queue model or the L2 taker walk. The
recorder stays primary; the D1 backfill candidates remain the 2026-08-30 block's CryptoHFTData,
Tardis and Kraken's own CSVs.

**What it may solve — District 2 at $0.** D-007 chose EODHD (~$22/mo) because it was the
cheapest source that *might* include delisted tickers; D-063 deferred D2 on budget. LSE removes
the budget objection entirely, so the gate collapses to D-007's one hard requirement:
**survivorship-free coverage.** Three checks, none done yet (the site is proxy-blocked here):
1. Delisted tickers present with full price history (probe: LEH, WCOM, ENRNQ, GMGMQ, and a
   2023 SPAC delisting).
2. Crypto tick rows carry an exchange field (if not, D1 use is limited to regime backfill, where
   Kraken's own CSVs dominate anyway).
3. `GET /vault/usage` allowance size vs a D2 universe of ~2,000 names × daily bars × 20 years.

**Two-timestamp rule.** LSE prices are venue-time series and fine as `event_ts`≈`known_ts` for
bars that were public in real time. Its "financial statements" are NOT known to be filing-date
keyed → **edgartools stays the D2 fundamentals source (D-055)**; LSE supplies prices and
corporate actions only. Macro series need their *release* timestamps, not their reference
periods — verify before the Observatory consumes them (same trap as EDGAR).

**Risks.** A one-year-old VC-funded company promising "free forever"; no redistribution means
no LSE row may ever enter `fixtures/` or the public repo (the D-096 cap policy already forbids
bulk data; this adds a licence reason). Treat as a source that can vanish: every loader writes
through the ArcticDB store so the D-120 holdout guard governs reads, and the D-007 EODHD path
remains the paid fallback, Databento (via Nautilus, $199/mo Standard or pay-as-you-go daily
bars; delisted coverage *unverified*) the second.

### Hermes Agent — from "optional Mentor host" to "Steward", and what it must never touch
The operator's proposed use is "a General that watches and optimizes varying aspects of the
project". Split it in two. **Watching** is welcome and overdue: the recorder died silently for
thirteen days in August and nobody was reading the logs. **Optimizing** is the one thing this
project's rules forbid an agent to do — a self-improving agent with a learning loop "optimizing"
strategies is adaptive search (the D-095 trap) with an LLM steering it, and "optimizing"
allocations or risk is the D-030 invariant. So D-021's scope is extended to a **Steward** role
under a written mandate (the same D-030 primitive that governs live trading):

- **May:** read the repo, `ops/vps-status`, QC reports and Capitol snapshots; post one-way
  digests to Slack; open pull requests limited to `docs/`, `ops/` and `ledger/`; host the
  Phase 6 Mentor loop (rate-limited, trial-counted, drafts only); keep the Ledger's token
  accounting.
- **May not:** hold exchange, Supabase-write or VPS credentials; run on the recording node;
  merge anything; edit RULES/SPEC/risk.yaml/CLAUDE.md; touch orders, allocations, the trial
  counter or the holdout; act on chat messages (D-019 stays one-way).
- **Sequencing:** after trial #1 (Station 1), because the turning-point roadmap says code serves
  the run and an always-on agent is a standing token cost the Ledger must see first (D-012).
  Deploy on the Mac or a separate $5 droplet — never the tape box (D-065's principle).
- **Why adopt rather than reject:** it is MIT, 242k stars, has a cron scheduler, Slack gateway,
  MCP support and container isolation — the operational surface the Prefect "morning report"
  loop was going to need anyway, and an agent operating under hard mandates is a strong story
  for the jobs axis.

### skfolio — the Phase 7 toolkit, with one boundary
skfolio covers what SPEC §11 promised to hand-roll or import piecemeal: risk parity, HRP/HERC,
Mean-CVaR and distributionally-robust CVaR, Black-Litterman, Ledoit-Wolf/OAS/denoised
covariance, factor models, *combinatorial purged CV* and walk-forward, plus vine-copula
synthetic stress paths (complementing Kronos synthetic K-lines, §11). Its transaction-cost term
is linear per asset; our pod optimizer's turnover penalty is the Arena's **√-impact** cost, which
is not expressible there — so the cvxpy pod optimizer stays custom (already built, #60/#81) and
skfolio supplies estimators, the CVaR/HRP variants and the counterfactual lines. D-010's rule
(Gamemaker statistics by hand) is untouched: skfolio is an allocator/risk library, not a verdict
input. It replaces the D-095 `riskfolio-lib` flag (better maintained, BSD-3, sklearn API).

### The market-making pair (H11, H12) — why they belong on the slate
Hummingbot and KalshiMarketMaker are both rejected *as software* (second execution paths,
LLM-in-the-loop harness, no validation) and both adopted *as hypotheses*, because passive
liquidity provision is the one strategy family that directly exercises the project's
highest-signal component — the maker queue model and the adverse-selection metric — and the one
that speaks to the market-maker audience BRIEFING names first. Full text in RULES Amendment 6;
the essentials:

- **H11 (D1, Kraken spot).** Two-sided inventory-skewed quoting. Expected outcome at the entry
  tier: **net negative** (25 bps maker fee against 1–3 bps spreads). Pre-registered destination
  is therefore the **Cryochamber**, with SPEC §7's own example predicate made real:
  `maker_fee_bps ≤ median_spread_bps_30d − adverse_selection_bps_10s`. It is the first tribute
  whose death is a measurement of the venue rather than of the idea, and the first real occupant
  of the Cryochamber. Cost: one trial.
- **H12 (D3, Kalshi economic binaries).** Two-sided resting quotes on liquid CPI/Fed/rates
  markets with per-market inventory caps and a pre-registered **blackout around scheduled
  releases** (so the counterparty is uninformed flow). Maker fee ≤25% of taker. This is the only
  item in the review with a plausible positive net edge at our capital. Fill assumption is
  conservative by construction (RULES §3 D3: displayed size or better; a resting order is filled
  only when recorded trades at its price between polls exceed the queue ahead).

**Cost-model consequence (code, queued as C12):** `costs.fees.kalshi_fee` prices the taker side
and documents maker fees as zero on general markets; the July 2026 schedule charges makers ~25%
of taker on some markets. RULES §3 lets costs become *more* conservative at any time, so the
model should charge the maker fee on every market until per-market data says otherwise.

### Kraken fee tiers, July 2026 — a note for the live-fill recalibration
Kraken replaced product-specific bands with cross-platform tiers qualified by *either* 30-day
spot volume *or* assets on platform: <$10k → 0.25/0.40; ≥$10k → 0.20/0.35; ≥$250k → 0.10/0.20.
RULES §3 binds backtests to the entry tier and that does not change; a small pod that turns
over $10k/month would realize 0.20/0.35, which is a live-fill fact for a dated amendment, never a
backtest assumption.

### TradingView MCP — why the doc is right and the tool is wrong for us
The guide (Gobi_Automates, 2026-08-17, on `tradesdontlie/tradingview-mcp`, MIT, 78 tools, CDP
over the Electron app, "undocumented internal interfaces that may change at any time",
subscription required) preaches exactly our discipline — freeze the spec, keep every loser,
rank regions not points, separate validation data. It then proposes 17,920 configurations per
idea. Under RULES §2 each is a trial; the bridge cannot register them with MLflow, models no L2
fills, has no `known_ts`, and cannot see our holdout guard. Using it would be the honest guide's
own warning made flesh ("more tests also create more opportunities to overfit"). Reject as an
engine; cite the guide in the paper as independent convergence on the protocol.

### Everything institutional (Marquee) and everything Indian (Kite, Groww)
Marquee is for Goldman's institutional clients; its two linked tools are inaccessible, and the
capabilities they represent (portfolio factor attribution; visual derivative structuring) are
already SPEC §11 and a Phase 8 Capitol page respectively. Kite and Groww are Indian brokers'
account-scoped MCPs. What is worth keeping from all four is a pattern: **read-only, account-scoped
MCP as the phone interface** — a future "Commonwealth MCP" over Capitol snapshots would answer
"is the recorder alive / what's the trial count" from the operator's phone with zero write
surface. Idea only; nothing chartered.

## Consequences applied in this review
- **RULES Amendment 6** (H11, H12) — D-129.
- **SPEC v1.6**: §6 vectorbt → `sweep/`; §4/§5 LSE as conditional D2 price source; §10 Hermes
  Steward scope; §11 skfolio; §12 Nautilus adapter facts; §13 LSE macro; §14 US options prints
  + structuring-lite page; §16 table rows; §20 changelog — D-128.
- **RESEARCH_QUEUE.md**: a ratified 2026-09-06 table (distinct from the still-PROPOSED
  2026-08-30 block).
- **docs/turning-point.md**: dated Lane B/C additions (C11 LSE probe, C12 Kalshi maker fee,
  C13 skfolio, C14 Steward mandate, C15 H11/H12 manifests); B6 rewritten.
- **docs/visual-layer.md**: operator idea #2 (structuring lite).
- **PROGRESS.md**: blocked-table row for the LSE key; session log.

## Sources
- Google Docs supplied by the operator: "Quant Repos" (5 links) and "Claude Code × TradingView
  MCP" (Gobi_Automates, 2026-08-17).
- [londonstrategicedge/lse-data](https://github.com/londonstrategicedge/lse-data) ·
  [lse-data on PyPI](https://pypi.org/project/lse-data/) ·
  [londonstrategicedge.com/data](https://londonstrategicedge.com/data/) ·
  [Companies House 16555440](https://find-and-update.company-information.service.gov.uk/company/16555440)
- [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent)
- [The-Swarm-Corporation/AutoHedge](https://github.com/The-Swarm-Corporation/AutoHedge)
- [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) ·
  [Kraken integration docs](https://nautilustrader.io/docs/latest/integrations/kraken/) ·
  [v1.228.0](https://github.com/nautechsystems/nautilus_trader/releases/tag/v1.228.0) ·
  [v1.231.0](https://github.com/nautechsystems/nautilus_trader/releases/tag/v1.231.0)
- [skfolio/skfolio](https://github.com/skfolio/skfolio)
- [hummingbot/hummingbot](https://github.com/hummingbot/hummingbot) ·
  [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) ·
  [rodlaf/kalshimarketmaker](https://github.com/rodlaf/kalshimarketmaker) ·
  [tradesdontlie/tradingview-mcp](https://github.com/tradesdontlie/tradingview-mcp)
- [goldmansachs/gs-quant](https://github.com/goldmansachs/gs-quant) ·
  [Marquee Equity Portfolio Analytics](https://marquee.gs.com/welcome/our-platform/portfolio-analytics/equities) ·
  [Marquee Visual Structuring](https://marquee.gs.com/welcome/our-platform/visual-structuring)
- [QuantFrame articles](https://www.quantframe.io/article) ("Four Repos, Four Desks";
  "Five Repos, One Engine")
- [Kalshi fees](https://help.kalshi.com/en/articles/13823805-fees) ·
  [Kalshi fee schedule PDF (7.7.26)](https://kalshi.com/docs/kalshi-fee-schedule.pdf) ·
  [Kraken cross-platform fee tiers (July 2026)](https://support.kraken.com/articles/cross-platform-fee-tier-changes)
- [Hyperliquid US availability](https://www.datawallet.com/crypto/is-hyperliquid-available-in-the-usa) ·
  [Zerodha Kite MCP](https://zerodha.com/products/mcp/) ·
  [Alpaca crypto states](https://alpaca.markets/support/what-cryptocurrencies-does-alpaca-currently-support) ·
  [Databento US equities](https://databento.com/equities) ·
  [MT5 brokers for US traders](https://www.forexbrokers.com/guides/metatrader-5-brokers)

## Addendum (same day) — second pass from primary texts, OpenBB, the broker-MCP image

The operator asked whether the first pass went deep enough. Three resources had been reached
only through search snippets or model summaries, so the READMEs and Hermes docs were pulled
verbatim (`raw.githubusercontent.com` is reachable through the proxy; the vendors' own sites are
not). Recorded in D-131; the changes:

- **London Strategic Edge**: the tick schema is `symbol, price, bid, ask, volume, timestamp,
  name, replay` — no venue, no depth — confirmed from the README. `economic_calendar()` exists
  (H12 blackout candidate). `catalog()` reports tick count and history span per symbol.
  `history()` export jobs sit under an hourly budget. Greeks are the vendor's; recompute with
  ours. `tools/lse_probe.py` (C11) checks all six open questions and prints a paste-back summary.
- **Hermes**: API server, toolsets, context files, cron, container isolation — the facts the
  Quantbot design (D-130, `docs/steward-mandate.md`) rests on. Skill self-creation and memory
  exist; both are off in the Quantbot profile.
- **KalshiMarketMaker**: Avellaneda–Stoikov parameter vocabulary and the deselect-cleanup
  invariant go into the H12 manifest draft (C15).
- **gs-quant**: offline `timeseries` module → dev-oracle candidate (verdict upgraded).
- **OpenBB** (AGPL-3.0): reference — release calendar #2, optional read-only Quantbot MCP tool,
  D2 fallback #4; hosted Workspace rejected as a visual layer.
- **Broker MCP image** (Kite, Groww, Hyperliquid, Alpaca, MT5): verdicts stand; the pattern they
  share — an account-scoped, read-mostly agent surface — is exactly what the Quantbot is.
- **QuantFrame "Five Repos, One Engine"**: still unread (blocked); not guessed.
