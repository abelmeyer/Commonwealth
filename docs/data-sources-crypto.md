---
title: "Crypto spot & perpetual data sources — District 1 research (Round 20, D-196)"
date: 2026-09-27
type: analysis
related: [D-006, D-025, D-032, D-034, D-035, D-036, D-144, D-194, RULES §1, RULES §4]
---

# Crypto data sources, in plain words

**What this document answers.** The operator asked to "wire in all crypto / options
data that we can use (for research or trading)". This half is crypto SPOT and
PERPETUALS for District 1 (H1 funding carry, H2 order-flow imbalance, H3 liquidation
reversal, H4 cross-venue lead-lag, H11 passive liquidity provision — RULES §4).
Options data is a separate track (W16, `options_lab/`).

**The one honest caveat that applies to every row below.** This worker session runs
inside a sandboxed container whose network policy denies outbound connections to
every exchange host tried — Kraken, Coinbase, Binance, Bybit, OKX and CoinGecko all
came back `connect_rejected` at the egress gateway (organization policy), not a rate
limit or a bad URL. **Nothing in this document was verified with a live call from
this session.** Facts below are drawn from each venue's own published API reference
(URLs cited per source) plus this project's own prior measurements (D-025, D-032,
D-034–D-036, D-144), which WERE made from the real home node and are the most
trustworthy numbers here. Anything not already measured by this project is marked
**UNVERIFIED THIS SESSION** and should get one smoke call from the home node (or the
integrator's runner) before anyone relies on it operationally.

## What we already know, measured (not guessed)

* **Kraken spot is District 1's venue, for both trading and recording**
  (D-035/D-036, 2026-08-03). The recorder currently records `trades` only, `l2_book`
  paused (D-144, 2026-09-10) — its capped depth-3 stream reconstructs a CROSSED book
  120/120 sampled times, so the *live* feed's book channel is off, not the *history*
  question this document is about.
* **Binance's own API geo-blocks the operator's US IP with HTTP 451** (D-032,
  measured against `fapi.binance.com`). This is a hard fact from our own node, not a
  guess, and it is the main reason Binance is research-only-if-reachable-at-all
  rather than a first choice below.
* **Binance and Bybit are legally research-only for this operator** — neither
  accepts US persons as counterparties (`docs/D-006-venue-analysis.md`), a fact
  distinct from whether their public market-data endpoints happen to be geo-reachable.

## The sources, one by one

### Kraken — spot REST (OHLC, Trades) + downloadable historical archives

* **Contents.** `GET /0/public/OHLC` (1/5/15/30/60/240/1440/etc.-minute candles,
  open/high/low/close/vwap/volume/trade-count) and `GET /0/public/Trades`
  (price/volume/time/side/order-type/trade-id), both public, no key. Kraken also
  publishes downloadable bulk **OHLCVT** and **time-and-sales** archive files
  (multi-year CSV dumps) separately from the live REST API for historical bulk
  pulls; this track wires the REST endpoints (paginated, resumable, rate-limited)
  rather than the bulk archive, because the archive is a periodically-refreshed
  static download with its own licence page to re-check, not a stable API contract.
* **History depth.** OHLC REST: Kraken's own documentation caps each call at
  roughly the most recent ~720 intervals regardless of `since` — a real venue
  limit that paging cannot get around: older 1-minute history comes from the
  Trades channel or the downloadable OHLCVT archive. `fetch_bars` refuses
  (`KrakenOHLCDepthExceeded`) a window older than the endpoint serves, rather
  than caching recent bars and moving the resume cursor past the gap. Trades REST: paginated
  by a nanosecond `since` cursor, no documented depth limit for spot (Kraken has
  offered spot trade history back to the pair's listing date in the past).
* **Cost.** Free, no key, no application required.
* **Licence for research use.** Kraken's API terms permit use of public market
  data; no academic/redistribution carve-out is needed because this is public
  market data, not a licensed research product like WRDS/CRSP.
* **US person can TRADE here?** **Yes** — Kraken is the operator's actual account
  and recording venue (D-036).
* **Size per year, BTC/ETH/SOL, 1-minute OHLCV.** ~525,600 minutes/year × 3 symbols
  × ~9 numeric columns ≈ order of a few tens of MB/year as zstd Parquet (this is an
  estimate from row-count arithmetic, not a measured Parquet file — Parquet's
  columnar zstd compression on mostly-monotonic float columns typically lands
  1–3 bytes/value; UNVERIFIED THIS SESSION as an exact number). Trades are far
  larger and venue-activity-dependent; D-144 measured Kraken's own **recorded**
  trades tape at 4.9 MB for 72 hours across all three symbols, i.e. very roughly
  ~25 MB/year at that same (quiet) activity level — likely an undercount against
  a full historical pull across a multi-year bull/bear cycle.
* **Wire now?** **Yes — done this track.** `districts/d1/kraken_source.py` +
  `kraken_client.py` (bars + trades, paginated, backoff, resumable).

### Coinbase Exchange — public REST (candles, trades)

* **Contents.** `GET /products/{id}/candles` (OHLCV, granularity in seconds) and
  `GET /products/{id}/trades`, both public, no key, on `api.exchange.coinbase.com`.
* **History depth.** Coinbase's candles endpoint returns at most 300 candles per
  call (a real, documented limit), paginated by `start`/`end`; trades paginated by
  cursor headers.
* **Cost.** Free, no key.
* **Licence for research use.** Public market data; Coinbase's API terms permit use
  of public endpoints for this kind of purpose.
* **US person can TRADE here?** **Yes** — `docs/D-006-venue-analysis.md`'s original
  (New-York-era) recommendation, superseded as the ACTIVE venue by Kraken once the
  operator left New York (D-034/D-036), but Coinbase remains lawful and tradeable
  for a US person generally.
* **Size per year, BTC/ETH/SOL.** Same order of magnitude as Kraken's — a 1-minute
  candle panel is a few tens of MB/year per symbol at most; UNVERIFIED THIS SESSION.
* **Wire now?** **Not this track.** Kraken already covers the "one US-tradable
  venue" requirement for spot bars/trades, and D-006's own governing rule is to
  calibrate the cost model on the venue actually traded (Kraken) rather than split
  effort across two spot venues with no research question this round asks for that.
  A Coinbase adapter would be a small, mechanical follow-up if H4 (cross-venue
  lead-lag) needs a second US-tradable venue rather than a research-only tap —
  flagged, not built.

### Binance public data archive (`data.binance.vision`) + `api.binance.com` / `fapi.binance.com`

* **Contents.** `data.binance.vision` is a static file archive (S3-style bucket UI)
  of daily/monthly zipped CSVs: spot klines, USD-M futures klines, `aggTrades`, and
  USD-M funding-rate history, going back to each symbol's listing. The live REST
  mirrors (`api.binance.com`, `fapi.binance.com`) serve the same shapes for recent
  windows.
* **History depth.** Among the deepest available anywhere for BTC/ETH — years of
  minute klines and full aggregated-trade history per symbol.
* **Cost.** Free, no key, for both the archive and the public REST.
* **Licence for research use.** Binance's terms permit use of public market data;
  the archive itself is explicitly published for this kind of use.
* **US person can TRADE here?** **No** — `docs/D-006-venue-analysis.md`: Binance's
  global entity restricts US persons; **research/data only, never a trading
  venue**, exactly the charter's own framing.
* **Reachability from the operator's home node.** **Already measured NOT reachable**
  — D-032 found `fapi.binance.com` returns HTTP 451 from the operator's US IP.
  Whether `data.binance.vision` specifically (a different subdomain, served as
  static files rather than through the same API gateway) is also blocked is
  **UNVERIFIED THIS SESSION** — plausible either way, and worth exactly one
  `curl -I` from the home node before anyone plans around it.
* **Size per year, BTC/ETH/SOL.** Binance's own archive pages list daily/monthly
  file sizes; UNVERIFIED THIS SESSION (not fetched), but 1-minute klines run the
  same small-tens-of-MB/year order as Kraken/Coinbase, while `aggTrades` for a
  liquid symbol is materially larger (BTC likely low-hundreds-of-MB/year).
* **Wire now?** **No.** Given D-032's own prior measurement, betting build effort on
  a host already known to 451 US IPs is the wrong order of operations — verify
  reachability first (one `curl`), then wire it as a second venue for H4's
  cross-venue question if it clears. Documented here, not built.

### Bybit — public REST history (linear perpetual funding, klines)

* **Contents.** `GET /v5/market/funding/history` (perpetual funding-rate
  settlements, `category=linear`), `GET /v5/market/kline` (OHLCV), both public,
  no key, on `api.bybit.com`.
* **History depth.** Funding history: paginated backward from an `endTime`, up to
  200 rows/page; Bybit has offered this endpoint's history back to each linear
  perpetual's own funding-mechanism launch.
* **Cost.** Free, no key.
* **Licence for research use.** Public market data under Bybit's API terms.
* **US person can TRADE here?** **No** — D-006: Bybit lists the US among 14 fully
  restricted jurisdictions. **Research only**, same posture as Binance.
* **Reachability from the operator's home node.** **UNVERIFIED THIS SESSION** —
  this session could not reach `api.bybit.com` (organization network policy, not
  evidence about the real host), and unlike Binance there is no prior D-0xx
  measurement either way. This is the single most important thing for the
  integrator to check before anything here runs on a schedule.
* **Size per year, BTC/ETH/SOL, funding history.** Funding settles every 8 hours on
  most linear perpetuals — 3 rows/day/symbol × 365 × 3 symbols ≈ 3,300 rows/year
  total, trivially small (kilobytes) regardless of format.
* **Wire now?** **Yes, code-complete this track, reachability pending.**
  `districts/d1/funding_source.py` (`BybitFundingClient` + `fetch_funding`) is built
  and unit-tested against fixtures. **Do not schedule it to run anywhere until one
  smoke call from the home node confirms `api.bybit.com` is reachable** — the
  charter's own instruction ("small live smoke calls to public endpoints are fine")
  could not be exercised from this sandboxed container.

### OKX — public REST history

* **Contents.** `GET /api/v5/public/funding-rate-history`, `GET /api/v5/market/history-candles`,
  both public, no key, on `www.okx.com`.
* **History depth.** Similar shape to Bybit's; funding history paginated
  backward, klines with a documented per-call row cap.
* **Cost.** Free, no key.
* **Licence for research use.** Public market data under OKX's API terms.
* **US person can TRADE here?** **UNVERIFIED THIS SESSION** — not analyzed in
  `docs/D-006-venue-analysis.md` at all (that document screened Binance/Bybit/
  Kraken/Coinbase/Kalshi only). OKX has historically restricted US persons from
  its main international entity; treat as research-only until confirmed otherwise.
* **Reachability from the home node.** **UNVERIFIED THIS SESSION.**
* **Wire now?** **No.** Bybit already gives H1 a second (research-only) funding
  venue beyond what Kraken can offer (Kraken spot has no perpetual product at
  all); adding OKX today would be a second venue answering the same question
  Bybit already answers, with a US-tradability status this track never
  confirmed. Worth revisiting only if Bybit turns out unreachable.

### CoinGecko / CryptoCompare — free-tier aggregator APIs

* **Contents.** Both offer free-tier REST endpoints for daily/hourly historical
  price series aggregated across exchanges (not raw single-venue OHLCV/trades).
* **History depth.** CoinGecko's free tier is documented as **daily granularity
  only beyond a short recent window** for historical market-chart data — useful
  for a sanity cross-check, not for anything District 1's minute-level hypotheses
  (H1–H4, H11) need. CryptoCompare's free tier is similarly rate- and
  depth-limited relative to a direct exchange feed.
* **Cost.** Free tier available; paid tiers exist for higher resolution/rate
  limits.
* **Licence for research use.** Both permit free-tier research use under their
  respective API terms (attribution requirements vary; re-check before any
  publication that reproduces their numbers).
* **US person can TRADE here?** N/A — neither is an exchange; aggregators only.
* **Size per year.** Trivial (daily granularity, a handful of symbols).
* **Wire now?** **No.** Aggregated daily data is strictly worse, for this
  project's purposes, than the same period pulled directly from the venue we
  actually trade (Kraken) — it adds a second, coarser, less-attributable copy of
  data we can already get better. Not worth the build.

### London Strategic Edge (LSE) — 1-second candles + raw tick tape, via the `lse-data` SDK

* **Contents.** 1-second (through 1-month) candles and a raw top-of-book tick
  tape for 58 crypto instruments, via the vendor's own SDK (`lse-data`,
  imported as `lse`), key-authenticated (D-134's probe key already works).
  Wired this track: `districts/d1/lse_source.py` (bars + optional ticks),
  `districts/d1/lse_client.py` (the retry/backoff wrapper).
* **History depth.** Documented back to 2017-08-17 for crypto; whether
  1-second candles actually reach that far back or only a trailing window is
  **UNVERIFIED THIS SESSION** (the site's own backtester page hints
  "intraday resolutions from 1 minute" — docs/lse-site-map-2026-09-07.md).
* **Cost.** Free tier, one key shared across REST + WebSocket + exports;
  allowance size UNVERIFIED (D-134).
* **Licence for research use.** Own research, trading and model training,
  commercial use included; **no redistribution** — no LSE row anywhere in
  this repo, loaders write through the cache only (docs/lse-site-map-
  2026-09-07.md, "Licence, allowance, fragility").
* **US person can TRADE here?** N/A — LSE is a data vendor, not an exchange.
* **Venue attribution.** **FAIL** (D-134): LSE's crypto catalog carries no
  exchange field. Every row this track writes carries `venue="lse"`, never
  `"kraken"`; `tools/lse_venue_check.py` (C23) is the one thing that can
  change that determination, per-symbol per-day, and only after a MATCH.
* **Reachability from the home node.** UNVERIFIED THIS SESSION for the
  `candles()`/`history()` call shape this track assumes (see
  `lse_source.py`'s module docstring); the probe key itself already answers
  other SDK calls successfully (D-134), so basic reachability is not in
  doubt — only this exact call's keyword contract is.
* **Size, measured.** ~1.85 GB/symbol-year of 1-second bars (zstd Parquet,
  measured against a synthetic fixture; see D-209). The full BTC+ETH+SOL
  2017→2026 history does not fit the research cache's 5 GB/source cap by
  roughly 9x — pull a bounded window, not "all of it". See D-209 and
  `docs/runbook.md`'s "London Strategic Edge's 1-second crypto candles"
  section for the exact numbers and the smoke-test block.
* **Wire now?** **Yes, code done — verify the SDK call shape first** (the
  smoke test in `docs/runbook.md`), then run C23 before treating any of it
  as Kraken-equivalent.

### WRDS — does Duke's package carry a crypto library?

**Short answer: unknown, and cheap to find out.** `tools/check_wrds_access.py`
(D-142, run 2026-09-12) already connected as the operator's Duke account and
listed **334 libraries visible**, writing the full inventory to
`data/wrds/inventory.txt` (gitignored, home-node only — this worker never had
access to that file or to WRDS credentials). The script's own `WANTED` dict only
checks for the nine libraries District 2/Options Lab need (`crsp`, `comp`, `ibes`,
`ff`, `tfn`, `wrdssec`, `taqmsec`, `optionm`, `trace`) plus `audit` — it was never
asked about crypto, because no track needed that answer before now.

**How the integrator checks it, without editing anything:**

```
grep -iE 'crypto|coin|digital.?asset|blockchain|kaiko|tick.?hist' data/wrds/inventory.txt
```

run on the home node against the file the 2026-09-12 probe already wrote. If that
file is stale or missing, the equivalent one-shot, read-only, no-query check
(lists library names only — never touches a data row, never can touch the D1
holdout because D1 research has no fixed calendar holdout the way D2 does) is:

```
python3 -c "from districts.d2.universe_loader import username_from_env_file as u; import wrds; db = wrds.Connection(wrds_username=u()); libs = sorted(db.list_libraries()); print([l for l in libs if any(k in l.lower() for k in ('crypto','coin','digital','blockchain','kaiko'))]); db.close()"
```

(This is a proposal for the integrator to run, per the charter — this track does
not edit `tools/check_wrds_access.py` or `ops/home-gate.sh`, and never had WRDS
credentials to run it itself.) If something crypto-shaped turns up, it is a
strong candidate: WRDS-licensed data comes with survivorship-safe history and a
clean academic licence already proven out for District 2 (`docs/wrds.md`,
D-142) — the same value proposition, for a different asset class. If nothing
turns up, that is itself the answer, and the REST sources above stand as-is.

## Summary table

| Source | Research | Trading (US person) | Reachable from home node | Wired this track |
|---|---|---|---|---|
| Kraken (spot REST) | Yes | **Yes** (D-036) | Yes (D-035/036, in production) | **Yes** |
| Coinbase Exchange (spot REST) | Yes | Yes | UNVERIFIED THIS SESSION | No (flagged as easy follow-up) |
| Binance (`data.binance.vision` + REST) | Yes | No (D-006) | **No** — measured 451 (D-032) | No |
| Bybit (funding + klines REST) | Yes | No (D-006) | UNVERIFIED THIS SESSION | **Yes, code done — verify reachability first** |
| OKX (funding + klines REST) | Yes | UNVERIFIED THIS SESSION | UNVERIFIED THIS SESSION | No |
| London Strategic Edge (1s candles + ticks, SDK) | Yes (unattributed until C23 MATCH) | N/A — data vendor | Yes, key already works (D-134); exact call shape UNVERIFIED | **Yes, code done — verify call shape, then run C23** |
| CoinGecko / CryptoCompare | Yes (coarse) | N/A | UNVERIFIED THIS SESSION | No |
| WRDS crypto library | Unknown — check `data/wrds/inventory.txt` | N/A (WRDS is research-only, D-142) | N/A | No (nothing to wire until the check answers) |

## What the integrator must verify before anything here runs unattended

1. **One smoke call to `api.bybit.com`** from the home node (or its runner) —
   the funding-history client is built and tested against fixtures but never
   touched a real socket.
2. **The WRDS crypto-library grep above**, cheap and already-available data.
3. Optionally, `data.binance.vision` reachability specifically (separate from
   `fapi.binance.com`, already known blocked) if H4's cross-venue question ever
   wants Binance breadth despite D-006's research-only posture.
