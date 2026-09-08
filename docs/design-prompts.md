---
title: "Claude Design prompts — copy, paste, refine"
date: 2026-09-07
type: how-to
status: living
related: [docs/capitol-pages.md, docs/visual-layer.md, D-136]
---

# Claude Design prompts — copy, paste, refine

*For the operator. Each block below is a complete prompt: paste one into Claude Design, get two
artboards (desktop + phone), click elements to adjust, then share the canvas link or export PNGs
here. One page per prompt. Start with the first two.*

## How to use Claude Design (five steps)

1. Open Claude Design and start a new canvas.
2. Paste **Prompt 0 (the rules)** first, then **one** page prompt in the same message.
3. Ask for exactly two artboards: desktop 1440×900 and phone 390×844, and for the **empty state**
   of every data element (the platform has little live data today, so the empty state is what you
   will actually see first).
4. Refine by clicking: move, resize, retype labels. Do not add data the platform does not have —
   every number must be able to name its source.
5. Share the canvas link (or export PNG/PDF) in this chat. I build it in the Capitol and you review
   it on your phone over Tailscale.

## Prompt 0 — the rules (paste before every page prompt)

```
You are designing pages for "The Commonwealth", a dark, serious research-and-trading platform
that runs in a browser on desktop and phone. Rules that must hold in every design:
- Dark-first palette: background #07090e, panels #0d111a, raised panels #121826, hairlines
  #1e2532, text #e9edf5 (dim #98a3b9, faint #616d85), gold #d9b46a for titles and chrome,
  green #57c98a = profitable/ok, red #e2635f = losing/bad, orange #e08a4c = accent/prototype.
- Type: serif small-caps with wide letter-spacing (Palatino/Iowan Old Style) for titles and
  labels; system sans for UI text; monospace for numbers and "source · as of" stamps.
- Every number shows a tiny stamp beneath or beside it: "source · as of <time>".
- Never show a backtest number next to a live number; paper (shadow) results are labelled
  "paper" and never summed with live money.
- Empty states are honest and specific: say what milestone fills them ("awaits trial #1"),
  never fake data.
- Read-only: no button changes anything in the system.
- A small chat pill "Quantbot" sits bottom-right on every page; it opens to a ~340×400 panel
  (a bottom sheet on phone).
- Phone-first: everything works at 390px wide.
Produce two artboards: desktop 1440×900 and phone 390×844. Show the empty state of every data
element, and one "populated" variant only where I explicitly ask for it.
```

## Prompt 1 — the Atlas (landing page)

```
Design the landing page, called the Atlas.
CENTRE: a circular dial with 72 tick marks; the words "COMMONWEALTH ATLAS" run together along
the top of the ring in gold serif caps. Inside the dial: a large number = "money in the system"
(total equity of the trading accounts), green if the system is up all-time, red if down, neutral
grey at $0.00; to its right, smaller, the all-time up/down (e.g. "+$0.00"). A red glowing needle
points from the dial's centre toward the mouse cursor. Clicking the number opens a small
breakdown panel beside the dial: Deposited · Trading P&L (live, after fees & slippage) · Running
costs (VPS, data, operations API) · All-time up/down. Today: $0.00 deposited, no trades, running
costs −$6.
AROUND THE DIAL: seven destinations on a ring, each a small gold medallion with a serif-caps label
and a one-line subtitle: TRADING (Village & Bench · positions, attribution), TESTING (Arena &
Gauntlet · eight gates, verdicts), RESEARCH (tributes, hypotheses, rules), GRAVEYARD (the kill
wall · causes of death), CRYOCHAMBER (frozen, with revival predicates), DATA (recorder, QC, costs
& calibration), LEDGER (spend & the hardware gate). Destinations with real content today
(Research, Data, Ledger) are filled discs; the rest are dashed hollow rings whose subtitle names
what lights them.
TOP-LEFT: a "Scoreboard" card: filter chips (All · Live · Paper · D1 · D3); rows with the strategy
name and a one-line description on the left and its PnL on the right, green if profitable, red if
losing; a row expands to show open positions and an "All transactions →" button. Today: five
draft strategies with "no record" on the right and a footer that says no strategy is trading or
shadow-trading yet.
BOTTOM-RIGHT: the Quantbot pill.
Phone: the scoreboard collapses to its header line; the ring fills the width.
```

