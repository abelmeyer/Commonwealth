---
title: "Decisions inbox — Round 16 W1: the cheap tier may route through OmniRoute"
date: 2026-09-14
status: pending-integrator
branch: claude/w1-omniroute-haiku-tier
related: [D-014, D-012, D-050, D-159]
---

# For the integrator: one DECISIONS.md entry, next free number

Append verbatim (renumber `D-16x` to the next free number). The worker was forbidden from
editing DECISIONS.md (append-point conflict, Round 16 ground rules).

---

**D-16x · 2026-09-14 · The CHEAP tier may route through the operator's OmniRoute router; the mid and frontier tiers stay on Anthropic unconditionally; an unknown cost is recorded as unknown, never as zero.**

Context: the operator installed OmniRoute (github.com/diegosouzapw/OmniRoute), a local LLM
router that exposes an OpenAI-compatible `/chat/completions` endpoint and can forward to
free-tier providers, and wants the project's cheap LLM jobs to run through it to stretch
capacity. CLAUDE.md already tiers the work — frontier for architecture, Gamemaker math,
cornucopia, risk and execution; Sonnet for routine modules; Haiku for the test-runner,
PROGRESS drafting, log summarization and the LLM audit checklist — and `llmclients/` already
maps that to `ModelTier.CHEAP / MID / FRONTIER` with one real adapter, `AnthropicClient`.
The question was how to add a second provider for the cheap tier without weakening any of
the invariants the first adapter was built around: OFF by default, key in the environment
only, nothing repaired, every call in the ledger, zero write access to capital.

**(1) Which tier routes, and why it is a structural split, not a flag.** Only
`ModelTier.CHEAP` can ever be built as the new `OpenAiCompatClient`; `factory.ROUTED_TIERS`
is a frozen one-element set and is deliberately not configurable. Options considered:
(a) a per-tier `LLMCLIENTS_<TIER>_PROVIDER` setting — rejected: it makes routing the
Prosecutor or verdict synthesis through a free-tier provider a one-line `.env` edit, which
is the wrong shape for a decision about where unpublished results go; (b) route everything
and trust the operator's OmniRoute rules — rejected for the same reason, from the other
side; (c) **chosen**: the tier is the boundary. **The reason the frontier tier stays on
Anthropic is not capability, it is data handling.** Free-tier providers may retain, log or
train on inputs. The frontier tier is the tier that sees Gamemaker statistics (DSR, PBO,
purged-CV results), gauntlet verdicts and holdout outcomes before they are public; the
Prosecutor's dossier is exactly that material. Sending it to a provider whose retention
terms the project does not control would publish unpublished results by accident, and the
locked holdout (RULES.md §1) must never be read at all, let alone transmitted. The cheap
tier's CLAUDE.md job list — test output, log excerpts, draft prose, the audit checklist
over a manifest whose text is public pre-registration by RULES.md's own doctrine — is
material that is already published or is going to be. **This is capacity for the cheap tier
only.** It is not a cost-saving path for anything above it.

**(2) The DATA-HANDLING RULE, and how much of it is enforced.** Stated in
`llmclients/openai_compat_client.py`'s module docstring and `.env.example`: the router tier
never receives `.env` contents, credentials, locked-holdout data, unpublished tribute results
or Gamemaker statistics. Two layers of enforcement. Structural: the tier split above, plus
the existing fact that the Prosecutor / verdict code is frontier-tier. Tripwire:
`llmclients/data_handling.py` refuses, before the key is read and before the transport is
touched, any prompt or system text that carries credential-shaped material — `sk-ant-`,
OpenAI-style `sk-<vendor>-…` keys, `KALSHI-ACCESS` headers, an `.env`-shaped
`NAME_KEY=value` / `_SECRET=` / `_TOKEN=` / `_PASSWORD=` / `_WEBHOOK_URL=` line with a
non-empty value, a PEM private-key block, a JWT (the Supabase key shape). The refusal
(`LlmDataHandlingError`) names the pattern label, never the matched text, so it cannot leak
what it refused; a test proves the transport is never called and nothing is billed or
recorded. **What the tripwire does not do, stated plainly:** it cannot recognise a holdout
window or a DSR value in prose. Those are kept out by which call sites are wired to the
cheap tier, not by pattern matching, and the rule's documentation says so.

