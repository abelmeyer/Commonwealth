# Lookahead audit suite (SPEC §5)

The four blocking audits that any `cornucopia/` change must pass (CLAUDE.md
invariant; enforced as a required CI check on `main`). Do **not** weaken a
failing audit to make it pass — fix the code.

| # | Audit | File | Status |
|---|-------|------|--------|
| 1 | Future-NaN: `known_ts > t` → NaN leaves features at `t` unchanged | `test_future_nan.py` | ⏳ activates Phase 1 (no features yet) |
| 2 | Shuffle: strategy on label-shuffled data → ~0 IC | `test_shuffle.py` | ⏳ activates Phase 2 (no strategy yet) |
| 3 | Universe: `universe(asof)` includes delisted names | `test_universe_delisted.py` | ⏳ activates Phase 1 (no PIT universe yet) |
| 4 | Schema contracts: pandera on every recorded table + two-timestamp rule | `test_schema_contracts.py` | ✅ **live** — governs the recorder |

Audits 1–3 currently `pytest.skip` with a reason because their *subject code*
(feature transforms, a strategy/IC harness, PIT universe functions) does not
exist yet — they are honest placeholders, not disabled tests, and each turns on
the moment its subject lands. Audit #4 is live today and is what makes the
recorder's canonical schemas (`cornucopia/recorder/schemas.py`) a hard contract.
