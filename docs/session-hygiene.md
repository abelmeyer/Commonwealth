---
title: Session hygiene — compaction, switching, and what actually carries over
date: 2026-08-05
status: living
related: [parallel-tracks.md, D-048, D-050, D-061]
---

# Session hygiene — compaction, switching, and what actually carries over

## The one-paragraph answer

**Compaction alone is not a reason to switch sessions.** What matters is not how
much a session remembers but whether everything worth remembering has been
written to the repo. This project is deliberately built so that PROGRESS.md,
DECISIONS.md, SPEC.md and `docs/` — not any session's memory — are the real
state. A fresh session that reads those files is nearly as capable as a
long-running one. So the rule is not "switch when it compacts"; it is **never
let a session compact while important context lives only in chat.**

## What compaction actually is

When a conversation grows past what the model can hold at once, the system
replaces the older part of the transcript with a written summary and continues
from there. Nothing crashes and no work is lost from disk — but detail is lost
from *memory*: exact tool output, the precise wording of a payload, the third
option that was considered and rejected. The summary keeps the plot; it drops
the footnotes.

The failure mode this creates is specific and worth naming: after compaction a
session can be **confidently wrong about its own recent past** — it remembers
that a thing was decided without remembering the evidence. That is why every
decision goes to DECISIONS.md the moment it is made rather than at session end.
A decision in the file survives compaction perfectly; a decision that exists
only in chat degrades into a summary of a summary.

## When to switch, when to stay

**Stay** — compaction just happened, work is mid-flight, the repo is current.
Reconstructing context in a new session costs more than the compaction lost.

**Switch** — at a natural boundary, and prefer these to arbitrary ones:
- a PR merged and the branch reset (a clean seam — nothing is half-done)
- a phase accepted
- the topic changes substantially (finishing Phase 0 → designing the Arena)
- the session has compacted **twice or more** — successive summaries of
  summaries lose fidelity faster than the first one does
- the session has started making small mistakes about its own history: quoting
  a number that turns out to be stale, or re-litigating something already
  settled. That is the real signal, and it is more reliable than any counter.

**Never switch** without a current handoff (below) — that is the only way this
actually costs you.

## The handoff ritual (what makes switching free)

Before ending a session, the assistant writes a **SESSION HANDOFF** block at the
end of PROGRESS.md containing: what is live right now, the first three or four
actions for the next session, open user-gated items, and known debt. The
2026-08-05 handoff block is the reference example. With that block present, a
new session's entire startup cost is: read SPEC (relevant sections), PROGRESS,
the last five DECISIONS entries — about two minutes — and it is oriented.

The operator's side of this is one sentence: **start a new session by telling it
to follow the CLAUDE.md session protocol.** Everything else is already written
down.

## Consequence for the worker fleet

Worker sessions (`docs/parallel-tracks.md`) barely feel this, by design. A track
is scoped to fit comfortably inside one context, and the worker's report lives
in its PR body — so even if a worker compacts mid-track, the deliverable is
already external to the session. **The integrator session is the one that
accumulates context** (it reviews every PR and holds the whole picture), so the
integrator is where handoff discipline matters and where a scheduled switch at a
clean seam is worth planning for.
