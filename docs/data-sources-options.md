---
title: "Options data sources — an honest inventory (D-195)"
date: 2026-09-27
type: reference
related: [D-142, D-152, D-161, D-129, D-191, D-194, D-195, SPEC §14, RULES §1, docs/wrds.md]
---

# Options data, in plain words

**What this document is.** Round 20's operator instruction was to "wire in all crypto / options
data that we can use (for research or trading)." This track (W16) owns *options*; a sibling track
(W17) owns crypto spot/perps. Before wiring anything, here is what actually exists, what it costs,
who is allowed to use it for what, and whether this round wires it. Three questions matter for
every source below, and they are answered separately because a "yes" on one is not a "yes" on the
others:

1. **Can we use it for research** (fitting a model, backtesting, writing up a result)?
2. **Can we trade on it** — specifically, can a US person (this project) actually place an order
   on the venue this data comes from?
3. **Do we wire it this round?**

## Summary table

| Source | Contains | History | Cost | Research use | US person can trade there | Wired this round |
|---|---|---|---|---|---|---|
| OptionMetrics IvyDB US (via WRDS) | US-listed equity/index option EOD prices, IV, greeks, vol-surface, standardized options, underlying prices | 1996 → present, daily | $0 to us (Duke's institutional licence, already provisioned, D-142) | Yes — academic research/teaching only | N/A — not a trading venue; the *licence* forbids using it to trade real money regardless | **Yes** — `districts/d2/optionmetrics.py` |
| Deribit public API | BTC/ETH option instruments (live + expired), trade history, order-book summaries, DVOL (implied-vol index), realized/historical volatility | Options since ~2016; DVOL index history since 2021-04-01 | $0, no auth | Yes — public market data | **No** — Deribit's Restricted Jurisdictions policy names the United States; a US person's account there is subject to closure | **Yes** — `options_lab/data/deribit_history.py` (research only; the client is structurally read-only, matching `options_lab/deribit.py`) |
| CBOE free index levels (VIX, VIX9D, VVIX, SKEW) | Daily OHLC index levels, not option chains | VIX 1990 → present; VVIX/SKEW shorter, CBOE's own history pages state start dates per series | $0 | Yes — public index data | N/A — an index is not directly tradable; VIX *derivatives* trade on CBOE itself (a US venue, but not this project's `District` today) | **No** — inventoried, not wired (see below) |
| London Strategic Edge (LSE) | Free 133-billion-tick archive; includes US-options prints with IV/greeks per SPEC §14 v1.6 (D-129) | 2014 → present (per D-129) | $0 | Adopted in principle (D-129), gated on Lane C11 (delisted-ticker check, venue attribution, allowance size) | N/A — a data archive, not a venue | **No** — D-129 already scoped this; out of this track's charter, not re-litigated here |

## OptionMetrics IvyDB US, via WRDS