## Prompt 2 — Trading

```
Design the Trading page (Victors' Village & the Bench).
Sections, top to bottom: (1) Positions per strategy — instrument, side, size, entry, mark,
unrealized, age — in TWO separate blocks, "Live" and "Paper", never one table. (2) Attribution
per fill: a table with rows Gross alpha, Fees, Slippage, Funding, Net and columns Predicted,
Realized, Gap, Explanation. (3) All-time transactions with filters: strategy, district, live/paper,
date range. (4) Risk: limits vs usage (gross, per-name, daily loss), staleness state, kill-switch
state, reconciliation status — displayed, not controllable. (5) Two equity curves, live and
paper, each on its own axis.
Empty state today for every block: "No pod is live. The first pod arms after Phase 4 acceptance
(human-approved)."
```

## Prompt 3 — Testing

```
Design the Testing page (the Arena & the Gauntlet). Show the global trial counter N prominently.
For each judged strategy: eight gates in order (LLM audit, purged CV, Deflated Sharpe, PBO, regime
splits, plateau, Prosecutor, holdout) as PASS/FAIL/COND chips; raw Sharpe NEXT TO deflated Sharpe
with N; the sweep-cell count; links to the Prosecutor and defence memos; holdout "not run" until
graduation. For every strategy that is alive, a small four-part line: N at judgment · bar then ·
bar today · still clears (yes/no) — the bar rises for everyone as N grows and an early pass is not
permanent. Empty state today: "Awaits trial #1 (T-0002)." Never show a synthetic run as a result.
```

## Prompt 4 — Research

```
Design the Research page. Three sections: (1) the slate of twelve pre-registered hypotheses with
district, predicted sign and status (registered · in arena · judged · cryo · graveyard);
(2) the tribute roster — id, name, family, district, status, and the mechanism paragraph shown
verbatim; (3) the rules record — the locked holdout summary and the list of dated amendments
(1–6). This page has real content today: twelve hypotheses, five draft tributes, six amendments.
```

## Prompt 5 — Graveyard and Cryochamber

```
Design the Graveyard (a wall of stones, one per dead strategy: name, date, cause of death from
{lookahead, no mechanism, failed holdout, PBO, leakage, shadow_refuted, other}, N at death, memo
link; filter by cause) and, as a second tab or page, the Cryochamber (frozen strategies with
their machine-checkable revival predicates and a gauge of distance to revival, e.g. "maker fee
25 bps vs 2 bps threshold"; the Warden's last check time). Empty states: "No deaths yet — the
first verdict lands with trial #1." and "Nothing frozen. H11 is pre-registered to arrive here."
```

## Prompt 6 — Data and Ledger

```
Design the Data page (recorder heartbeat and continuity clock; coverage per feed: rows,
first/last, gaps; QC verdict with an incident list where each incident expands to its fix; the
cost-calibration decision trail and fill-simulation validation scores) and the Ledger page (spend
by month and category: LLM-run, infra, data, fees; the standing subscriptions table; a gauge of
LLM spend against the $100/month × 3 hardware gate; the running-cost line that feeds the Atlas
dial). Both pages have real content today.
```

## Connecting Claude Design to Claude Code, and the outside design skills (2026-09-08)

*Operator's two questions: should Claude Code be connected to Claude Design via the "Use Claude
Code to upload your components" dialog (`/design-sync`)? And which of the design skills from the
"Insane Claude Design Skills You Need To Actually Build Beautiful Sites" video should we use?*

### 1. `/design-sync` — yes, but not by pointing it at the repo today

What the dialog does: it reads a **design-system package** (design tokens + React components) from
a folder on your machine and uploads preview cards into a Claude Design *design system* for the
org. After that, every design you make in Claude Design starts from the real palette, type and
components instead of from Prompt 0's description of them. That is worth having.

What it would find in our repo today: nothing it recognises. The Capitol is vanilla HTML/CSS/JS by
decision (D-118): one token file, `capitol/site/css/capitol.css`, and no React components. And it
cannot be run from a remote session at all — it needs an interactive Claude Code on your machine
(the dialog says so; the remote tool confirms it).

