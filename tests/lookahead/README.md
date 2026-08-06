# Lookahead audit suite (SPEC §5)

The four blocking audits that any `cornucopia/` change must pass (CLAUDE.md
invariant; enforced as a required CI check on `main`). Do **not** weaken a
failing audit to make it pass — fix the code.

| # | Audit | File | Status |
|---|-------|------|--------|
| 1 | Future-NaN: `known_ts > t` → NaN leaves features at `t` unchanged | `test_future_nan.py` | ✅ **live** — subject: `cornucopia/loaders/features.py` |
| 2 | Shuffle: strategy on label-shuffled data → ~0 IC | `test_shuffle.py` | ✅ **live** — subject: the reference IC pipeline |
| 3 | Universe: `universe(asof)` includes delisted names | `test_universe_delisted.py` | ✅ **live** — subject: `cornucopia/loaders/universe.py` |
| 4 | Schema contracts: pandera on every recorded table + two-timestamp rule | `test_schema_contracts.py` | ✅ **live** — governs the recorder |

**All four are live** (D-067, 2026-08-06): `pytest tests/lookahead` runs 36
tests and skips none. Audits 1–3 were honest placeholders until Track F landed
their subject code (`cornucopia/loaders/`); audit #4 has governed the recorder's
canonical schemas (`cornucopia/recorder/schemas.py`) since Phase 0.

## The bar these tests are held to

A leak detector that cannot fail is worse than no detector: it converts an
admitted hole into false confidence. So each audit here carries
planted-violation tests asserting it **rejects** known-bad code, alongside the
honest pass — and the integrator review additionally re-implemented audit #1
from first principles and confirmed it catches three leaks the original author
never wrote (a centered `(t-w/2, t+w/2]` window, a full-sample mean, and a
`shift(-1)` next-trade price). When adding an audit, add its planted violation
too; a green audit with no proof of falsifiability is not evidence.

**Not yet covered** — audit #2 is demonstrated against the reference IC
pipeline, not against a strategy running through `arena/`; that is the Phase 2
acceptance criterion still outstanding. And every audit here runs on
`tools/synth_market_data.py`, never yet on real recorded data.
