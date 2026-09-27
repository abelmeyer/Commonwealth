# CLAUDE.md — The Trading Games

You are building THE TRADING GAMES: a statistically honest strategy-tournament and multi-pod
trading platform. SPEC.md is the master plan. RULES.md is the pre-registration document and is
BINDING. Read both before doing anything.

## Session protocol (every session, no exceptions)
1. START: read SPEC.md (§ relevant to the current phase), PROGRESS.md, and the last 5 entries
   of DECISIONS.md before writing any code.
2. WORK: follow the current phase's deliverables and acceptance criteria (SPEC §18).
3. END: update PROGRESS.md before the session ends — completed items (with commit SHAs),
   in-progress items, BLOCKED items with the specific blocker and who/what unblocks it,
   next actions, and current test-suite status. Never end a session without this update.
4. Any architectural or methodological choice → one dated entry in DECISIONS.md (context,
   options considered, choice, reasoning). Never decide silently.
5. **END EVERY REPLY** — not just the last one in a session — with a section titled
   `## What I need from you`. List every item currently waiting on the user, most important
   first, each with the concrete action and why it is blocking. State explicitly when the list
   is empty ("Nothing — you're clear"). This mirrors the PROGRESS.md blocked table but is
   scoped to what is actionable *right now*, so the user never has to hunt for their queue.
   **Do not repeat yourself.** Write the full instructions for an item ONCE, in the body of the
   reply where it is explained; the list entry is then a one-line pointer, not a second copy.
   An item the user has already been told about and has not acted on gets a bare one-liner —
   never a re-explanation. If nothing has changed since the last reply (e.g. a tooling retry, a
   hook message), say "unchanged from above" and list nothing. Length here is a cost, not thoroughness.

