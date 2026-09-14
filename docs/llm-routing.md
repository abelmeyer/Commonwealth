# Which model runs which LLM job, and what each one is allowed to see

Two separate questions that look like one. **Capability** decides what a model can do
well. **Trust** decides what it may be shown. A free provider that outperforms Haiku earns
harder *work*; it does not earn more sensitive *data*, because the reason free tiers are
restricted here is that they may retain or train on inputs — and that is unaffected by how
good the model is.

Read this alongside CLAUDE.md's tiering (frontier / Sonnet / Haiku) and
`docs/parallel-tracks.md`'s rule that every worker session passes `model` explicitly.

## What OmniRoute actually offers (read from its registry, 2026-09-14, commit `152d951`)

Its providers fall in three groups, and only one of them is a sound place to send this
project's work.

### NOAUTH — "no API key required"

`duckduckgo-web` (DuckDuckGo AI Chat), `cloudflare-playground` (Cloudflare AI Playground),
`codex-app-server`, `opencode`, `chipotle`, `uncloseai`, `aihorde`, plus CLI bridges
(`devin-cli-agentic`, `auggie`, `zcode`).

**Not used here.** Most are unofficial routes into products that are not offered as
programmatic APIs — a chat UI or a playground reached by a client pretending to be a
browser. OmniRoute is honest about the category: its own note on the Kiro provider reads
"⚠️ Kiro ToS prohibits third-party proxy/harness use." A trading system that depends on an
access route the provider has not sanctioned has a dependency that can vanish without
notice, which is a reliability problem before it is anything else.

### APIKEY with a genuine recurring free tier — **this is the group to use**

Your own account, your own key, published quotas, terms that permit programmatic use:

| provider | free tier, as OmniRoute records it | model class |
|---|---|---|
| **Gemini (Google AI Studio)** | "Free tier available through Google AI Studio; current per-model quotas and regional limits apply" | Gemini Flash — long context, strong extraction and summarisation |
| **Groq** | "Free plan: per-model caps (200K tokens/day per chat model) — no payment method on file" | Llama 70B-class, Qwen, Kimi, GPT-OSS — and very fast |
| **Cerebras** | free tier on `inference.cerebras.ai` | Llama/Qwen at high throughput |
| **OpenRouter** | "Free models at $0/token with `:free` suffix — 20 RPM / 200 RPD" | aggregates many of the above |

**Better than Haiku-equivalent: yes, plausibly.** Gemini Flash and the 70B-class open
models on Groq/Cerebras are competitive with or ahead of a small frontier model on
summarisation, extraction, and code-reasoning-at-a-glance, and Groq's latency makes a
triage loop feel instant. Start with **Gemini (AI Studio)** for breadth and context, and
**Groq** for speed; they fail differently, which is useful.

### APIKEY with trial credits only

`$1–$30 on signup`, `$X free credits, 30-day validity`. Not a tier — a sample. Fine for
testing the seam, never something to plan capacity around.

## What the seam needs: nothing

`llmclients/openai_compat_client.py` speaks OpenAI-compatible chat completions and takes
its model from `OMNIROUTE_MODEL`. Every provider above is reachable through OmniRoute on
that one interface, so **choosing a better model is configuration, not code.** Point
`OMNIROUTE_BASE_URL` at the router, set the model, done.

## What a stronger router model unlocks — and what it does not

Because the constraint is data, not capability, a better model widens the *difficulty* of
the jobs, not their *sensitivity*.

**Newly reasonable on a Gemini-Flash / Llama-70B-class router:**

- triaging a CI failure and proposing a patch, rather than only summarising the log;
- drafting a DECISIONS or PROGRESS entry from a diff, for a human to edit;
- a first-pass review of a worker's diff before the integrator reads it;
- summarising a nightly QC report *and* flagging what looks anomalous;
- explaining a manifest-linter refusal in plain language.

**Still off the router at any model quality:**

- `.env`, API keys, anything matching a credential pattern;
- locked-holdout data, in any form, ever (RULES §1);
- unpublished tribute results, verdicts, or Gamemaker statistics — the trial counter's
  outputs are the project's whole product, and a provider that may train on inputs is the
  wrong place for them;
- `cornucopia/`, risk config, execution logic — CLAUDE.md reserves these for the frontier
  tier for correctness reasons that a cheaper model does not fix;
- the strategy implementations in `tributes/`. This one is a judgment rather than a rule:
  the code *is* the intellectual property, and "may be used for training" is a poor fate
  for it. Frontier or Sonnet, on the paid path.

The practical shape: the router does **reading and drafting**, at whatever difficulty its
model can manage. It does not do **deciding**, and it does not see anything that would
hurt to leak.
