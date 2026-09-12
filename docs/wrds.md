---
title: "WRDS / CRSP — District 2's research data (D-142)"
date: 2026-09-10
type: runbook + reference
related: [D-007, D-063, D-135, D-142, RULES §1, RULES §4, SPEC §4, SPEC §5, docs/district-focus-2026-09-06.md]
---

# WRDS, in plain words

**What it is.** Wharton Research Data Services is the library counter for financial datasets that
universities license together. Duke pays; a Duke account (yours was approved 2026-09-10) logs in and
queries the datasets Duke's package includes — 55 of them per the library page. It is the standard
research desk for equities in academia and at most quant funds' research groups.

**Why it matters to us.** Every free equity price source we tried failed the survivorship test
(D-134: bankrupt companies vanish from the history, so backtests never hold a loser to zero). CRSP,
WRDS's flagship, keeps every NYSE/AMEX/Nasdaq security since 1926 **with delisting returns** — the
loss on the day a company is removed. That is the one hard requirement District 2 has (D-007), and
here it costs $0.

**The licence, honestly (this is the important part).** Academic research and teaching only. No
commercial use, no redistribution, no sharing outside the account holder. Concretely for us:

- D2 is **paper-only in v1** (SPEC §4). CRSP feeds backtests, the gauntlet and the write-up. ✔
- **No CRSP row ever enters the repository.** Frames live in `data/` (gitignored) or in memory. ✔
- Trading real money on a CRSP-derived signal would breach the licence. If a D2 tribute ever
  graduates to live, it needs a commercial data source first (EODHD, D-007) — and that day is far.
- Whether *backtesting* here counts as "research" is your institution's reading. Our position, on
  the record: the project publishes its results (RULES §7, Amendment 2: public repo), takes no fee,
  and manages no outside money. Keep it that way and it is research.

## What WRDS has, and what each piece does for the slate

The check script (below) tells you which of these Duke actually licenses. Until it runs, this
column is *expected*, not known.

| library | what it is | who uses it here | two-timestamp rule (SPEC §5) |
|---|---|---|---|
| **crsp** (`dsf`, `dsenames`, `dsedelist`, `msf`) | daily/monthly prices, volume, total returns, share codes, **delisting returns** | every D2 backtest; H5 residual momentum, H7 volume-conditioned reversal | `event_ts` = session close; `known_ts` = close + publication lag (next morning) |
| **comp** (Compustat `funda`, `fundq`) | audited fundamentals, quarterly and annual | H6 PEAD (earnings + liquidity), cross-check of our EDGAR PIT loader | `known_ts` = `rdq` (report date), **never** `datadate` (the fiscal period end — using it is lookahead) |
| **ibes** | analyst estimates and actuals with announcement dates | H6 (the surprise itself) | `known_ts` = `anndats` / `actdats` |
| **ff** | Fama–French factor returns, risk-free rate | H5 (neutralise the momentum factor) | monthly/daily; known after month/day end |
| **tfn** / **wrdssec** | Thomson 13F holdings; SEC filing index | H9 (13F cloning of Situational Awareness LP) | `known_ts` = the **filing date** `fdate`, never the quarter end `rdate` — H9's whole question is the post-filing drift |
| **taqmsec** (if licensed) | NYSE TAQ millisecond trades & quotes | microstructure research only; D2 never trades live in v1 | tick timestamps are `event_ts`; receipt is exchange time + feed lag |
| **optionm** (if licensed) | OptionMetrics IvyDB: option prices, implied vols, greeks | Options Lab (SPEC §14) research surface — replaces the LSE prints idea if present | daily close |
| trace, audit, boardex, … | bonds, audit analytics, governance | reference only | — |

Two things WRDS does **not** do: live or intraday-today data (CRSP updates quarterly/annually —
fine for backtests, useless for trading), and anything outside the licence.

## What we can do with it, in order

