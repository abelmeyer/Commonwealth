---
title: "The Atlas — an Obsidian-style knowledge graph for the Capitol (and the vault)"
date: 2026-09-06
type: design
status: proposed (operator idea #3; design for review before any charter)
related: [D-015, D-118, D-119, D-124, D-125, D-131, SPEC-15, docs/visual-layer.md, docs/obsidian.md]
---

# The Atlas

*The operator's question, 2026-09-06: "Would using Obsidian for the system architecture /
visual layer be a good idea or even possible? I have seen really impressive visuals of Obsidian
and my idea tracks to this same graph architecture." This document answers it and lays the idea
out as a design that can be built.*

## Plain-English answer

**Obsidian as the visual layer: not possible in the way the project needs; Obsidian as a reading
lens: already the design (D-015); an Obsidian-*style* graph inside the Capitol: yes, and it is
the right next view.** Three facts settle the first part:

1. Obsidian's graph view is a **force-directed link graph of notes** rendered inside a desktop
   app. It draws what the vault's files link to. It cannot show a number with its provenance,
   cannot render a gauge or a clock ring, cannot be reached from the phone over Tailscale
   without syncing the whole vault, and its layout is physics with a random seed, so the same
   vault draws differently every time you open it. The Capitol's rules (every number carries
   provenance and as-of age; layout is deterministic; read-only is physical) cannot be met there.
2. **Obsidian Publish** would put a graph on the web, but it is paid, hosted by Obsidian, and
   publishes the notes themselves; the season's live state is not a set of notes.
3. The mismatch the operator felt with the shipped Arena Map is real and diagnosable: **the Map
   is a fixed radial *layout of organs*; the operator's mental model is a *graph of records* —
   every decision, hypothesis, tribute, amendment, document and organ as a node, every citation
   and mention as an edge, explorable by hovering and dragging.** Those are two different
   objects. The Map stays the landing page and the navigation; the Atlas is the exploration view
   behind it. Nothing built so far is thrown away.

Why "yes" is honest rather than polite: the graph already exists in the repository's own
metadata. A one-off extraction on 2026-09-06 found **191 nodes and 456 edges** without any new
authoring — 132 decisions, 20 docs, 18 organs, 12 hypotheses, 5 amendments, 4 tributes, linked by
citations (D-xxx in decision text and doc frontmatter), mentions (H-ids, T-ids, organ names),
`implements` (tribute → hypothesis), `adds` (amendment → hypothesis), and the SPEC §3
architecture flow. That is exactly what Obsidian's metadata cache does with `[[links]]`; the
Capitol's exporter can do it for our markdown as it stands.

## What the Atlas is

A page in the Tournament wing (`atlas.html`), reached from the Map's centre and from every
record page, showing the whole Commonwealth as a living link graph:

- **Nodes** typed and coloured by group (organ, hypothesis, tribute, decision, rule/amendment,
  document), sized by degree; the honest-empty language carries over — a hypothesis with no
  tribute is a **hollow** ring, a tribute without a verdict is hollow, a record touched in the
  last 24h glows **accent**.
- **Edges** are hairlines; hover a node and its neighbours light while everything else dims —
  Obsidian's signature interaction, the one the operator recognises.
- **A side panel** for the selected node: its record excerpt (a decision's title and first
  paragraph, a tribute's mechanism verbatim, a hypothesis's predicted sign), its **source file
  and as-of time** (the Capitol's provenance rule applied to prose), its local graph (1–2 hops),
  and the link into the page that owns it.
- **Groups and filters** like Obsidian's: toggle node types, search-to-highlight, depth slider
  for the local graph.
- **The season timeline**: a scrubber from 2026-07-19 to now that grows the graph decision by
  decision — the project's history as a picture, and the one feature Obsidian does not have.

## How it is built (within the Capitol's rules)

- **Exporter**: `capitol/export/atlas.py` writes `atlas.json` (+ schema) on every run from the
  same sources as the prototype extraction: DECISIONS headings and bodies, RULES §4 and its
  amendments, tribute frontmatter, doc frontmatter, the SPEC glossary and architecture flow,
  later the snapshots (verdicts, incidents, QC) as nodes with dates. Every node carries
  `source` and `as_of`.
- **Renderer**: `capitol/site/js/atlas.js`, vanilla JS on a `<canvas>` — no CDN, no framework
  (D-118). A small force simulation (repulsion + spring + centring, ~120 lines) run for a
  **fixed number of ticks from FNV-1a-seeded positions**, so the resting layout is a pure
  function of `atlas.json` (the Map's determinism property, kept). Dragging and the timeline
  re-settle live from that state. ~200 nodes is trivial for an O(n²) tick.
- **Palette**: six categorical hues derived from the Capitol's tone family and **validated**
  for colour-vision separation on the dark surface (the site's raw tone tokens fail as a
  categorical set — the blue/purple pair is indistinguishable under deuteranopia — so the Atlas
  gets its own `--atlas-*` tokens, added to `capitol.css`). Type is never carried by colour
  alone: the legend, node shape (organ = medallion, hypothesis = ring, tribute = disc, decision =
  point, rule = diamond, doc = square) and the panel all say it.
- **Rules kept**: read-only, no credentials, deterministic, drama from real records only,
  provenance on every claim, plain language beside every term. `rules.js`/`mirror.py` gain the
  page in lockstep. Tests pin: determinism (same JSON → same positions), no node without a
  source, no fabricated node types, hollow semantics.

## What Obsidian still gets, for free

The same exporter can write `data/atlas/` — one tiny note per node with `[[wikilinks]]` to its
neighbours — inside the vault (gitignored, regenerated on each export). Then **Obsidian's own
graph view lights up with the identical structure**: the operator sees the Obsidian picture in
Obsidian and the Capitol picture on the web, from one source of truth (the D-118 golden-drift
principle, applied to the graph). Obsidian Canvas remains a thinking surface; it is not
maintained as a second architecture drawing.

## What was tried elsewhere, and why it differed

The 2026-08-29 Arena Map (D-124/D-125) implemented the operator's *first* reference — a radial
constellation with medallion anchors — faithfully; it is a navigation map by design. The
present idea is the second reference: a knowledge graph. The prototype published with this
document renders the real 191-node graph so the operator can judge the feel before any charter.

## Decision needed

If the operator confirms the direction, this becomes **Round 14 Track CC** (`capitol/export/
atlas.py`, `capitol/site/atlas.html` + `js/atlas.js`, tests, and the `data/atlas/` note
generator), chartered in `docs/parallel-tracks.md` alongside Track CB (the Quantbot, which the
integrator is building in-line).
