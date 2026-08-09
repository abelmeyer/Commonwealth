---
title: MiroFish — the D3 pre-registered forecasting harness
date: 2026-08-09
status: build-only
spec: ["SPEC §4 (District 3)", "SPEC §10 (Mentors / MiroFish)", "RULES §4 (H8)"]
track: AJ
---

# MiroFish

**Plain-English version.** Kalshi runs markets on economic questions — "will CPI
come in above 3.2%?" — and a price of 41c means the market thinks there is
roughly a 41% chance. MiroFish is an LLM that guesses those probabilities. The
only interesting question about it is whether its guesses are *better* than two
things that cost nothing: **the market's own price**, and **the base rate** (how
often this kind of thing has happened historically). This package writes each
guess down before the answer is known, and later grades it against both.

The obvious way to cheat is to write the guess down afterwards. That is what
this package is built to make impossible.

## The invariant

> A forecast recorded after its event resolved, or edited after registration,
> must be **impossible** — not discouraged.

Four mechanisms, each doing a job the others cannot:

| Mechanism | Stops |
|---|---|
| `O_APPEND` on the only write path | a write landing anywhere but the end of the file |
| SHA-256 hash chain, verified on open and before every append | an out-of-band edit being *deniable* |
| Non-decreasing recording clock | an entry being **backdated** into a gap |
| Resolution-before-forecast check | a forecast for an event already settled on the record |

There is no `update`, `amend`, `correct` or `delete` method anywhere in the
package, and `tests/mirofish/test_append_only.py` walks the public API looking
for one — so adding it is a red test rather than a diff someone waves through.

**The window the refusal cannot cover**, and what happens instead: between the
venue settling an event and our poller recording it, the record does not yet
know the event is over, so a forecast in that window cannot be refused at write
time. It is caught when the resolution lands — its id is written onto the
resolution entry as **late**, permanently. Nothing is deleted; the scorecard
excludes late forecasts and states how many it excluded.

## Reading the scorecard

Beating neither benchmark is the **null hypothesis** and the default verdict. A
benchmark counts as beaten only when all of these hold:

- the mean advantage is positive on **both** Brier and log loss (a Brier edge
  that log loss contradicts is an artifact of how confidence was spread, not
  knowledge);
- the seeded bootstrap interval on the paired difference clears zero;
- at least 30 **distinct events** have resolved — not 30 forecasts. Several D3
  contracts settle off one CPI print, so forecast count overstates the evidence.

`underpowered` is reported separately from the verdict, because "no evidence of
skill" and "evidence of no skill" are both `BEATS_NEITHER` and are not the same
sentence.

The four verdicts, and what each would actually mean:

| Verdict | Reading |
|---|---|
| `BEATS_NEITHER` | the null. Also the answer while the record is young. |
| `BEATS_BASE_RATE_ONLY` | **the expected outcome.** Knows something about the world; nothing the market has not priced. A real, publishable result — and not a tradeable one. |
| `BEATS_MARKET_ONLY` | odd shape; worth investigating before believing. |
| `BEATS_BOTH` | the only reading implying edge — and still before fees. Nothing here nets a spread. |

No verdict in this package authorises a position. MiroFish graduates like any
tribute, through the gauntlet (SPEC §8), or not at all.

## Boundaries

- **Economic/financial contracts only** (SPEC §4 — no sports). Enforced three
  ways: `Category` has no sports member, the series must appear in the
  recorder's own `config/d3_universe.yaml` allowlist, and a sports-vocabulary
  denylist backstops both. A missing config refuses everything.
- **Reads the archive; never polls.** `cornucopia/kalshi/` records the books;
  `mirofish/seam.py` reads what it wrote, point-in-time on `known_ts`. This
  package does not import or modify anything under `cornucopia/kalshi/`.
- **Fake clients only.** No network code, no endpoint config, no key handling —
  a test asserts the package contains none. Wiring a real cheap-tier endpoint
  (SPEC §17) belongs to whichever track owns that infrastructure.
- **Zero capital.** Nothing here reaches orders, allocations or risk config.

## Usage

```python
from mirofish import (
    BaseRate, Category, ContractRef, ForecastRecord, MiroFishRun,
    Outcome, ScriptedMiroFishClient, load_recorded_book, score_record,
)

record = ForecastRecord("data/mirofish/forecasts.jsonl")
book = load_recorded_book("data/exports/kalshi_book.parquet")

contract = ContractRef(
    "KXCPIYOY-26AUG-T3.2",
    "Will CPI year-over-year print above 3.2% for August 2026?",
    Category.INFLATION,
)
base = BaseRate(0.41, source="FRED CPIAUCSL",
                method="frequency of prints above threshold, 2015-2025")

run = MiroFishRun(record, client, book, trial_registrar=registrar)
run.forecast(contract, base, context=untrusted_discourse_snippets)

# ... after the event settles, from the venue's resolution feed:
record.resolve(contract.event_ticker, Outcome.YES, resolved_at=venue_settlement_ts)

print(score_record(record).to_markdown())
```

The `trial_registrar` is an injected callable returning an MLflow run id
(RULES §2 — mentor submissions are trial-counted). It is injected rather than
imported so this package never depends on MLflow being up; when it is wired and
fails, **nothing is registered** — a submission missing from the multiple-testing
denominator is a submission that did not happen. When it is absent, the gap is
recorded on the entry and flagged in the scorecard rather than hidden.

## Module map

| Module | Job |
|---|---|
| `contracts.py` | frozen value types; the SPEC §4 economic-only door |
| `record.py` | the append-only, hash-chained, clock-monotone record |
| `seam.py` | recorded Kalshi book → point-in-time market probability |
| `scoring.py` | Brier, log loss, skill, paired bootstrap, calibration |
| `report.py` | the scorecard and its four verdicts |
| `llm.py` | the `complete(prompt) -> str` protocol, fakes, fail-closed parser |
| `runner.py` | one bounded run: quote → ask → pre-register, or nothing |
| `errors.py` | every refusal, with its reason |
