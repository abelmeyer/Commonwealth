---
title: Stress scenario parameters
date: 2026-08-09
status: active
related: [SPEC-11, D-028, D-029]
tags: [stress, allocator, cvar]
---

# Stress scenarios — every parameter, and why it is that number

The scenarios in `stress/scenarios.py` are the synthetic paths the Phase 7
mean-CVaR allocator (SPEC §11, D-029) is stress-tested against. This file is
the statement of what they assume. `StressSpec.describe()` prints the same
parameters at runtime; if the two ever disagree, the code is right and this
file is stale — `tests/stress/test_scenarios.py` fails when a registered
scenario is missing here, which is the tripwire.

## What these numbers are, and are not

They are **assumptions**, chosen to be round, conservative, and arguable. They
are not estimates. Nothing here is fitted to recorded data, no scenario may be
described as "what the market does", and no CVaR computed on them may be
reported as a probability of anything. They are the answer to *"if the world
behaved like this, would the allocation survive?"* — and the world behaving
like this is a premise, not a forecast.

Calibrating any of them against recorded data would be a genuine improvement
and is explicitly **not** done here: it would be a measurement, it would touch
the pre-registered cost/risk assumptions in RULES §3, and it is therefore a
dated amendment plus a calibration job, not an edit to a parameter literal.

D-028(c) contemplates Kronos-generated synthetic K-lines for this same purpose.
That path is gated and is not this package. Everything here is parametric: a
human can read the parameter that made a path scary.

## The model, in one block

Per asset `i`, per step of length `Δt = 1/steps_per_year`:

```
r[i,t] = (μ[i] − ½σ[i,s]²)Δt          drift, Itô-corrected at the regime's vol
       + σ[i,s]·√Δt·z[i,t]            diffusion, correlated across assets
       + Σ_{n≤N[i,t]} Y[i,n]          idiosyncratic jumps,  Y ~ N(m, δ²)
       + β[i]·Σ_{n≤M[t]} W[n]         the market-wide jump,  W ~ N(m_sys, δ_sys²)
```

`s = s[t]` is a market-wide vol regime following a continuous-time Markov chain
specified by mean holding times. `N` and `M` are Poisson with regime-scaled
intensities. Funding, where present, is a separate mean-reverting rate whose
long-run level is regime-dependent.

Units are annualized throughout. `μ` is the **arithmetic** drift of the price:
`E[S_T] = S_0·exp(μT)` before jumps. The log-return mean is therefore lower by
`½σ²` — the ordinary GBM median/mean gap, not an error. With
`compensate_jumps=False` (the default, and what every scenario here uses) the
jump component shifts the drift further, by `λ(E[e^Y]−1)` per year. Jumps are
*supposed* to hurt; the compensated variant exists for isolating tail shape
from mean shift, and is a knob, not a scenario.

## The universe

BTC-USD, ETH-USD, SOL-USD — the three symbols the recorder actually records
(`config/d1_universe.yaml`, Kraken spot, D-036), so a stress scenario and a
live book name the same assets.

| parameter | BTC-USD | ETH-USD | SOL-USD | why |
|---|---|---|---|---|
| base vol `σ` (annualized) | 0.55 | 0.70 | 0.95 | round numbers at the conservative end of what crypto majors have realized over multi-year windows; SOL is the high-beta name |
| systemic-jump loading `β` | 1.00 | 1.15 | 1.40 | BTC is the numeraire. The others gap harder in a common event — the regularity that matters to an allocator is that the "diversifier" falls furthest |
| initial price `S₀` | 100 | 100 | 100 | arbitrary; every result here is scale-free in returns |

Base correlation (`_CALM_CORRELATION`): 0.85 BTC–ETH, 0.75 for the other two
pairs. Stress correlation (`_STRESS_CORRELATION`): 0.95 across the board —
deliberately not 1.0, because a singular correlation matrix has no Cholesky
factor and, more importantly, perfect co-movement is a stronger claim than even
a crash supports.

Funding, where present: mean reversion `κ = 26/yr` (half-life ≈ 9.7 days),
innovation vol `ξ = 0.60/yr`, calm long-run level `+0.1095/yr` (= 0.01% per 8h
× 1095 settlements, the textbook calm rate). **Positive funding means longs pay
shorts**, the same convention as `costs.funding` (SPEC §6).

## The scenarios

### `plain_diffusion` — the ruler, not a stress test

One regime, zero jumps, no funding, zero drift. Every moment is known in closed
form, which is what makes it the reference the generator is checked against
before any structured scenario is believed. Included in the library on purpose:
a reference case that lives only in a test file gets quietly diverged from.

### `calm` — the baseline every comparison is made against

Single regime at base vol; rare, small idiosyncratic jumps (2/yr, −1% mean, 3%
dispersion); no market-wide jump; funding at +11%/yr. The only scenario with a
positive drift (`μ = +0.08/yr`) — "calm" means the carry is being earned.

### `vol_regime` — regime switching, isolated

**No jumps at all.** Calm lasts ~120 days at base vol and base correlation;
stress lasts ~15 days, triples vol, and pushes every correlation to 0.95.
Stationary share of stress ≈ 11.1%.

Its purpose is diagnostic: every fat tail it produces (BTC excess kurtosis
≈ 5.3) comes from the regime mixture alone. It answers "how much of my tail is
regime switching, before a single jump fires?" — and 5.3 is a lot, which is the
point.

### `crash` — everything at once

