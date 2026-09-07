# Ledger — running costs

One markdown file per month (`YYYY-MM.md`), append-only rows. Tracks LLM/API
spend, infrastructure, data and fees. Feeds decision gate **D-012**: no
local-LLM hardware until LLM spend exceeds $100/mo for 3 consecutive months.

The Supabase `ledger` table (system-of-record, D-017/D-041) mirrors these
entries once the project exists; this directory is the human-readable,
git-versioned view. Amounts are estimates unless marked invoiced.

Row format: `| date | category | amount_usd | notes |` with categories
`llm_build | llm_run | infra | market_data | fees | other` (2026-09-07, operator: the Atlas dial's
"money in the system" and "all-time up/down" count **running** costs only — `infra`, `market_data`,
`fees`, `llm_run` (Steward, Quantbot, audits, Mentor drafts) — and exclude **building** costs:
`llm_build` (Claude Code sessions, the operator's subscription). Rows written before this date as
`llm_api` are building costs.)

## Standing subscriptions & services (D-046: free-tier-first until a demo needs more)

Every account/service the project "turns on", so the burn rate is knowable at a glance.
Update this table whenever a service is added, upgraded, or shut off.

| service | plan / cost | status | notes |
|---|---|---|---|
| Anthropic (Claude) | existing subscription | ON | The one real recurring cost; per-month estimates in the monthly ledger files (D-012 gate input) |
| GitHub | free | ON | Repo + Actions CI; public repo minutes are free |
| Supabase | free ($0/mo) | PENDING | Project goes in the user's "lucien organization"; connector re-scope required first (D-044) |
| MLflow | self-hosted, $0 | BUILT | Home node process; no SaaS |
| Prefect | self-hosted, $0 | BUILT | OSS server/ephemeral mode; no Prefect Cloud |
| Slack | free plan, $0 | PENDING | Alert delivery (D-043); 90-day history limit is fine — alerts are ephemeral, durable records live in git/QC reports |
| Kraken | account only, $0 | ON | NO deposit until Phase 4 acceptance (D-016); no API keys until the withdrawal-disabled key ceremony |
| Kalshi | none needed yet | OFF | D3 poller uses the public API unauthenticated; account only at live-trading phase |
| VPS — DigitalOcean `commonwealth-recorder` | $6/mo | **ON** (2026-08-05) | NYC3, 1 vCPU/1 GB/25 GB, Ubuntu 24.04. The PRIMARY recorder under systemd (D-053). First and only recurring infra cost. Resize to $12/2 GB in place if memory gets tight |
| Tailscale (Mission Control phone access) | free tier | DEFERRED | Phase 3+ with Mission Control (D-045) |
| Alpaca (D2 paper) | free | OFF | Phase 5+ |
