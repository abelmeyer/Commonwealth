# Ledger — running costs

One markdown file per month (`YYYY-MM.md`), append-only rows. Tracks LLM/API
spend, infrastructure, data and fees. Feeds decision gate **D-012**: no
local-LLM hardware until LLM spend exceeds $100/mo for 3 consecutive months.

The Supabase `ledger` table (system-of-record, D-017/D-041) mirrors these
entries once the project exists; this directory is the human-readable,
git-versioned view. Amounts are estimates unless marked invoiced.

Row format: `| date | category | amount_usd | notes |` with categories
`llm_api | infra | market_data | fees | other`.
