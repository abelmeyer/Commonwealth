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
