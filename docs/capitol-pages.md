---
title: "The Capitol, page by page — the design brief for Claude Design"
date: 2026-09-06
type: design-brief
status: living (operator + integrator; each page section is edited together before it is designed)
related: [D-118, D-119, D-124, D-125, D-131, SPEC §15, docs/visual-layer.md, docs/atlas.md, docs/steward-mandate.md, docs/prototypes/atlas-v2.html]
---

# The Capitol, page by page

*Why this file exists.* The operator designs the platform in **Claude Design** and hands the result
to the integrator to implement. A design that ignores the platform's constraints gets rebuilt; a
design that starts from this brief ships. Every section below is a contract: what the page is for,
the few things it must show, how it behaves, what it shows when the data does not exist yet, and
where each number comes from.

## Status (2026-09-12)

All seven pages are **faithful ports** of their canvases in the Claude Design project "The
Commonwealth Atlas review" (D-141 built them; D-146 re-cut each from its `*.dc.html` after the
operator noticed the first build was an interpretation). Only three deviations are allowed and
they are the same on every page: real snapshot numbers where the canvas had placeholders, the ⊘
glyph where a figure is unavailable, and no text under 11px. The Atlas is fluid (D-147): the
canvas is what a 1440×900 or 390×844 screen shows exactly, and on any other screen the chrome
anchors to the edges and only the orrery scales. The layout screen (`tools/capitol_layout_audit.py`,
CI job `capitol-layout`: 16 pages × 3 canonical screens + the Atlas at 13 screens × 3 worlds) is
clean. **A visible change now starts in the canvas and is then ported** — the canvases are the visual
spec; this document is the record of what each page shows and where each number comes from. To see
them: run the exporter, then serve `capitol/site/` (docs/runbook.md § "Look at the Capitol on the
home node").

**The Data page, amended 2026-09-12 (D-149).** Recorded feeds are grouped by **asset class** — one
collapsed bar per class (prediction markets · Kalshi · D3; crypto · Kraken · D1; equities · WRDS/CRSP ·
D2), each carrying a health word read from the feeds themselves (recording / partial / late / silent /
off / no feed / ⊘ could not read), its counts and its newest bar, and opening on every feed it records
(Kalshi's grouped by series ticker). The states come from the new `recorder.json` snapshot, which reads
the ArcticDB store directly and ages each feed against the QC audit's own tolerances; the nightly report
remains the fallback on a machine that cannot see the store, and says so. **Equities is a declared class
with no feed on purpose**: there is no recorder for D2 and there should not be one — WRDS is queried when
a study runs — and the honest-empty rule says the class must still appear and state that.

**The Data page, amended again 2026-09-12 (D-154): equities shows its research datasets.** Where the
other classes show feeds, equities shows what District 2 holds an academic licence to *query* — read
from the new `datasets.json` snapshot, which is built from `docs/wrds.md`'s own library table and the
Present/Absent verdict its preflight wrote. The class bar carries a **RESEARCH** tag (a calm violet
marker, deliberately not one of the health colours) whose title says what it means: *this data is
queried for research and is never traded on*. Its state word is its own — **"not recorded"** — because
a research class is neither recording nor silent, and a health word would be a claim about a feed that
does not exist; `viewmodel.js` gives it that word directly instead of running `classHealth`, so it never
enters the recording health counts and is unaffected by whether the recorder can be read at all.
Opening the bar lists each dataset with its label, state, coverage, licence line and the sentence that
says it plainly: *queried at research time, never recorded — District 2 is paper-only by design*.

Each dataset carries one of three states, kept apart for the same reason `empty` and `unavailable` are:
**ready** (a machine-local artefact proves the query runs — today, the D2 membership table the universe
loader writes), **licensed** (credentials are configured here and nothing has been pulled yet) and
**could not look** (no WRDS credentials on this machine — the state in CI and on the droplet, and never
a claim that the dataset is unlicensed). Every row also states the D2 holdout RULES §1 fixes
(2024-07-01 → 2026-06-30), which `districts/d2/wrds_source.py` refuses *before any SQL is sent*.

**Where the numbers come from, and what can never appear.** The WRDS licence is academic — research
only, no redistribution (D-142) — and `datasets.json` is published. So coverage on this page is
**counts and date spans exclusively**: listing intervals, distinct tickers, how many carry a delisting
date, and the first and last listing dates. **No CRSP row, ticker, symbol or permno appears anywhere on
this page or in the snapshot behind it**, the schema closes the `coverage` object so an added key cannot
smuggle an identifier through, and `tests/capitol/test_research_datasets.py` builds the snapshot over a
table of recognisable tickers and asserts none of them reaches the JSON.

**Every page updates itself, amended 2026-09-12 (D-153).** The operator opened the Capitol,
read "snapshot 31 minutes ago" and asked for a page that keeps up on its own. It now does, on
both halves. In the browser, `boot.js` re-reads the page's snapshot files every **30 seconds**
and re-renders through the same `pageMarkup()` path the first render used — the renderers are
pure functions of (snapshots, now), so the age line counts up by itself and no renderer had to
learn that time passes. A tick is skipped, and tried again on the next one, while the reader is
mid-interaction (a pointer down, focus in a control) or the tab is in the background, where the
page stops polling entirely until it is looked at again; everything the reader has opened,
filtered, typed or scrolled is captured and put back around the swap, and anything that could
*not* be put back postpones the refresh rather than being closed behind them. The swap is
silent: the Atlas's one-shot arrival (D-147) is suppressed on a refresh, because a refresh is
not an arrival. On the disk side, `tools/serve_capitol.py --every N` re-runs the exporter on a
cadence into the directory it is serving, building each export in a staging directory and moving
it into place so a half-written file is never served. **Three cadences, stacked, and a page is
never fresher than the one below it**: the recorder writes continuously; the export runs every
10 minutes (the droplet's `commonwealth-capitol-export.timer`, and `--every 600` on the home
node); the page re-reads every 30 seconds. When a re-read fails or a snapshot stops parsing, the
last good render stands and a small **separate** indicator says so — `auto-refresh · refresh
failed — showing the last good snapshot`. That indicator reports the page's own polling and
never the data's age: the freshness banner remains the single statement about how old the
snapshot is, and the two are worded so they cannot be read as each other.

## How the hand-off works

1. **Brief** (this file): the integrator and operator agree the section for a page.
2. **Design**: the operator opens Claude Design with the section text as the prompt and the
   constraints below; produces desktop and phone artboards, *including the empty states*.
3. **Hand-off**: the operator uses **"Send to Claude Code Web"** on the canvas (seeds the design
   files into the session), or shares the canvas link / exports PNG/PDF here.
4. **Build**: the integrator implements it in `capitol/site/` — vanilla HTML/CSS/JS, inline SVG,
   deterministic, tested — and the exporter grows whatever snapshot the page needs.
5. **Review**: the operator opens it on the phone over Tailscale; differences are logged as
   operator ideas in `docs/visual-layer.md`.

## Constraints every design must respect (paste these into Claude Design)

- **Dark-first design system**, tokens in `capitol/site/css/capitol.css`: background `#07090e`,
  panel `#0d111a`, raised `#121826`, lines `#1e2532`, ink `#e9edf5` / dim `#98a3b9` / faint
  `#616d85`, gold `#d9b46a` (chrome, titles), ok `#57c98a`, bad `#e2635f`, accent `#e08a4c`.
  Serif caps (Iowan Old Style / Palatino stack) for titles and node labels; system sans for UI;
  monospace for numbers and provenance.
- **Every number carries its source and as-of age.** No number without a stamp; no error bar,
  no ship (SPEC §15).
- **Backtest and live are never shown in the same figure**; paper (Bench) and live (Village) are
  labelled and never summed into one headline.
- **Honest-empty**: an empty state names the milestone that fills it ("awaits trial #1"), never a
  zero dressed as data. Dead is as visible as alive.
- **Read-only, credential-free**: no button changes system state; the only server-side component
  is the Quantbot proxy (D-131). No CDNs, no frameworks, no external fonts.
- **Deterministic layout**: the same snapshot always draws the same picture; motion is
  opacity/glow only and respects reduced-motion.
- **Phone-first**: every page works at 390px wide; the Quantbot box becomes a bottom sheet.

## Global elements (on every page)

- **Header**: brand "COMMONWEALTH", page name, freshness stamp (`as of <UTC> · git <sha>`), a link
  back to the Atlas.
- **Quantbot chat box** (bottom-right; operator, 2026-09-06): collapsed to a pill until opened;
  opens to a ~340×400 panel; every factual answer shows `source · as of`; state "not connected"
  when the Steward is down; chat input is a question, never a command (D-019). Bottom sheet on
  phones.
- **Health chip**: green/amber/red from `VM.incidents()` (D-125), links to Data → Incidents.

## 1. The Atlas (landing page) — `index.html` (BUILT 2026-09-10, D-141; the old Arena Map lives on at `arenamap.html`)

**Purpose**: orient in three seconds, then go somewhere. **Must show**:
1. **The dial** at the centre of the page, with the words **"COMMONWEALTH ATLAS" together along the top of its ring** (operator, 2026-09-07). Needle follows the cursor (red glow at rest);
   purple flash on a click that hits nothing; blue on a hit, then navigate. Touch devices: slow
   sweep between destinations; keyboard focus turns the needle.
   **Centre reading = money in the system** (operator, 2026-09-07): the total equity of the
   trading accounts (deposits plus live trading P&L after fees and slippage, marked to market),
   green if the system is up all-time, red if down, neutral at zero. **To its right, smaller: the
   all-time up/down** (equity minus deposits minus *running* costs). **Click → breakdown**:
   deposited · trading P&L (live, after costs) · running costs (VPS, data, operations API spend) ·
   all-time up/down. **Building costs are excluded by definition** (Claude Code sessions, the
   operator's subscription); the Ledger gets a `building` vs `running` split so the exporter can tell
   them apart. **Paper P&L never appears on the dial** — it lives on Testing and Trading (operator
   answer, 2026-09-07). Today's honest values: $0.00 in the system (RULES §6: no deposit until Phase
   4 acceptance), ±$0.00, running costs −$6.
2. **Seven destinations** on a ring (operator, 2026-09-06): Trading · Testing · Research ·
   Graveyard · Cryochamber · Data · Ledger. Filled disc = real content today; dashed = names what
   lights it. Costs folded into Data; Rules folded into Research; Quantbot is the chat box.
3. **The scoreboard** (top-left): active strategies — name or one line on the left, PnL on the
   right; **profitable rows green, losing rows red**, updating with price movements (marks from the
   venue's public feed while a pod is live; snapshot cadence otherwise — see data contract);
   **click a row → dropdown of its open positions**; **"All transactions →" button** → Trading page
   filtered to that strategy; **filter chips**: All · Live · Paper · by district · by strategy.
   Empty: "No strategy is trading or shadow-trading yet"; backtest numbers never appear here.
4. Freshness stamp and health chip (global).
**Phone**: scoreboard collapses to its header line; ring fills the width; dial reading stays
readable at 30px.

## 2. Trading — Victors' Village & the Bench — `trading.html` (BUILT 2026-09-10, D-141)

**Purpose**: what is at risk, what it is making, why the gap. **Must show**:
1. Positions table per strategy: instrument, side, size, entry, mark, unrealized, age. Live and
   paper in separate sections, never one table.
2. **Attribution per fill** (SPEC §12): predicted vs realized for gross alpha, fees, slippage,
   funding, net — every gap with its written explanation. This is the flagship artifact.
3. **All-time / all transactions** with filters (strategy, district, **asset class**, live/paper,
   date range) — the page the scoreboard button opens (operator). The asset-class group was added
   2026-09-12 (D-154) so this page and the Data page name the world identically: its options come
   from the same `asset_classes` table in `rules.js`, via the exported `assetClassFor(venue,
   channel)` that the Data page's feed grouping also calls — one mapping, two callers. Its filter
   *values* are the class ids that function returns, not the display labels, so a transaction row
   can be tagged straight from it with nothing in between to drift. **District and asset class are
   separate axes and are labelled so they cannot be read as one** (a district is an organisational
   unit; an asset class is what is traded — D3 is prediction markets *today*, which is not the same
   claim). Equities carries the RESEARCH tag here too, because nothing traded will ever appear under
   it. The rail describes the world, so every declared class shows in all three data worlds; there
   are no transaction rows yet (no pod is live), so the rail is operable but filters nothing, and
   the row-side `data-class` attribute belongs to whoever builds the transaction row renderer.
4. Risk: limits vs usage (gross, per-name, daily loss), staleness state, kill-switch state,
   reconciliation status — displayed, never controllable from here.
5. Equity curve, live vs paper as two charts (one axis each; never dual-axis).
**Empty**: "No pod is live. First pod arms after Phase 4 acceptance (human-approved, D-016)." That
sentence is the *nothing-exists-at-all* state; "transactions exist but none matches this filter" is a
different fact and gets its own line (`.sb-empty--filter`, written by `applyFilters`), so the two are
never blurred.

## 3. Testing — the Arena & the Gauntlet — `testing.html` (BUILT 2026-09-10, D-141; `gauntlet.html` kept as a legacy view)

**Must show**: each judged tribute's eight gates with PASS/FAIL/COND; **raw Sharpe next to
deflated Sharpe with N**; PBO; plateau; regime table; Prosecutor/defence memo links; sweep cell
count; the holdout status ("not run" until graduation). Global trial counter prominent.
**Per alive tribute (D-137, C22)**: "N at judgment · bar then · bar today · still clears?" — the bar
rises for everyone as N grows, and an early pass is not permanent; show it, never hide it.
**Empty**: "Awaits trial #1 (T-0002)." Never show a synthetic run as a result.

## 4. Research — tributes, hypotheses, rules — `research.html` (BUILT 2026-09-10, D-141; reads `registry.json`)

**Must show**: the slate of twelve hypotheses with district, predicted sign and status (registered ·
in arena · judged · cryo · graveyard); the tribute roster with mechanism paragraphs verbatim; the
pre-registration record: RULES §1 holdout summary and the amendment list with dates (folded from
Rules); and **the waiting room** (D-135): Mentor drafts not yet promoted, ranked by the promotion
rubric, each showing what promoting it would cost (N → N+1 and the bar that implies) — display only;
promotion itself happens through intake. **Empty**: the waiting room is empty until the Mentors run;
the rest of the page has real content today (twelve hypotheses, five drafts, six amendments).

## 5. Graveyard — `graveyard.html` (BUILT 2026-09-10, D-141; `killwall.html` kept as a legacy view)

**Must show**: every dead tribute as a stone: cause of death (lookahead · no mechanism · failed
holdout · PBO · leakage · shadow_refuted · other), date, N at death, link to the Prosecutor memo.
Filter by cause. **Empty**: "No deaths yet. The first verdict lands with trial #1."

## 6. Cryochamber — `graveyard.html#cryochamber` (BUILT 2026-09-10, D-141; a tab on the Graveyard page)

**Must show**: frozen tributes with their machine-checkable revival predicates and a **gauge of
distance to revival** per predicate (e.g. maker fee 25 bps vs the 2 bps threshold); the Warden's
last evaluation time. **Empty**: "Nothing frozen. H11 is pre-registered to arrive here (RULES
Amendment 6)."

## 7. Data — Cornucopia, QC, costs & calibration — `data.html` (BUILT 2026-09-10, D-141; folds the cockpit, calibration, fill-sim and safeguard views)

**Must show**: recorder heartbeat and the continuity clock; coverage per feed (rows, first/last,
gaps); QC verdict with the incident list and each incident's fix (D-125); the calibration decision
trail (Amendment 4 → 5) and fill-sim validation scores — the costs content folded in (operator).
**Empty**: never — the recorder has content; when it is down the page says so, red.

## 8. Ledger — `ledger.html` (BUILT 2026-09-10, D-141; reads the extended `spend.json`)

**Must show**: spend by month and category (LLM, infra, data, fees); the standing subscriptions
table; the **D-012 gauge** (LLM spend vs the $100/month × 3 hardware gate); the operating-cost
line that feeds the dial's breakdown. **Empty**: never (the VPS costs $6/month).

## Later page (designed after the seven): Strategy detail

All-time record of one strategy: transactions, positions history, attribution history, its gates
and verdict, its manifest. Reached from the scoreboard button and from Research.

## Data contract (what feeds what, how fresh)

| Page element | Source | Freshness |
|---|---|---|
| Dial reading, breakdown | Village attribution + Bench ledger (Phase 5/6) + `ledger/` | exporter run (minutes); operating costs monthly |
| Scoreboard marks | **Decided 2026-09-07: option A — the browser listens to the venues' public price feeds** (Kraken public WebSocket, Kalshi public REST), data-only, no keys; positions come from the snapshot, marks from the venue; the rule text in `docs/visual-layer.md` gains this stated exception (D-136). **Plain version**: today the page only ever reads files from its own server, refreshed every few minutes. To make rows tick with prices, the page in the browser would also listen to the exchange's *public* price feed (the same feed any free chart site uses; no login, no keys) and revalue open positions locally. That is the "live-marks exception" — one extra read-only connection to a public source. Alternative without it: the server refreshes the snapshot every ~10 s. Operator to choose. | seconds (live) / minutes |
| Positions, transactions | Supabase `fills`/`allocations` via the exporter | minutes |
| Gates, verdicts, N | MLflow + Supabase `verdicts` via the exporter | minutes |
| Recorder, QC, incidents | `ops/vps-status`, `data/qc` | 2 min / nightly |
| Quantbot answers | Hermes over the same-origin proxy | live, cited |

## Open design questions for the operator

1. ~~Dial breakdown: paper P&L?~~ Answered 2026-09-07: paper P&L only on Testing/Trading.
2. Scoreboard filters: chips above the list, or a single dropdown?
3. Cryochamber: its own page, or a tab inside Graveyard ("the dead and the frozen")?