**What it is, plainly.** The same WRDS/Duke academic library card that already gets District 2 its
CRSP equity prices (D-142) also includes OptionMetrics — the standard research-grade US options
database. It has end-of-day prices for every listed US equity and index option since 1996, plus
OptionMetrics' own calculated implied volatility and Greeks (delta/gamma/vega/theta), a
"volatility surface" table (IV interpolated onto a fixed grid of deltas and days-to-expiry, useful
for comparing smiles across names and dates without re-fitting), a "standardized options" table
(the same idea at fixed constant maturities), and the underlying's own daily prices.
`tools/check_wrds_access.py` already confirmed on 2026-09-12 that the account can see the
`optionm` library (`docs/wrds.md`'s "Present" list). **Nothing has been pulled from it yet** — this
track builds the loader; a real query still needs to run on the home node with WRDS credentials
this container does not have.

**Cost.** $0 marginal cost — it rides the same Duke subscription already paying for CRSP.

**Licence, honestly.** Identical terms to CRSP (D-142): academic research and teaching only, no
commercial use, no redistribution outside the account holder, and — the part that matters most
here — **trading real money on an OptionMetrics-derived signal would breach the licence**, exactly
as it would for a CRSP-derived D2 signal. This is not a "US person" question the way Deribit's is;
it is a "what is this data allowed to be used for" question, and the answer is research only,
regardless of citizenship or account. No OptionMetrics row may ever enter the repository, matching
every other WRDS-derived table in this project.

**History depth and size.** 1996 → present, daily, across roughly 10,000+ underlyings (per
OptionMetrics' own published coverage). Nobody should ever pull the whole file: like D2's CRSP
panel (D-152's "alphabetical cap, not a liquidity screen"), this loader queries **named
underlyings only**, on demand — the caller supplies a ticker list and a date range, not "give me
everything." A full-market daily option-chain pull would be many gigabytes per year; a handful of
underlyings over a multi-year window is not, and is what the 5 GB cache cap (below) is sized for.

**The holdout is refused at the source**, reusing the exact same boundary object
(`districts.d2.wrds_source.D2_HOLDOUT`, RULES §1: 2024-07-01 → 2026-06-30) that CRSP reads are
checked against — the licence and the pre-registration discipline are shared, so the guard is
shared rather than re-implemented with a chance to drift.

**Table names, honestly flagged.** This worker session has no WRDS credentials (Round 20's charter
is explicit: "build against fixtures"). The SQL below targets OptionMetrics' standard, widely
published WRDS table names — `optionm.opprcd<year>` (option prices/IV/greeks), `optionm.secprd<year>`
(underlying prices), `optionm.secnmd` (ticker → `secid` mapping), `optionm.vsurfd<year>` (volatility
surface), `optionm.stdopd<year>` (standardized options) — the same names used across published
academic work with this vendor. **They have not been verified against this account with a live
probe**, unlike CRSP's `crsp.dsf`/`crsp.dsenames` (verified 2026-09-12, `docs/wrds.md`). The
decision file (`docs/decisions-inbox/w16.md`) proposes the exact read-only runner action the
integrator should add to check them before the first real pull.

## Deribit public API — options history and DVOL

**What it is.** `options_lab/deribit.py` already reads Deribit's live order book for the daily
vol-surface refit (SPEC §14 Phase 8). This track adds the *history* half: `get_instruments` with
`expired=true` (every option Deribit has ever listed, not just what is live today),
`get_last_trades_by_currency_and_time` (paginated trade-by-trade history — price, amount, side,
timestamp, per instrument or per currency+kind), and `get_historical_volatility` plus the DVOL
index (Deribit's own 30-day implied-vol index, published as an index-price time series; the
`deribit_volatility_index` data stream has existed since 2021-04-01). All of it is public,
unauthenticated, and free — no account needed to read it.

**Can we trade there?** No, and this matters enough to say plainly: **Deribit's Restricted
Jurisdictions policy names the United States.** A US person's Deribit account is subject to
termination under Deribit's own terms. (As of a 2026-05-29 CFTC-supervised arrangement, US clients
can reach Deribit's order books through Coinbase Financial Markets as an intermediary — but that is
a different, regulated pathway this project has not adopted and is not in scope here.) So: **this
data is research-only for us.** Nothing in this track's code can place an order — the reader mirrors
`options_lab/deribit.py`'s GET-only client exactly, with no method capable of writing anything to
Deribit, the same structural guarantee that module already documents and tests
(`test_get_only_two_methods_exist_and_neither_can_write`).

**Licence.** Deribit's public market-data API carries no academic licence to honour, but also no
explicit redistribution grant — treated the same conservative way every other feed in this project
is: cached locally for our own research, never republished.

**History depth.** Deribit has listed options since roughly 2016; the DVOL index specifically has
a documented data stream since 2021-04-01. Trade-level history for the full instrument universe is
large (thousands of expired instruments); this loader pulls it per named instrument/currency/window
on demand, capped the same way as OptionMetrics.

**Rate limits.** Deribit's unauthenticated tier allows roughly 10 requests/second per source IP;
this loader paces well under that (mirroring `options_lab/config.py`'s existing conservative
`min_request_interval` pattern) and retries 429/5xx with backoff, never 400 — the same policy
`options_lab/deribit.py` already implements and this module reuses via
`options_lab.deribit.DeribitClient`.

## CBOE free index data (VIX, VIX9D, VVIX, SKEW) — inventoried, not wired

CBOE publishes daily OHLC levels for its volatility indices for free directly from cboe.com (VIX
back to 1990; VVIX and SKEW with their own, shorter published histories) — index *levels* only,
not the underlying option chains that produce them (VIX options/futures history is not free). This
is genuinely useful context data (a market-wide vol regime signal to sit beside the Deribit-specific
crypto vol surface), but it is not named in this track's build list and nothing about DVOL or
OptionMetrics depends on it, so **it is inventoried here and not wired this round** — a reasonable
follow-up for whichever track next needs a market-wide vol regime feature.

## What was checked and not adopted

**London Strategic Edge (LSE)** was already reviewed and adopted-in-principle for exactly this
purpose (D-129, 2026-09-06): a free tick archive that includes US-options prints with IV and
greeks, gated on Lane C11 (a delisted-ticker check, venue attribution, and an allowance-size
decision) that this track's charter does not ask it to clear. Re-litigating that gate is out of
scope here; this document just cross-references it so a future reader does not think OptionMetrics
and Deribit are the only options data anyone looked at.

**Bloomberg, ORATS, and other paid vendors** were not evaluated — nothing in Round 20's charter or
the operator's instruction asked for a paid source, and $0 academic + $0 public data already covers
the two named research surfaces (US-listed options and Deribit crypto options).

## Sources checked

- [OptionMetrics — WRDS, University of Pennsylvania](https://wrds-www.wharton.upenn.edu/pages/about/data-vendors/optionmetrics/) — coverage (1996+), academic licence discount, daily EOD update cadence.
- [OptionMetrics: IvyDB US](https://optionmetrics.com/united-states/) and [Historical Options Data Products](https://optionmetrics.com/data-products/) — 10,000+ underlyings, greeks/IV calculation.
- `docs/wrds.md` and `tools/check_wrds_access.py` (this repo) — the account's own confirmed library list, including `optionm`, and the CRSP verification precedent this loader follows.
- [Deribit Restricted Jurisdictions](https://support.deribit.com/hc/en-us/articles/25944487427741-Restricted-Jurisdictions) and [Deribit Exchange Membership Terms](https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE) (via search index; direct fetch blocked by this container's egress proxy, see note below) — the United States named as restricted; the 2026-05-29 CFTC/Coinbase Financial Markets arrangement as the one compliant US pathway, not used here.
- [DVOL — Deribit Implied Volatility Index](https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index/) and [Deribit statistics: BTC volatility index](https://www.deribit.com/statistics/BTC/volatility-index) — DVOL methodology (EMA of 240 raw points), 2021-04-01 stream start.
- [`public/get_historical_volatility`](https://docs.deribit.com/api-reference/market-data/public-get_historical_volatility) and [`public/get_last_trades_by_currency_and_time`](https://docs.deribit.com/api-reference/market-data/public-get_last_trades_by_currency_and_time) (via search index) — endpoint parameters (currency/kind/start_timestamp/end_timestamp/count) and return shape.
- [Deribit Rate Limits](https://support.deribit.com/hc/en-us/articles/25944617523357-Rate-Limits) (via search index) — public/unauthenticated tier ≈ 10 req/s per IP.
- [Cboe: Historical Data for VIX and Other Volatility Indexes](https://www.cboe.com/tradable-products/vix/vix-historical-data) and [CBOE Volatility Index: VIXCLS — FRED](https://fred.stlouisfed.org/series/VIXCLS) (via search index) — free daily VIX 1990→present; VVIX/SKEW as separate free series with their own shorter histories.

**Note on sourcing.** This container's network egress proxy blocks direct fetches to
`support.deribit.com`, `docs.deribit.com`, and `www.cboe.com` — the citations above for those three
domains come from the search index's cached summaries rather than a direct page fetch. Nothing
above is load-bearing for the code (the loader's holdout/licence/cap guards do not depend on the
exact wording of Deribit's jurisdiction list), but the integrator or operator should re-verify the
Deribit US-restriction claim directly before this data source is ever used for anything beyond
research, since it is the one fact in this document with real consequences if wrong.