The path: the integrator builds a small **design-system bundle** — plain HTML preview cards (the
format the sync actually uploads) for Colors, Tones (ok / warn / bad / live / empty / unavailable /
hollow, each meaning exactly one thing), Type, Spacing, and the components the prototype already
has (scoreboard row, chips, destination node, the dial, the chat box, the toast, buttons, the
provenance line under every number). Then, on the home node:

```
cd ~/Commonwealth/capitol/design-system && claude
```

and type `/design-sync` yourself at the prompt. Roughly an hour of build on the integrator's side,
one command on yours. Sequence: it is not needed for the first Atlas artboards (Prompt 0 covers
them); it pays from the second page onward and for anyone else who designs for the project.

Hand-off in the other direction: when a design is done in Claude Design, use **"Send to Claude
Code Web"** on the canvas — it seeds the design files into the Claude Code session, which is
better than a link or a PNG.

### 2. The skills from the video — read from their source texts, judged against our rules

*Correction, 2026-09-08: the video's actual roster is the seven collections in the next section (the
operator supplied the links). The five below came from the creator's written guide; the verdicts on
them stand.*

The video could not be watched from this environment; the creator's companion guide names five:
Anthropic `frontend-design`, Vercel `web-design-guidelines`, "Taste Skill", `ui-ux-pro-max`, and
Anthropic `artifacts-builder`. Three primary `SKILL.md` texts were read. First, one fact that
changes how to use any of them: **Claude Design does not run Claude Code skills.** Skills act when
Claude Code writes the HTML/CSS. So they belong to the *build* step, not the canvas step.