1. **Run `tools/check_wrds_access.py`** (block below) — the inventory decides the rest.
   *Done 2026-09-12 on the home node:* `WRDS: connected`, 334 libraries visible. Present: `crsp`,
   `comp`, `ibes`, `ff`, `tfn`, `wrdssec`, `taqmsec`, `optionm`, `trace`. Absent: `audit`. Read probe
   `crsp.dsf` on 2023-01-03 → 9,493 rows. **Verdict: READY FOR D2 RESEARCH.** So every dataset the
   slate's hypotheses need is licensed — including intraday TAQ and OptionMetrics, which were the
   two in doubt — and nothing on the D2 path needs to be bought.
2. **Point District 2 at CRSP.** `districts/d2/wrds_source.py` implements the `EquityDataSource`
   seam D-007 left open: `listings()` from `crsp.dsenames` (common shares, three major exchanges,
   survivorship-safe intervals), `daily_bars()` from `crsp.dsf` in the D2 bar schema, `delistings()`
   from `crsp.dsedelist`. `D2District(source=WRDSEquityDataSource.connect())` is the one-line swap.
3. **The holdout is refused at the source.** RULES §1 fixes D2's holdout at 2024-07-01 → 2026-06-30
   for every tribute. Any read whose window touches it raises `HoldoutReachError` *before SQL is
   sent* — in a notebook, in a script, anywhere. The only way past is a named flag with a written
   reason, reserved for the Gamemakers' final judgment.
4. **Replace the placeholder universe.** `config/d2_universe.yaml` is an illustrative fixture;
   the real membership table comes from `listings()` and is written to `data/` by a loader, not
   committed.
5. **Then the slate, as pre-registered:** H5, H6, H7, H9 run through the same Arena, gauntlet and
   trial counter as everything else. Open Source Asset Pricing (Chen–Zimmermann) is the free
   baseline library for factor sanity checks.

## Setting it up (home node)

WRDS logs you in with your username and password plus Duo two-factor. The password is stored once
in `~/.pgpass` (the client's own convention, outside the repo); the repo holds only the username.

**Block 1 — get the code, install the client, record the username.** Run on the **home node**.
Replace `YOUR_WRDS_USERNAME` before running. Expected output ends with `WRDS_USERNAME=…` echoed
back. The `git pull --ff-only` is not optional and is not the same as `git checkout`: checking out
a branch that already exists locally leaves it at whatever commit it had, which on 2026-09-10 made
this file appear not to exist. If `pip install` fails on `psycopg2`, run
`pip install psycopg2-binary` and re-run the block.

```
cd ~/Commonwealth && git fetch origin && git checkout main && git pull --ff-only && source .venv/bin/activate && pip install -q -r requirements-wrds.txt && grep -q '^WRDS_USERNAME=' .env || echo 'WRDS_USERNAME=YOUR_WRDS_USERNAME' >> .env; grep '^WRDS_USERNAME=' .env
```

**Block 2 — first login, write ~/.pgpass, run the preflight.** Run on the **home node**. The first
line asks for your WRDS password once (it is written to `~/.pgpass`, never to the repo); a Duo push
may arrive on your phone. Expected output: `WRDS: connected`, a line per library, `read probe:
crsp.dsf rows on 2023-01-03 = <a number in the thousands>`, and `verdict: READY FOR D2 RESEARCH`.
Paste back everything from `libraries visible:` to `verdict:`. If it ends `LOGIN FAILED`, the
account is not active yet — wait for WRDS's welcome e-mail and re-run.

```
cd ~/Commonwealth && source .venv/bin/activate && python -c "import wrds; wrds.Connection(wrds_username='$(grep '^WRDS_USERNAME=' .env | cut -d= -f2)').create_pgpass_file()" && python tools/check_wrds_access.py
```

## Glossary

- **CRSP** — Center for Research in Security Prices; the survivorship-free US equity price history.
- **permno** — CRSP's permanent security id; tickers get reused, permnos do not.
- **delisting return (`dlret`)** — the return on the day a security leaves the exchange; the
  bankruptcy loss free sources silently drop.
- **`prc` < 0** — CRSP's way of saying "no trade that day; this is the bid/ask midpoint" — the sign
  is dropped, the level kept (`wrds_source.py`).
- **`rdq`** — Compustat's report date, the day fundamentals became public — the only honest `known_ts`.
