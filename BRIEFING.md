# BRIEFING.md — The Trading Games: Read This First

**Date:** 2026-07-19 · **Companion docs:** SPEC.md (full plan) · RULES.md (pre-registration) · CLAUDE.md (Claude Code orders) · PROGRESS.md (live state) · DECISIONS.md (choice log)

---

## 1. What this is

A **statistically honest strategy tournament wrapped in a multi-strategy hedge fund**, run across three asset classes through one pipeline, survivors traded live with real money.

The core insight: **strategies are cheap and almost always fake; the scarce, hireable skill is a process that reliably detects fake ones.** The product is the platform; the headline artifact is the kill list. A naive tournament is a selection-bias engine (the "winner" is the luckiest overfit) — so every entrant is a logged trial and the victory bar (Deflated Sharpe) *rises with the number of competitors*. **The Gamemaker is the star.**

Guiding identity: **IR ≈ IC × √Breadth × TC.** This project optimizes Breadth and Transfer Coefficient (costs, execution, portfolio construction) — the terms retail projects skip and firms ask about.

Two audiences, both served: **market makers** (Jane Street, Citadel Securities, Optiver → microstructure, queue position, adverse selection, inventory) via the cost/execution stack; **hedge funds** (Citadel LLC, Millennium → cross-sectional alpha, factor risk, overfitting control, capacity) via the Gamemakers, allocator, and risk model.

## 2. Architecture in one pass

| Zone | What it is |
|---|---|
| **Cornucopia** | PIT data layer. Every record: `event_ts` + `known_ts`; features compute on `known_ts` only. Delisted names included. Lookahead test suite blocks merges in CI. |
| **Districts** | Plugins behind one interface. **D1 crypto perps** (live — only class where a solo researcher gets free L2 + real fills). **D2 US equities L/S** (paper via Alpaca; EDGAR fundamentals keyed to *filing dates* = free PIT data; factor work + IB memo). **D3 Kalshi** (small live; economic contracts only, NO sports — contested in NY; probability trading + MiroFish calibration bench). |
| **Tributes** | Strategies: YAML-frontmatter manifest (mechanism, predicted sign, kill criteria, trial snapshot) + code. **No mechanism, no entry.** |
| **Arena** | Custom event-driven backtester + cost stack: L2 taker fill walk, maker queue-position model, adverse-selection measurement, square-root impact (recalibrated from own live fills), fees/funding. Highest-signal component in the project. |
| **Gamemakers** | LLM audit → purged CV with embargo → **DSR** (N read live from MLflow) → PBO → regime splits → parameter-plateau check → **Prosecutor** (frontier model attacks the result; written defense required) → ONE run on locked holdout, published win or lose. |
| **Lifecycle** | **Graveyard** = permanent (leakage, no mechanism, failed holdout, PBO>0.5). **Cryochamber** = conditional death with machine-checkable revival predicates, evaluated nightly by the **Warden**. Revival = re-entry: new trial, full re-gauntlet including death period, minimum capital on return. Demoted victors → **Bench**, shadow-trading paper against live data (free out-of-sample evidence). |
| **Mentors** | Hypothesis generators: structured grammar + LLM-drafted mechanisms. Rate-limited, auto-registered as trials, **zero capital access**. MiroFish plugs in for D3 at user-chosen stages: bounded runs, predictions pre-registered BEFORE resolution, Brier/log-loss vs. Kalshi price — its calibration is itself a finding. |
| **Victors' Village** | NautilusTrader execution sharing ONE feature package with the Arena; hard non-LLM risk limits (staleness kill; DD ladder: −5% halves a pod, −8% benches it); hourly reconciliation; flagship artifact = per-fill **predicted-vs-realized attribution table**, every gap explained in writing. |
| **Observatory** | Regime engine conditioning the allocator (pre-registered tilts, 5-day hysteresis, capped rotation) + permanent **dynamic-vs-static counterfactual** chart. Produces the quarterly top-down memo (IB artifact). |
| **Options Lab** | BS/binomial/MC built by hand, validated vs. QuantLib; SVI surfaces on free Deribit data; paper-only in v1. "Edge smaller than friction; didn't trade it" is publishable. |
| **Mission Control** | Streamlit first, optional Next.js system-map later. Rules: raw Sharpe next to deflated; backtest never without live; the dead as visible as the living; every number carries an error bar. |

## 3. Tool stack

**GitHub** — repo of record; Actions CI; lookahead suite = required merge check. **Supabase** — system-of-record Postgres (tributes, verdicts, allocations, fills, Ledger) + Realtime → Mission Control; hot-path state stays local; no secrets/market data in it. **ArcticDB + DuckDB** — tick storage + analytics. **MLflow** — the sacred trial counter; down = no experiments. **Prefect** — recorders, QC, Warden, Mentors. **Obsidian** — repo = vault; Dataview queries the Graveyard/Cryochamber; git is sole source of truth. **Grafana/Prometheus** — ops only. **Telegram/Discord webhook** — one-way alerts. Libraries: cryptofeed, edgartools, vectorbt (MLflow-metered), alphalens-reloaded, cvxpy + skfolio, QuantLib/py_vollib, Ledoit-Wolf shrinkage on every covariance. **DSR/PBO/purged-CV implemented by hand** from AFML — interviews test the math, not the import.

**LLM tiering (in CLAUDE.md):** Fable 5 main thread — architecture, Gamemaker math, Prosecutor, memo. Sonnet subagent — routine implementation. Haiku/local/cheap-API — tests, progress updates, audits, MiroFish swarms. Every phase opens in **plan mode**.