| Skill | What it is | Verdict for the Capitol |
|---|---|---|
| **`frontend-design`** ([anthropics/skills](https://github.com/anthropics/skills)) | Anthropic's taste-and-process skill: ground the design in the subject, plan a compact token system, **critique the plan against the generic AI defaults before building**, spend boldness in one place, write real copy, treat empty states as "an invitation to act" | **Adopt** for every page build. It matches the Capitol's doctrine (one memorable element — the dial; honest-empty states). One caveat: its list of "AI tells" includes things the Capitol chose on purpose (near-black ground, monospace for data, small-caps labels). The skill says the brief's words win, so Prompt 0 must state those as choices — and it is a fair prompt to drop the ones that are decoration (a "→" on every button, dot-joined meta strings) and keep the ones that carry information (mono = tabular numbers, hollow = empty) |
| **`web-design-guidelines`** ([vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills)) | An **audit**: reviews UI code against Vercel's Web Interface Guidelines (focus rings, contrast, touch targets, reduced motion, form errors) and prints `file:line` findings; fetches the rule list from Vercel's repo at run time | **Adopt** as the last step on each built page, never as a generator |
| **`ui-ux-pro-max`** ([nextlevelbuilder](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)) | A searchable database (styles, palettes, font pairings, 119 UX rules) plus a generator that writes a `design-system/MASTER.md` into the project | **Reference only.** We already have a design system (`capitol.css`, validated palette); its generator would create a second source of truth. Its UX checklist (4.5:1 contrast, 44 px targets, no hover-only, reduced motion) is good, and the Vercel audit covers most of it. Do not let it write into the repo |
| **`artifacts-builder`** (anthropics/skills) | Scaffolds React + Tailwind + shadcn artifacts | **Reject** for the Capitol: D-118 is vanilla static, no build, no CDN. Pages made this way could not ship |
| **"Taste Skill"** | Repo not identified with confidence | **Do not install** anything whose `SKILL.md` we have not read. A skill is instructions that run in your Claude Code with your permissions |

Where to install the two adopted skills: in the Claude Code on the machine that builds the pages
(the integrator applies `frontend-design`'s two-pass process by hand already — its text has been
read — and the Vercel audit runs on `capitol/site/*.html` before each page is called done). They
do not go into the repo's `.claude/skills` unless the operator wants them project-wide.

**The pipeline, in one line**: Claude Design (Prompt 0 or the synced design system) decides the
layout → "Send to Claude Code Web" hands it over → `frontend-design`'s process guides the build in
`capitol/site/` → `web-design-guidelines` audits it → you review it on the phone.

## The seven skill collections from the video, read from source (2026-09-08)

All seven repos were cloned and their `SKILL.md` files read (not the video, which is blocked here).
All seven are MIT-licensed. Verdicts are against the Capitol's rules: vanilla static site, no CDN,
no framework, no external font or asset (D-118); honest-empty states; every number with provenance;
one meaning per tone; dark-first by decision.

| Collection | What is in it | Take | Leave |
|---|---|---|---|
| **Emil Kowalski `skills`** ([repo](https://github.com/emilkowalski/skills)) — 12 skills, Vercel/Linear pedigree | A motion discipline: `animate` (first question: *should this animate at all?* — a frequency table; keyboard-triggered and 100+/day actions never animate; exact curves and durations; reduced motion ships with the animation), `review-animations` (ten standards, UI under 300 ms, `ease-out` on entrances), `find-animation-opportunities` (read-only, rejects most candidates), `emil-design-eng` (the philosophy, with a Before/After review table) | **Adopt** `animate` + `review-animations` for the Capitol's few motions (needle, node glow, toast, chat box, scoreboard rows). It will ask whether the live-node "breathe" glow should animate at all — a fair question | `ask-sonner`, `pick-ui-library`, `animate-expo`, `write-swift` (React/RN/Swift) |
| **Jakub Krehel `skills`** ([repo](https://github.com/jakubkrehel/skills)) — 11 skills, interfaces.dev | `better-typography` (type scale, `font-variant-numeric: tabular-nums`, wrapping, truncation — our pages are mostly numbers), `better-ui` (exact values: press scale 0.96, transition only what changes, concentric radii), `better-accessibility` (native elements first, visible focus, two walks: keyboard-only then screen reader), `better-colors`, `better-layout`, `better-writing`, `better-interface` (one combined review), `interface-review` (reviews a diff), **`break`** (renders one component in *every* state on a temporary page), `variant` (three deliberately different versions behind a picker) | **Adopt — the best fit of the seven.** `break` is the honest-empty proof: every element rendered as empty, unavailable, stale, live, side by side. `better-interface` is the review before a page is called done. Tailwind/React are mentioned but every rule has a plain-CSS form | nothing |
| **tastemaker** ([repo](https://github.com/codeswithroh/tastemaker)) | Generates a palette and type pairing per project, locks it in `.tastemaker/style-lock.md` (+ `decisions.log`, `~/.tastemaker/profile.md`), then **sources real assets**: icons from api.iconify.design, photos from Pixabay/Openverse, components from shadcn registries (KokonutUI, Watermelon, bklit), GSAP/anime starters from cdnjs/jsdelivr. 29 scripts. Has an `audit` mode (`anti_slop_scan.py`, `check_contrast.py --matrix`) | **Reference only; not for the Capitol.** Its whole method — derive a style, fetch assets, pull registries — is what D-118 forbids, and its style lock would be a second source of truth beside `capitol.css`. Its contrast-matrix script is a decent second validator | everything that writes into the repo or reaches the network |
| **garden-skills** ([repo](https://github.com/ConardLi/garden-skills)) — 5 skills | Four are off-topic (web-video presentation, GPT-Image-2, knowledge-base retrieval, article layout; Chinese-language). `web-design-engineer`: HTML/CSS/JS/**React**, "the bar is *stunning*, not functional", style recipes (Linear, Aesop, MUJI), brand-asset protocol, verify-facts-first | **Skip.** Its premise is the opposite of the Capitol's (ours: every number carries provenance; honest before stunning), and it reaches for React and CDNs | all |
| **elaya `ai-design-skills` / landing-page-design** ([repo](https://github.com/elayadesign/ai-design-skills)) | A conversion landing-page system: one offer → one audience → one action; intake; above-the-fold recipe (headline, subhead, CTA, proof, hero); then a strict visual system | **Skip for now.** None of the eight Capitol pages is a pitch. The one landing page this project will ever have is the public "about" page at Phase 8 — read it then | all, until Phase 8 |
| **Meng To `Skills`** ([repo](https://github.com/MengTo/Skills)) — 132 skills: 81 web-design recipes, 20 game dev, 19 Codex workflows, 1 UI, 2 media | The three that matter are in `agent-skills/ui/`: **`no-ai-design-slop`** (a passive gate: "slop is a choice made by reflex, not for the product"; hierarchy before labels; *do not manufacture proof*; honest placeholders; a removal test for every suspect element), **`audit-ai-design-slop`** (evidence-backed, no score, never re-prescribes a font or palette), `design-first-ui-prompting` (a prompt skeleton: GOAL / FORMAT / LAYOUT / … — what Prompt 0 already is) | **Adopt** the two slop skills: one runs while building, the other reviews screenshots. Their "product truth" rule is our doctrine in a designer's words | the 81 effects and themes (WebGL lasers, Three.js scroll worlds, glass clocks, green-tech systems): libraries and looks the Capitol cannot ship |
| **Owl-Listener `designer-skills`** ([repo](https://github.com/Owl-Listener/designer-skills)) — 111 skills in 8 plugins, marketplace install | Team-scale design practice: research, ops, strategy, systems, interaction, prototyping, UI, and **`visual-critique`** (7 skills: hierarchy, typography, colour, composition, density, affordance, brand consistency — each returns Observation / Problem / Fix with pass · minor · major). Runtime scripts are repo maintenance only; nothing reaches the network | **Adopt the `visual-critique` plugin** as the review lens for a Claude Design artboard or a built page (it is written for critiquing a rendered screen). Reference `ui-design/data-visualization` and `dark-mode-design` (basic, but sound) | research, ops, strategy, toolkit plugins (design-org process) |

**The pipeline with these seven (replaces the earlier one-liner):**

1. **Decide the layout in Claude Design** with Prompt 0 + the page prompt (or, once it exists, the
   synced Commonwealth design system).
2. **Build in Claude Code** with `no-ai-design-slop` running as the gate, Anthropic
   `frontend-design`'s two-pass process, `animate` for any motion, `better-typography` and
   `better-ui` values.
3. **Prove the states**: `break` renders every element in every state (empty, unavailable, stale,
   paper, live) on one page — the honest-empty language, checked visually.
4. **Review**: `better-interface` on the diff, `review-animations` on the motion, then
   `audit-ai-design-slop` and `visual-critique` on screenshots (desktop and phone).
5. You review on the phone over Tailscale.

Where they live: the integrator clones the four adopted repos into the session scratchpad at each
build session and reads the adopted `SKILL.md` files from source; nothing is vendored into this repo
(the collections update weekly; a copy would go stale). Installing on the home node is **optional**
and only useful if you want to run the review skills yourself. If you do, this is the block (home
node, one line, expected output: the list of installed skill folders):

```
mkdir -p ~/.claude/skills && cd /tmp && rm -rf ds-emil ds-jakub ds-meng && git clone -q --depth 1 https://github.com/emilkowalski/skills ds-emil && git clone -q --depth 1 https://github.com/jakubkrehel/skills ds-jakub && git clone -q --depth 1 https://github.com/MengTo/Skills ds-meng && cp -r ds-emil/skills/animate ds-emil/skills/review-animations ds-emil/skills/find-animation-opportunities ds-jakub/skills/better-* ds-jakub/skills/interface-review ds-jakub/skills/break ds-meng/agent-skills/ui/no-ai-design-slop ds-meng/agent-skills/ui/audit-ai-design-slop ~/.claude/skills/ && ls ~/.claude/skills
```

Owl-Listener's collection installs from inside Claude Code instead (home node, inside `claude`,
then choose **visual-critique** under `/plugin` → Discover):

```
/plugin marketplace add Owl-Listener/designer-skills
```

## Making your own design system (operator question, 2026-09-08)

*"Can I also create my own design system for this app so it matches exactly what I want?"* Yes,
and it is the right way to do it. Two things are true at once:

- **Claude Design can hold a design system natively** (the "Design systems" pane in your
  screenshot — colour + type pairing, components, animation). You do not need `/design-sync` for
  that: create one in the app, name it **Commonwealth**, set it as the org default, and every canvas
  you make starts from it. Start it from the Capitol's current tokens (paste-able below) and then
  change whatever you want.
- **The shipped site has exactly one source of truth: `capitol/site/css/capitol.css`.** Whatever you
  decide in Claude Design becomes a dated change to that file, made by the integrator, and recorded
  (D-118 fixed the current choices, so changing them is a decision, not a drift). Then the prototype
  and every page follow. The `/design-sync` bundle, when built, keeps the two mirrored automatically.

Three things to know before you change them, so "exactly what I want" does not collide with a rule
that is there for a reason:

1. **Meanings are not styling.** The seven tones each mean one thing everywhere (ok, warn, bad,
   live, empty, unavailable, hollow): you can change their colours, but not merge two meanings into
   one colour — `empty` (the source works, holds nothing yet) and `unavailable` (we could not look) must
   stay distinguishable, and `hollow` must read as visibly emptier than `filled`.
2. **Dark-first is a recorded choice, not a law.** A light theme is possible, but it needs a
   decision and a full second palette; a half-translated light mode breaks the honest-empty language.
3. **Fonts: system faces only, today** (D-118: no external URL, no `@font-face`). If you pick a
   Google Font in Claude Design, the built site cannot use it under the current rule. Two options:
   choose from faces that ship with macOS/iOS/Windows (Iowan Old Style, Palatino, Georgia, Charter,
   New York, Avenir, Helvetica Neue, SF Mono, Menlo), or ask for an amendment that allows **one
   self-hosted `.woff2` served from our own origin** — that keeps the no-CDN spirit and would be a
   one-line decision. Say which and it is recorded.

Paste this into Claude Design when creating the system (it is the current Capitol; edit freely):

```
Design system: Commonwealth. Dark-first, committed (no light mode).
Background #07090e · panel #0d111a · raised #121826 · line #1e2532 · soft line #161c28.
Text #e9edf5 · secondary text #98a3b9 · faint text #616d85. Accent gold #d9b46a; warm accent #e08a4c.
Tones, one meaning each: ok #57c98a · warn #e2a83f · bad #e2635f · live #57c98a · empty #7f8da8 ·
unavailable #a97ee0 · neutral #8d99b0 · filled #cfd8ea · hollow #55617a.
Needle: rest #ff5a5a · miss #a97ee0 · hit #5aa9ff.
Type: display/headings Iowan Old Style → Palatino → Georgia (weight 500, headline clamp 28–44px);
body system sans 16px; numbers monospace with tabular figures. Radius 10px; gap 20px.
Empty is a state, not a blank: hollow dashed outline + "no record" label. Every number shows its
source and as-of time in small mono text.
```

## Do you need Claude Design at all? (operator question, 2026-09-08)

*"I know it's to make a design system but I don't know how using it will help if I am already
building the platform here. What is the benefit?"*

Honest answer: **it is optional, and for this project the benefit is one specific thing.** Claude
Design is a visual canvas. Its value is not the design system (that is a side feature — `capitol.css`
already is our design system). Its value is that **you can move things by clicking** instead of
describing them in words and waiting for a rebuild. The dial title took three prototype rounds to
land ("top centre" versus "along the ring"); on a canvas you would have dragged it once. It also
shows variants side by side and exports PNGs for anyone else who needs to see the plan.

What it does *not* do: it does not build the platform, run the skills, or know the data. Everything
it produces still comes back here to be built in `capitol/site/`, honestly empty, with provenance.

So the choice is only about how you want to *decide layouts*:

- **Words and screenshots, here** — I publish a prototype (like the Atlas), you react in a sentence
  or a marked-up screenshot, I iterate. Slower per round, nothing to learn, one tool.
- **A canvas you can nudge** — I can publish the same page as a design canvas (the `design` skill in
  this session) that you edit by clicking; or you use Claude Design itself with Prompt 0. Faster when
  the change is spatial ("move this, shrink that").

Recommendation: keep working in words and screenshots for now; ask for a canvas the first time a
page needs spatial back-and-forth. Skip `/design-sync` entirely unless you start designing in Claude
Design regularly — the bundle only pays off then. The installed skills (previous section) are where
the quality lift actually comes from, and they run here.