**(3) OFF by default, twice.** `LLMCLIENTS_ROUTER_ENABLED` defaults to false and building
the router client with it false raises `LlmDisabledError`, exactly as `build_client` does
with `LLMCLIENTS_LIVE_ENABLED` false. The two flags are layered, not alternative:
`LIVE_ENABLED` remains the master switch for *any* live LLM call, and `ROUTER_ENABLED` only
decides *where the cheap tier goes* once live calls are allowed. Rejected: letting the router
flag alone enable cheap-tier calls — it would give the project a second master switch, and
`funnel.assembly.audit_gate` (which reports readiness from `is_live_enabled`) would then
disagree with what `build_client` does.

**(4) Misconfiguration is a refusal, never a fallback.** Router on and any of
`OMNIROUTE_BASE_URL`, `OMNIROUTE_MODEL`, `OMNIROUTE_API_KEY` empty → `LlmConfigError` naming
every missing variable, raised at build time. Rejected: falling back to Anthropic — the
operator turned the router on to stretch a budget, and a silent fallback spends the budget
while the operator believes it is being spared; that is the same silent-substitution failure
D-014 / Track BD refused when they made `build_client` raise instead of returning a fake.
`base_url` and `model` default to empty strings rather than a guessed port or model name for
the same reason. The key is checked for presence only at build time and discarded; it is
read fresh inside every `complete()` and never held on the object (the Anthropic adapter's
discipline, unchanged).

**(5) Every call in the ledger, and an unknown cost is `unknown`.** Rows carry
`provider=omniroute` and the router-side model name. `llmclients.pricing` has no rates for
free-tier models, and `estimate_cost_usd` returns `0` for an unknown model — the red-team's
R3b finding (`tests/redteam_ii/test_llmclients_spend.py`) already names that as a hole for
the Anthropic adapter. The router adapter does not inherit it: `pricing.has_price` is asked
first, and an unpriced model is recorded with the literal word `unknown` in the amount cell
and an `UNPRICED` marker in the note. `bursar.parser` cannot sum that row; it reports it as
a parse error, which `bursar.report` surfaces under `errors` (reported, never dropped). That
is the intended, honest-empty outcome: a free-tier call whose true cost nobody looked up must
not read as free. Consequence for the integrator: a bursar row that reads `unknown` is a
prompt to add the model to the sticker table, not a bug. Also unlike the Anthropic adapter,
a response with **no** usage block still writes a row (0 in / 0 out, `unknown`) — a free-tier
provider whose accounting is missing is precisely the call whose cost is unknown, and an
unrecorded call reads as free. The Anthropic adapter's own behaviour (zero-usage → no row,
unpriced → `est. 0.0000`) is **unchanged** in this entry; its red-team xfails stay strict.
Row text gained `via <provider>` for both adapters; past rows are append-only and unaffected.

**(6) What this entry deliberately does not do.** It does not wire any call site to the
router: `funnel.assembly.build_audit_client` still calls `build_client(ModelTier.CHEAP)`,
which is the one place that will route once the operator sets the flag, and the audit
context it sends is the tribute manifest's own pre-registration text. It does not install,
configure or run OmniRoute. It does not touch `cornucopia/`, `risk/`, `execution/`,
`funnel/`, `gamemaker/` or `bursar/` (a bursar `unknown`-amount marker would be a small
follow-up, and belongs to whoever owns `bursar/`). Suite: `tests/llmclients` 106 passed;
`tests/lookahead`, `tests/redteam_ii`, `tests/funnel`, `tests/bursar`, `tests/audits`
green with no regressions. FINAL pending integrator review.

---

## Worker notes for the integrator (not part of the entry)

* **Central claim to attack:** with `LLMCLIENTS_ROUTER_ENABLED=true`, MID and FRONTIER can
  never leave Anthropic. `tests/llmclients/test_router_factory.py::test_with_the_router_on_only_the_cheap_tier_routes`
  fails if they can; `test_the_routed_tier_set_is_exactly_the_cheap_tier` fails if the set grows.
* **Unsure:** OmniRoute's default port. `.env.example` shows `http://127.0.0.1:20128/v1` as an
  example; the operator should copy whatever their OmniRoute dashboard reports. The client
  guesses nothing — an empty `OMNIROUTE_BASE_URL` is a refusal.
* **Unsure:** whether OmniRoute requires a non-empty Bearer token. The client requires one
  regardless (an empty key is "not configured"); if OmniRoute accepts any value the operator
  can set a placeholder — this is stated in `.env.example`.
* `LlmHttpError` gained an optional `provider=` keyword (default `"Anthropic API"`, message
  unchanged for the Anthropic adapter) and `transport.urllib_transport`'s error message now
  names the URL it failed to reach instead of hard-coding "the Anthropic API". No test asserted
  either string.