**Hardware:** VPS only for now. Local-LLM box gated: only if Ledger shows >$100/mo LLM spend for 3 straight months → used RTX 3090 build (~$900–1,400) or Strix Halo 128GB (~$1,700–2,100). Measure demand before capitalizing it.

## 4. Money

$1,000–10,000 staged: **$0 at risk until Phase 4 (Gamemakers) passes acceptance.** Then ~$1,500 D1 + ~$500 D3 graduation capital; ≥50% always in reserve; pods scale on **live performance only**; options paper-only; withdrawal-disabled keys only; every live-arming logged in DECISIONS.md. Expected outcome: small monetary loss, best dataset of your life. The P&L is measurement, not income.

## 5. Build arc (4–6 months; phases overlap; acceptance criteria in SPEC §18)

Weeks 0–1 pre-registration + recorders → 1–3 Cornucopia + lookahead CI → 3–6 Arena + cost stack → 5–7 first three tributes → 7–9 Gamemakers → 9–12 first live pod at minimum size → 12–16 Mentors, Cryochamber/Warden, Bench, MiroFish → 14–18 factor models, allocator, Observatory, memo #1 → 18–24 Options Lab, dashboard polish, final paper, repo public.

---

# ✅ YOUR CHECKLISTS — mark items off here

## A. ONLY YOU can do these — DO NOW (before/at first Claude Code session)

- [ ] **Create the GitHub repo**; commit all six docs (BRIEFING, SPEC, RULES, CLAUDE, PROGRESS, DECISIONS) to the root
- [ ] **Review + sign RULES.md**: fill the ⟦TO SET⟧ holdout dates (defaults suggested in file), confirm the 8-hypothesis slate, commit → it is now binding; the commit timestamp is your pre-registration proof
- [ ] **Decide D-013** (write-up audience): confirm dual-quant with IB memo secondary, or change it — update DECISIONS.md
- [ ] **Decide D-019** (alert channel): Telegram or Discord — update DECISIONS.md
- [ ] **Provision the VPS** ($6–15/mo; redundant recorder) — account creation requires you
- [ ] **Create the Supabase project** (Claude Code manages it afterward via MCP/migrations)
- [ ] **Start Claude Code** in the repo with: *"Read CLAUDE.md, SPEC.md, PROGRESS.md, and DECISIONS.md. Enter plan mode and propose the Phase 0 work plan."*
- [ ] **Get the recorders running THIS WEEK** (home + VPS) — every day unrecorded is L2 data you can never buy back; Phase 0 accepts at 72h gap-free on both nodes
- [ ] Set **branch protection on main** once CI exists (lookahead suite = required check)
- [ ] Open the repo as an **Obsidian vault**

## B. ONLY YOU can do these — DO WHEN THE PHASE ARRIVES

- [ ] **Approve D-006** (Binance vs. Bybit) when Claude Code presents the analysis — Phase 0
- [ ] **Approve D-007** (survivorship-free equity data source) — Phase 1
- [ ] **Create Kalshi account** — before Phase 5 (economic contracts only; no sports)
- [ ] **Create Alpaca paper account** — Phase 1–2 (D2 paper execution)
- [ ] **Create exchange account + API keys**: trading-scoped, **withdrawals DISABLED**, secrets in `.env` only, never pasted anywhere else — before Phase 5
- [ ] **Personally approve every live-arming decision** (first pod live, capital increases, any risk.yaml change) — logged in DECISIONS.md; no agent may do this
- [ ] **Approve each phase acceptance** against SPEC §18 criteria; tag as a GitHub Release
- [ ] **Hardware gate check** (monthly): if Ledger >$100/mo LLM spend 3 months running → choose 3090 build vs. Strix Halo (D-012)
- [ ] **Make the repo public + publish the paper** — Phase 8

## C. YOUR ONGOING ROUTINE (recurring)

- [ ] Open **PROGRESS.md** each session for exact state; unblock the blocked table
- [ ] Read **Gamemaker verdicts and Prosecutor memos**; file defenses where you're the author
- [ ] Review **Warden alerts** (Cryochamber predicate trips) and revival re-entries
- [ ] Watch the **live attribution table**; demand a written explanation for every gap
- [ ] Never touch the locked holdout early; never let a backtest number set capital

## D. RECOMMENDED IN PARALLEL — ~3 hrs/week (the project does not train these; interviews do test them)

- [ ] **Market-making games**: have someone quote you two-sided markets on estimable quantities; practice widening under adverse selection, managing inventory
- [ ] **Fast mental math + Fermi estimation** practice
- [ ] **Kelly under parameter uncertainty**: work it until you can derive why fractional Kelly and what haircut
- [ ] **Decision journal** (in the Obsidian vault): before every live intervention (kill/resize/override), write the prediction and reasoning; grade the **process, not the outcome** — this is how you learn not to flinch on day 9 of a drawdown your backtest said would happen

---

## 6. What you'll say when it's done

"I built a strategy tournament, realized the tournament itself was a selection-bias engine, and made the arena adversarial — the bar rises with every entrant; the multiple-testing correction is infrastructure, not an honor system." · "In-sample 2.1, deflated 0.9 after N trials, live 0.7 — here's the per-fill attribution explaining every basis point of the gap." · "This strategy's capacity is ~$8M; here's the curve." · "Here's the Graveyard — six of eight pre-registered hypotheses died, and I can tell you exactly how each was killed."

Nobody else in the stack has that. **Go start the recorder.**