Regime switching as in `vol_regime`, plus stress multiplying **jump intensity
by 8**; idiosyncratic jumps at 8/yr (−1% mean, 5% dispersion); and the
market-wide jump at 2/yr in calm, 16/yr in stress, mean log size −0.12 (≈ −11%)
with 6% dispersion.

The market-wide jump is one event striking every asset in the same step. It is
perfectly correlated by construction — exactly the co-movement a covariance
matrix estimated on calm data does not contain, and the reason a mean-variance
allocator can be surprised by a scenario-based one.

Where the −85%/yr BTC log drift comes from, since a number that large deserves
its arithmetic in public (stationary weights 0.889 calm / 0.111 stress):

| source | contribution to BTC log drift |
|---|---|
| diffusive drift `μ` | 0.000 |
| Itô term `−½σ²`, mixed over regimes | −0.285 /yr |
| idiosyncratic jumps, `E[λ]·m` = 8 × (−0.01) | −0.080 /yr |
| market-wide jump, `E[λ]·β·m_sys` = 3.56 × 1.00 × (−0.12) | −0.427 /yr |
| **total** | **−0.855 /yr** |

Over a 90-step horizon that is about −19% in expectation. ETH and SOL are worse
(−1.10 and −1.59 /yr) through their higher β and vol. This is a stress
scenario and it is meant to be unpleasant; what it must not be is unexplained.

### `funding_stress` — a funding crisis, not a price crash

Two regimes: normal (~150 days, base vol, funding at +11%/yr) and inversion
(~20 days, 1.8× vol, funding pinned at **−1.095/yr** = −0.10% per 8h sustained,
so shorts pay). Funding innovations correlate **+0.70** with each asset's own
price shock, so the rate collapses while the price does. A modest market-wide
jump (2/yr, −6%) keeps the price leg from being a free hedge.

The design target: damage that lives in the funding column and is invisible to
any risk model that reads price returns only. The measurable consequence, and
the one the tests pin:

* a **short** perp book has a *better* tail net of funding in `calm` (it
  receives +11%/yr) — CVaR₉₅ ≈ 0.91 net vs 0.96 price-only;
* the same book has a *worse* tail net of funding in `funding_stress` — CVaR₉₅
  ≈ 1.10 net vs 1.05 price-only.

The sign flips. A CVaR computed on prices alone would miss the entire scenario.

## Target moments

One-step log-return moments, in closed form from `stress.moments`, annualized
where marked. These are what `tests/stress/test_moments.py` checks generated
paths against, to within a batch-means Monte-Carlo error bar.

| scenario | asset | ann. log drift | ann. vol | skew | excess kurtosis | stationary funding |
|---|---|---|---|---|---|---|
| plain_diffusion | BTC | −0.151 | 0.550 | 0.00 | 0.00 | — |
| plain_diffusion | ETH | −0.245 | 0.700 | 0.00 | 0.00 | — |
| plain_diffusion | SOL | −0.451 | 0.950 | 0.00 | 0.00 | — |
| calm | BTC | −0.091 | 0.552 | −0.01 | 0.02 | +0.1095 |
| calm | SOL | −0.391 | 0.951 | −0.00 | 0.00 | +0.1095 |
| vol_regime | BTC | −0.286 | 0.756 | −0.11 | 5.32 | +0.1095 |
| vol_regime | SOL | −0.852 | 1.307 | −0.18 | 5.33 | +0.1095 |
| crash | BTC | −0.855 | 0.822 | −0.68 | 7.20 | +0.1095 |
| crash | ETH | −1.096 | 1.026 | −0.59 | 6.62 | +0.1095 |
| crash | SOL | −1.592 | 1.371 | −0.54 | 6.21 | +0.1095 |
| funding_stress | BTC | −0.370 | 0.634 | −0.12 | 1.30 | −0.0322 |
| funding_stress | SOL | −0.803 | 1.082 | −0.08 | 1.09 | −0.0322 |

## What the allocator sees

`stress.cvar.scenario_matrix(paths)` returns one row per generated path and one
column per asset: terminal simple returns over the horizon. That matrix is the
entire contract with the allocator. CVaR uses the Rockafellar–Uryasev form
(`VaR + E[(L−VaR)⁺]/(1−α)`), positive-for-a-loss, which is the convex one and
the one that is coherent on a discrete scenario set.

Equal-weight long book, 8000 paths, α = 0.95, net of funding:

| horizon (steps) | calm | vol_regime | crash |
|---|---|---|---|
| 5 | 0.154 | 0.241 | 0.278 |
| 20 | 0.290 | 0.433 | 0.497 |
| 30 | 0.345 | 0.500 | 0.573 |
| 90 | 0.520 | 0.707 | 0.792 |

Crash exceeds calm at every horizon, by 60–80%. Two limits worth stating rather
than discovering later:

* **CVaR on a long-only book saturates.** A simple return cannot go below −1, so
  as the horizon lengthens every scenario's CVaR compresses toward 1.0 and the
  scenarios stop discriminating. At a 90-step horizon `crash` is already at
  0.79. Short horizons separate scenarios better; the tests use 30.
* **Most of the crash/calm gap at long horizons is the mean, not the tail
  shape.** De-meaned, crash's 90-step CVaR (0.64) is actually *below*
  `vol_regime`'s (0.68) for exactly the saturation reason above. Tail *shape* is
  better read from excess kurtosis (7.2 vs 5.3) than from a long-horizon CVaR.
  A CVaR comparison that does not say which horizon it used is not saying much.
