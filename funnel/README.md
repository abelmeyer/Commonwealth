---
title: The funnel — one tribute, end to end
track: U
spec: SPEC §7, §8, §9
rules: RULES §1, §2, §7
owns: funnel/, tests/funnel/
imports: intake/, audits/, gamemaker/, prosecutor/, lifecycle/, sweep/, cornucopia.trials
---

# funnel/

The orchestration that walks **one** tribute through the whole Gamemaker
gauntlet and files everything it produced on a single record.

```
manifest
  → intake validation           SPEC §7 · CLAUDE.md "no mechanism, no entry"
  → two-timestamp data audit    CLAUDE.md · the deterministic floor under step 1
  → LLM audit checklist         SPEC §8 step 1
  → sweep, every cell a trial   SPEC §6 · RULES §2's N
  → purged CV / DSR / PBO /
    regimes / plateau           SPEC §8 steps 2-6
  → prosecution + defense       SPEC §8 step 7
  → verdict                     RULES §2
  → lifecycle transition        SPEC §9
```

Every one of those is **imported**. This package composes; it computes no
statistic, writes no charge, defines no threshold, and reimplements nothing.

## Quick start

```python
from funnel import FunnelConfig, TributeFunnel, ArenaSweepRunner

record = TributeFunnel(
    "tributes/T-0042.md",
    audit_client=cheap_model,          # complete(prompt) -> str
    sweep_runner=ArenaSweepRunner(...),
    registry=TrialRegistry(),          # THE counter
    config=FunnelConfig(git_sha=sha, costs=cost_report),
).run()

record.final_status          # judged | cryo | graveyard | (unchanged, if blocked)
record.disposition.cause     # the SPEC §9 taxonomy cause, when it died
record.graduation_blockers   # what still stands between it and RULES §2 ALIVE
record.holdout_status        # always "not run"
print(record.render())
```

## The three invariants, and how each is enforced

| Invariant | Enforcement |
|---|---|
| The locked holdout is unreachable | No parameter, field or branch in the package accepts holdout data. `TributeRecord.holdout_status` is `gamemaker.verdict.HOLDOUT_NOT_RUN` and raises `HoldoutReachError` on any other value. Prompts are built from an allow-list of manifest keys. `tests/funnel/test_holdout_unreachable.py` |
| A run can never graduate a tribute | `judged` is the ceiling. `can_graduate` is derived from `graduation_blockers`, which always contains the holdout. `tests/funnel/test_acceptance.py` |
| No result exists that the counter did not see | The counter is read before and after; a mismatch is `UncountedTrialsError`, an unreadable counter is `TrialCounterUnavailable`. `tests/funnel/test_runner.py` |

## Where it halts, and where it does not

It stops early at exactly **two** stages — the data door and the step-1 audit —
because nothing after them can be run honestly if they fail: a sweep over data
with a two-timestamp violation produces numbers describing a bug, and a
prosecution over those numbers argues about nothing.

From the sweep onward every stage runs to completion **even after a hard
fail**. RULES §7 reports every judged tribute *with its numbers*; SPEC §7's
`death` block requires a `prosecutor_memo`, so a Graveyard entry needs the
prosecution to have run; and `gamemaker.gauntlet` already made this choice for
its own gates. The §9 destination is then decided once, at the verdict stage,
from all the evidence at once.

## The §9 mapping

`funnel/disposition.py` holds the whole table. Three rules govern it:

1. **Machine-confirmed evidence outranks argued evidence.** A two-timestamp
   violation is arithmetic; a failing PBO is read off CSCV.
2. **An unmapped objection never kills.** `CHARGE_DISPOSITIONS` is a closed
   list. SPEC §8.7's actual consequence for an unanswered material objection is
   "no graduation" — not death — so a charge that is not on the list blocks
   graduation and says so.
3. **Every mapping declares whether it is pre-registered.** Where SPEC/RULES
   names the destination in so many words, `pre_registered=True`. Where the
   funnel had to choose (a failed plateau is overfitting evidence, but §9's only
   pre-registered statistical death is PBO > 0.5), `False`, and the flag rides
   on the record.

Notable deliberate absences from the killing list:

- `MECHANISM_DOES_NOT_EXPLAIN_EDGE` — a lexical detector over two
  vocabularies. The right instrument for "someone must read this paragraph",
  the wrong one for permanent death. Only an empty mechanism and the literal
  unfilled template map to `no_mechanism`.
- `MECHANISM_SIGN_MISMATCH` — a serious falsification of the pre-registration
  that §9 has no category for. Blocks graduation; left to a human.

## The rehearsal fixtures

`funnel/rehearsal.py` builds synthetic tributes whose properties are known by
construction, so both directions are tested rather than assumed:

| Fixture | Planted defect | Expected outcome |
|---|---|---|
| `honest_sweep()` | none — the control | `judged`, holdout not run |
| `leaked_frames()` | `known_ts < event_ts` in the data | graveyard · `lookahead` |
| `overfit_sweep()` | in-sample winner is the OOS loser | graveyard · `pbo` |
| `regime_failure_sweep()` | one catastrophic regime | cryo · `wrong_regime` |
| `audit_response(lookahead="FAIL")` | step-1 hard fail | graveyard · `lookahead` |
| `audit_response(x="FIX")` | fixable defect | blocked — no transition |

The kills are checked across five seeds, so they are the planted structure and
not one lucky draw. The control matters as much as the kills: if the funnel
also killed `honest_sweep()`, "it found the defect" would carry no information.

The overfit and regime fixtures are **profitable in aggregate on purpose**. A
funnel that only fires when the headline number already looks bad has added
nothing to the gauntlet.

## Two things for the integrator

Both are judgments a worker session cannot record in DECISIONS.md.

**1. `judged` after step 7, not step 8.** `lifecycle/states.py` documents
`in_arena -> judged` as the transition taken when all eight SPEC §8 steps
complete, holdout included. The funnel cannot run step 8, so on the strictest
reading nothing it produces could ever leave `in_arena`. It reads `judged` as
"steps 1-7 complete, verdict filed", and treats the outstanding holdout as
exactly what separates `judged` from `victor` — which is how the state machine
is shaped anyway, since `judged -> victor` is its own transition. Every judged
record carries the holdout on its blocker list, so the weaker claim is visible
on the artifact rather than implied by a status. See
`TributeFunnel._stage_lifecycle`.

**2. `public.verdicts` cannot hold a judged tribute.** The v1 schema
constrains `verdicts.outcome` to `victor|bench|cryo|graveyard`. RULES §7 says
every judged tribute is reported with its trial count, and `judged` — the best
outcome the funnel can reach — has no row it can legally occupy. The funnel
reports the gap on every affected run (`record.store_receipt.skipped`) rather
than coercing the outcome into a status the tribute does not hold. Closing it
is a migration, which this session does not write. See `funnel/store.py`.

## Tests

```
python -m pytest tests/funnel -q
```

`tests/funnel/test_acceptance.py` is the Phase 3 rehearsal criterion in both
directions. `tests/funnel/test_holdout_unreachable.py` is the RULES §1
structural guarantee. Everything uses the canonical fakes — the MLflow client
from `tests/cornucopia/test_trials.py`, the Supabase client from
`tests/intake/fakes.py`, and text-in/text-out LLM stand-ins. No test touches a
live API, database, MLflow server, or recorded market data.
