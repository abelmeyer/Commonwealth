# Third-party skills vendored here (operator instruction, 2026-09-08; D-139)

All MIT-licensed; each source licence is in `_licenses/`. Copied verbatim from the pinned commit
except for one frontmatter line (`disable-model-invocation: true`) added to the three skills marked
**user-invoked only**, because their descriptions would otherwise auto-trigger on every UI task and
their methods (fetching assets and component registries, React/CDN scaffolding, conversion-page
structure) conflict with the Capitol's rules (D-118). Re-vendor by re-cloning the source at a newer
commit and repeating the copy; do not edit the skill texts in place.

| Skill folders | Source · commit · date | Invocation |
|---|---|---|
| `animate`, `review-animations`, `find-animation-opportunities`, `improve-animations`, `emil-design-eng`, `prototype` | [emilkowalski/skills](https://github.com/emilkowalski/skills) · d23d7f8 · 2026-08-21 | auto (`review-animations` is user-invoked by its author) |
| `better-ui`, `better-typography`, `better-colors`, `better-accessibility`, `better-layout`, `better-writing`, `better-interface`, `interface-review`, `explain-interface`, `break`, `variant` | [jakubkrehel/skills](https://github.com/jakubkrehel/skills) · 267330e · 2026-08-29 | auto (`interface-review`, `break`, `variant`, `explain-interface` user-invoked by their author) |
| `no-ai-design-slop`, `audit-ai-design-slop`, `design-first-ui-prompting` | [MengTo/Skills](https://github.com/MengTo/Skills) `agent-skills/ui/` · 321c769 · 2026-08-29 | auto |
| `critique-visual-hierarchy`, `critique-typography`, `critique-color`, `critique-composition`, `critique-information-density`, `critique-affordance`, `critique-brand-consistency`, `data-visualization`, `dark-mode-design`, `readable-measure`, `design-token`, `motion-system`, `accessibility-audit`, `loading-states`, `feedback-patterns`, `error-handling-ux` | [Owl-Listener/designer-skills](https://github.com/Owl-Listener/designer-skills) · 9a6930c · 2026-09-05 | auto |
| `tastemaker` (incl. `ideagram`, scripts) | [codeswithroh/tastemaker](https://github.com/codeswithroh/tastemaker) · a8136a0 · 2026-09-01 | **user-invoked only** — its scripts reach api.iconify.design, Pixabay, Openverse, shadcn registries and CDNs; run `audit` mode by hand if wanted; never let it write `.tastemaker/` into this repo |
| `web-design-engineer` | [ConardLi/garden-skills](https://github.com/ConardLi/garden-skills) · aaf9a82 · 2026-07-12 | **user-invoked only** — React/CDN-leaning, "stunning over functional" |
| `landing-page-design` | [elayadesign/ai-design-skills](https://github.com/elayadesign/ai-design-skills) · 1c1e97c · 2026-07-29 | **user-invoked only** — for the Phase 8 public page |

Not vendored on purpose: MengTo's 81 web-design effect/theme recipes and 20 game-dev skills (WebGL,
Three.js, GSAP — libraries the Capitol cannot ship), Owl-Listener's research/ops/strategy/toolkit
plugins (design-org process), garden-skills' four non-design skills, Emil Kowalski's React Native,
Swift and Sonner skills.

How they are used on the Capitol (`docs/design-prompts.md`, "The pipeline with these seven"):
build under `no-ai-design-slop` + Anthropic `frontend-design`'s process; `animate` for motion;
`break` to render every state; review with `better-interface`, `review-animations`,
`audit-ai-design-slop` and the `critique-*` set; the operator reviews on the phone. First use:
`docs/design-audit-2026-09-08.md` (the Atlas prototype).


## Operator-installed sets (2026-09-14; D-162) — `bash tools/install_skills.sh`

Nine repositories the operator asked for. They are **not copied into this repo by the agent**:
writing into `.claude/skills/` changes the agent's own instruction surface, and the session
permission classifier refuses that as self-modification — correctly, so the install is a script a
human reads and runs. `--list` prints the sets, no argument installs CORE, `--all` installs
everything. Commits below are what HEAD was when the sets were chosen; the script re-clones at
HEAD, so update this table when you re-run it.

| Repo | Commit (2026-09-14) | Skills | Set |
|---|---|---|---|
| [dietrichgebert/ponytail](https://github.com/dietrichgebert/ponytail) | `356918e` | 6 | CORE — auto |
| [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | `be4e44a` | 25 | CORE — auto |
| [obra/superpowers](https://github.com/obra/superpowers) | `b36e082` | 14 | CORE — auto |
| [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | `cb56ed6` | 24 | CORE — auto |
| [diegosouzapw/OmniRoute](https://github.com/diegosouzapw/OmniRoute) | `152d951` | 47 | **gated** |
| [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify) | `fe66389` | 1 | **gated** |
| [thedotmack/claude-mem](https://github.com/thedotmack/claude-mem) | `40be934` | 30 | **gated** |
| [mechanicianwang/skillspool-find-skill](https://github.com/mechanicianwang/skillspool-find-skill) | `af6236d` | 1 | **gated** |
| [rebelytics/one-skill-to-rule-them-all](https://github.com/rebelytics/one-skill-to-rule-them-all) | `7518a85` | 1 | **gated** |

**Gated** means the script adds `disable-model-invocation: true`, the same mechanism the design
sets above use: the skill is installed and reachable by name, but never fires on a description
match. The reasons are structural, not taste. OmniRoute's 47 are operating instructions for an
LLM-router product — API keys, tunnels, cloud sync, webhooks — and this repo's hard invariants say
secrets live only in `.env`, are never printed, and that nothing routes around a failing check;
skills coaching an agent through key handling should not self-trigger here. graphify clones repos,
runs Whisper and pushes to Neo4j/FalkorDB (the `tastemaker` class: network-reaching tooling, run
deliberately). claude-mem changes how context is carried between sessions, which is a decision to
make on purpose. The two skill-routing meta-skills would be competing for the very selection they
arbitrate.

**The counts above are FILE counts and they overstate the real number.** Most of these repos ship
one skill packaged for a dozen hosts — `impeccable` is 23 copies of a single skill plus a fake
`audit` skill that exists as a fixture for its own test suite; ponytail's six each ship twice
(`skills/` and `.openclaw/skills/`). Counting distinct declared `name:` values and dropping test
fixtures, the nine repos carry **120 skills, not 149**: CORE is **47** (ponytail 6,
addyosmani/agent-skills 25, superpowers 14, impeccable 1) and the gated set is **73** (OmniRoute 47
— genuinely 47 distinct — claude-mem 23, and one each from graphify, skillspool-find-skill and
one-skill-to-rule-them-all). The installer dedupes on `name:` and skips `tests/` paths, so it
installs the distinct set.

The count is still the reason for the split: CORE plus the 38 design skills above is 85
auto-triggering descriptions, and adding the gated 73 would nearly double that field for every
match, including this repo's own `steward` and `babysit`. Selection quality falls as it grows.
