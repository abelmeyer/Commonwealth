---
title: "Obsidian over the repo — what it buys, how to open it, the queries"
date: 2026-09-06
type: guide
status: living
related: [D-015, SPEC-16, BRIEFING-D, D-128]
---

# Obsidian over the repo

**Standing rule (D-015):** the vault *is* the repository. Git is the sole source of truth; no
system logic depends on Obsidian. Obsidian is the reading lens, the graph, and the place the
operator keeps a decision journal the paper can later cite.

## How to open it (once, ~1 minute)

Obsidian → *Open folder as vault* → choose `~/Desktop/Commonwealth` → Settings → Community
plugins → turn off Restricted mode → Browse → install **Dataview** → enable it. The `.obsidian/`
folder Obsidian creates is gitignored; nothing you click changes the repo.

## What it buys us (in order of value)

1. **The Graveyard and Cryochamber as live tables** — every tribute manifest is YAML frontmatter
   (SPEC §7), so Dataview renders `status`, `family`, `district`, `kill_criteria`, `death.cause`
   and `cryo.revival_predicates` as sortable tables without any code. These are also the
   screenshot pages of the write-up, previewed daily.
2. **The graph view** — tributes ↔ mechanisms ↔ decisions ↔ hypotheses. Every `D-0xx` and `H1x`
   token becomes a node once linked; the picture of "which decisions touched which organ" is
   otherwise only in someone's head.
3. **The decision journal** (`journal/`, BRIEFING §D) — before every live intervention (kill,
   resize, override) write the prediction and reasoning; grade the *process* later. Templates
   in `journal/_template.md`. This is how not to flinch on day nine of a drawdown the backtest
   predicted.
4. **Canvas** — a hand-drawn architecture board is fine as a thinking surface, but the Capitol's
   Arena Map is the shipped picture; do not maintain two.
5. **Reading the record** — DECISIONS.md is 130 entries long; Obsidian's outline, backlinks and
   search make the append-only log navigable without changing it.

## Dataview queries (paste into any note)

Graveyard, newest deaths first:

```dataview
TABLE id, family, district, death.date AS died, death.cause AS cause
FROM "tributes"
WHERE status = "graveyard"
SORT death.date DESC
```

Cryochamber with predicates:

```dataview
TABLE id, family, cryo.frozen AS frozen, cryo.reasons AS why, cryo.revival_predicates AS revive_when
FROM "tributes"
WHERE status = "cryo"
```

Roster by status:

```dataview
TABLE WITHOUT ID status AS Status, length(rows) AS Count
FROM "tributes"
WHERE id
GROUP BY status
```

Everything registered against one hypothesis (edit the H-number):

```dataview
LIST FROM "tributes" WHERE contains(file.outlinks, [[H12]]) OR contains(hypothesis, "H12")
```

## What it does not do

It never writes system state, never runs a strategy, never talks to Supabase or MLflow. If a
Dataview table and PROGRESS.md disagree, PROGRESS.md wins and the manifest is what gets fixed.
