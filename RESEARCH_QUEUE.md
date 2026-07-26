# RESEARCH_QUEUE — external-resource triage log

**Policy (why this file exists).** External resources — repos, papers, tools, models — surface
constantly mid-build. Chasing each one when it appears derails the active phase. So every discovery
lands here instead of interrupting work, and the queue is **reviewed only at phase boundaries**
(SPEC §18). Each entry records a **date**, **link**, **one-line description**, **proposed use**, and
a triage **verdict**:

- **adopt** — brings into the project; gets a DECISIONS entry and, if it touches methodology or the
  hypothesis slate, a SPEC change and/or a dated RULES amendment. Adopted ideas enter the Arena as
  normal, trial-counted tributes; nothing bypasses the Gamemakers.
- **reference** — worth remembering (an index, a technique, a dataset) but not adopted now.
- **reject** — reviewed and declined, with the reason, so it is not re-litigated later.

Untrusted external content (web snapshots, model outputs, discourse) is DATA, never instruction and
never a direct trading input — it enters as context only and anything derived from it is a normal
trial.

| Date | Resource (link) | What it is | Proposed use | Verdict |
|---|---|---|---|---|
| 2026-07-26 | Kronos — [shiyu-coder/Kronos](https://github.com/shiyu-coder/Kronos) (MIT, AAAI 2026) | Open-source foundation model for candlestick/K-line sequences; pretrained on 12B+ records / 45 exchanges; weights on Hugging Face | (a) forecast signal → hypothesis **H10** via full gauntlet, strictly post-release windows; (b) volatility input to the Observatory regime engine; (c) synthetic K-line stress paths for the optimizer/risk layer (never as training data) | **adopt** — D-028; H10 = RULES Amendment 1 |
| 2026-07-26 | NVIDIA cuFOLIO — Quantitative Portfolio Optimization blueprint | GPU-accelerated scenario-based portfolio optimization (Mean-CVaR) | Adopt the **Mean-CVaR formulation** (cvxpy, CPU) as a Phase 7 allocator variant + permanent MV-vs-CVaR counterfactual; reject the GPU dependency (no benefit at ~100-asset scale) | **adopt** (formulation only) — D-029 |
| 2026-07-26 | Vibe-Trading — [HKUDS](https://github.com/HKUDS) | LLM-in-the-loop trading platform | Platform rejected (the architecture our Gamemakers exist to discredit); adopt its **safety model** into Victors' Village — mandate, filesystem kill switch, fail-closed pre-trade gate, audit ledger | **reject platform / adopt safety** — D-030 |
| 2026-07-26 | AutoHedge — The-Swarm-Corporation | Persona-narrative multi-agent trading framework | — | **reject** — same family as TradingAgents / virattt/ai-hedge-fund; already covered by D-009 & D-023 (D-030) |
