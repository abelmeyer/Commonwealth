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
| 2026-08-02 | **CFTC-regulated US perpetual futures** — [Kraken/Bitnomial](https://coincentral.com/kraken-launches-u-s-perpetual-futures-through-cftc-licensed-bitnomial/), [Coinbase US perps](https://www.coinbase.com/blog/perpetual-futures-have-arrived-in-the-us), Kalshi BTC perps (CFTC-approved May 2026) | Onshore, CFTC-regulated perpetual futures now exist for US retail — Kraken via the Bitnomial DCM (BTC/ETH/SOL +6, cleared by Kraken Derivatives US), Coinbase via CFTC guidance, and Kalshi listing its own BTC perp | **Rebuilds the D-006 candidate list.** D-006 was "Binance vs. Bybit"; D-032 established a US person can lawfully trade neither. These are the venues that actually qualify. Kalshi is notable — already in the architecture as District 3, so a Kalshi perp would be one account/API serving D1 and D3 | **reference — pending D-006 analysis**; no adoption until depth/API/fee diligence is done (all three launched 2026; L2 depth is very likely far thinner than Binance, which stresses the "free full-fidelity L2" premise in BRIEFING §2) |
| 2026-08-02 | Binance venue-access constraints (operational) | Restricted locations for the global API are US, Malaysia and Ontario; derivatives additionally unavailable across the EU, UK, Canada and Australia. Binance's matching engine runs in **AWS Tokyo (ap-northeast-1)**. Bybit fully restricts the US, Singapore, Canada, China and Dubai | Recording-node siting: **Tokyo** is both permitted and lowest-latency to the matching engine. Trap to avoid: **GCP egresses US IPs regardless of selected region** and still returns 451 | **reference** — inputs to the recorder-location decision (D-032 item 2); verify empirically with `tools/check_venue_access.py` before committing to a provider |