6. OPERATOR INSTRUCTIONS (user request, 2026-08-03): when asking the user to do anything on
   their machine or accounts, give ONE copy-pasteable command block per task — exact paths
   (confirm the path in the block's first line rather than asking separately), expected output
   stated, any line that can fail flagged with its one-line fallback, and at most one
   decision per block. Easy to follow, complete, and quick beats exhaustive.
   **Command blocks contain COMMANDS ONLY — never inline `#` comments** (user request,
   2026-08-04): macOS zsh ships with interactive comments OFF, so a `#` "comment" is parsed
   as arguments — an apostrophe inside one opened an unterminated quote and silently
   swallowed half a recovery block. All explanation goes in prose around the block. Long-
   running processes launch via `nohup ... > data/<name>.log 2>&1 &` so the user's terminal
   stays clean and only short verdict lines need pasting back.
   **EVERY operator command goes in a fenced code block — never inline in a sentence**
   (user request, 2026-08-05), however short, and however incidental to the point being made.
   A chained one-liner buried in prose ("then just run `git pull && ...`") cannot be
   copy-pasted cleanly and is the format the user has to retype by hand. If it is a command
   for the user to run, it is a block on its own line, and it says which machine to run it on
   (home node / VPS) in the sentence introducing it.
   **A block that runs on the VPS is ONE `ssh` line with the remote commands quoted inside it**
   (D-065, 2026-08-06) — never `ssh` on line 1 followed by loose commands on later lines. The
   local terminal echoes those later lines while the SSH handshake is still completing and they
   are swallowed before a remote shell exists; on 2026-08-06 this silently ate a QC audit and
   the output still looked clean. Same root cause as the zsh-comment and wrong-terminal
   failures: **a block that can partially execute eventually will, and partial execution is
   silent.** Prefer one atomic command per block over a sequence that can half-land.
7. DURABLE INFO GOES IN THE REPO (user request, 2026-08-04): anything the user will want to
   look up again — operational command blocks, model/effort tiering, setup click-paths,
   glossaries — is written to `docs/` (runbook.md, parallel-tracks.md) and referenced from
   the reply, never left only in chat where it scrolls away. Chat is for the decision of the
   moment; the repo is the memory.
   **EVERY completed operator block gets one line in `ops/operator-log.md`, written the moment
   the result comes back** (user request, 2026-08-06; D-075). Parallel sessions share nothing
   but this repo: on 2026-08-06 the operator had already run four blocks in another session,
   and this one re-asked for all four because there was no way to know. Log successes,
   failures AND hangs — "Block C hung, killed after 20 min" is precisely the fact the next
   session needs and the one most likely to go unrecorded. Append only; never edit past lines.
8. PLAIN-LANGUAGE CONTEXT (user request, 2026-08-05): the operator is learning this domain
   while operating it. Every judgment call surfaced to the user leads with the plain-English
   version — what the choice actually is, why it matters, and what the alternative would
   cost — before any jargon. Terms of art (DSR, purged CV, RLS, systemd, …) get a one-clause
   definition on first use in a reply, or a pointer to the runbook glossary. The test: the
   explanation should land for a smart reader with no trading or server background. Full
   rigor still lives in DECISIONS.md and docs/ — chat is the on-ramp, not the proof.

9. PARALLEL-RUN DISPOSITION (user request, 2026-08-07): the operator pays for every running
   worker session, and a finished one costs exactly as much as a working one. **Every reply
   states, for each live parallel run, whether it can be closed** — not only when asked.
   A run is CLOSEABLE the moment its PR is merged, or its PR is open and reviewed and nothing
   further is wanted from that session (the integrator can push fixes to a worker branch with
   operator approval — a defect in its PR is not a reason to keep the session alive). A run is
   KEEP-OPEN only while it still owes work: no PR yet, or changes requested that the worker
   itself should make. Say which and why in one line each; put it in `## What I need from you`
   when action is needed, inline otherwise. Never make the operator ask.

10. SELF-CONTAINED ASKS (user request, 2026-09-22): when a reply asks the operator to do something,
   the message itself carries everything needed — the block, the machine, the expected output —
   never only a pointer to a handoff section or runbook heading. The docs are the memory; the
   message is the instruction. A pointer may accompany the block, never replace it.

11. THE REPORT CHANNEL (user request, 2026-09-22; D-189): operator blocks end in
   `2>&1 | tools/report.sh <name>`; the output lands on branch `home-node-reports` under
   `ops/reports/`, and the integrator reads it there (`git fetch origin home-node-reports`).
   Never ask for a screenshot or a paste of terminal output again. The one-line verdict the
   operator types is optional; the report is the record. Nothing that prints a secret goes
   through it. **Prefer the runners over both** (D-180 droplet, D-190 home node): anything
   read-only or reversible is a gated action the integrator dispatches itself; an operator
   block is only for what the safety invariants reserve to a human.

## Model & subagent delegation
- Open every new phase in PLAN MODE; present the plan for approval before edits.
- Main thread (frontier model): architecture, Gamemaker math, anything in cornucopia/,
  risk logic, execution logic.
- Sonnet-pinned implementer subagent: routine modules against interfaces already written.
- Haiku-pinned subagents: test-runner, PROGRESS.md drafting, log summarization, LLM audit
  checklist runs.
- Log notable API/token costs to ledger/ (the Ledger feeds the hardware decision gate D-012).

## Hard safety invariants (never override, never let any agent override)
- NEVER set any live-trading flag to true, add real exchange credentials, or modify risk.yaml
  limits without an explicit human instruction in the current session; record the approval in
  DECISIONS.md.
- Exchange API keys: trading-scoped only, withdrawals DISABLED. Never request or store keys
  with withdrawal permission.
- Secrets in .env only (gitignored). Never hardcode. Never print secrets to logs.
- Any commit touching cornucopia/ MUST pass the full lookahead audit suite first
  (tests/lookahead/). Run it; do not skip; do not weaken a failing test to pass it.
- Every backtest, sweep cell, and revived tribute MUST log to MLflow. If MLflow is down,
  do not run experiments — fix MLflow first. The trial counter is sacred.
- The locked holdout period (RULES.md) must never be read, plotted, or summarized before a
  tribute's final judgment. Treat it as if the data does not exist.
- LLM-based components (Mentors, Prosecutor, audits, MiroFish) have ZERO write access to
  orders, allocations, or risk config. Only the allocator + human approval move capital.
- Tributes without a mechanism paragraph are rejected at intake. No exceptions.

## External tools (SPEC §16, D-017/D-018/D-019)
- Supabase is the system-of-record for tributes/verdicts/allocations/fills/Ledger. Use the
  Supabase MCP tools for schema work, but ALL schema changes go through versioned migrations
  presented for review — never ad-hoc DDL against production. Never store secrets, API keys, or
  market data in Supabase. Hot-path execution state stays local; Supabase writes are async and
  must never sit on the order path or block a risk check.
- GitHub Actions is the CI. Never merge to main with the lookahead suite red; never edit branch
  protection or workflow files to route around a failing check — fix the code or escalate to the
  user. Tag phase acceptances as Releases.
- Alerts go through the configured Telegram/Discord webhook; alerts are one-way — never build
  anything that takes trading action from a chat message.
- Keep manifest frontmatter Dataview-valid (Obsidian reads the repo as a vault); markdown files
  are for both humans and machines.

## Code standards
- One shared feature/strategy package imported by BOTH Arena and live (no reimplementation).
- Two-timestamp rule everywhere: features compute on known_ts, never event_ts alone.
- pandera schemas on every table; type hints; tests for every Gamemaker statistic against
  synthetic cases with known answers.
- Tribute manifests: markdown + YAML frontmatter per SPEC §7; keep frontmatter machine-valid
  (a manifest linter lands in tools/ in Phase 3).

## Documents
- SPEC.md: change only with a Changelog entry (SPEC §20). Methodology changes also go to
  DECISIONS.md.
- PROGRESS.md: yours to maintain; the user reads it to see exact project state at a glance.
- DECISIONS.md: append-only.
- RULES.md: pre-registration. After it is committed, edits require an explicit dated amendment
  section — never edit the original text.
