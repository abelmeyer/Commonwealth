---
title: "paper/ — the final write-up skeleton"
status: active
related: [D-096, D-092, D-094, D-104, D-114, D-117]
---

# paper/ — the final write-up skeleton (SPEC §18 Phase 8; RULES §7)

The write-up that Phase 8 fills with verdicts. Built by Track AX
(docs/parallel-tracks.md, Round 11) **before any tribute was registered or judged**
(D-096) — the methodology sections are final now; the results sections are structurally
empty and fill themselves from the system of record.

## Layout

| Path | What it is |
|---|---|
| `sections/*.md` | The paper's sections, in filename order. Static methodology text, written from RULES.md / SPEC.md / DECISIONS.md, each claim cited. |
| `build.py` | The assembler: splices Chronicle output into the sections at `<!-- chronicle:<page> -->` markers and writes `rendered/paper.md`. |
| `../tests/paper/` | The build's own tests. Originally shipped under `paper/tests/` by track charter; moved to the repo's `tests/` root at integration so CI's `testpaths` actually runs them (D-113). |
| `rendered/` | Build output. Gitignored — the rendered paper is a product of the record, not a source. |

Section map to SPEC §18's required contents ("motivation, data, methods, results,
limitations, capacity, kill list"): motivation §1; data §3; methods §2+§4+§5
(pre-registration, gauntlet, costs); **kill list §6 — the centerpiece, deliberately
ahead of the survivors**; results §7 + appendix; limitations §8; capacity §9.

## Invariants (enforced by `build.py`, proven in `tests/`)

1. **No performance number is ever hand-written.** Result tables exist only as
   Chronicle output spliced at build time; a hand-written table row in a
   results-designated section (§6, §7, appendix) fails the build.
2. **Nothing can be silently dropped.** Each required Chronicle page (index, Sharpe
   comparison, kill list, per-tribute pages) must be spliced exactly once; a deleted or
   duplicated marker fails the build. Upstream, the Chronicle itself cannot drop a
   judged tribute (`tests/chronicle/test_honesty.py`).
3. **The zero-tribute edition is a first-class product.** The skeleton renders cleanly
   with zero tributes — RULES §7 makes the "everything died" paper a legitimate final
   paper, and the empty edition is rendered on every test run.
4. **N is quoted, never guessed.** The global trial count is caller-supplied from
   MLflow (D-039); `--from-supabase` refuses to run without it.
5. **The build is deterministic.** Same records + same N → byte-identical output. No
   timestamps, no environment leakage.

Platform measurements quoted in the methodology sections (a detection floor, a
calibration artifact, a bytes-per-row figure) are *not* performance claims — they are
claims about the instrument, each cited to a DECISIONS entry or a test. The prohibition
is on strategy performance, which only the Chronicle may report.

## Building

Zero-tribute edition (no credentials needed):

```
python -m paper.build --empty
```

Against the live record (reads Supabase read-only via `chronicle.reader`; N from
MLflow via `tools/check_mlflow.py` / `cornucopia.trials`):

```
python -m paper.build --from-supabase --n-trials <N>
```

Output: `paper/rendered/paper.md`.

## Running the tests

The repo's `pytest.ini` sets `testpaths = tests`, so these tests run in the default
sweep; to run only them:

```
python -m pytest tests/paper
```

They are pure-Python (no native deps), so unlike the skip-gated suites (D-031, D-088)
they always run in CI.

## What Phase 8 does with this

Re-run the build against the judged record; that is the paper. Any human-written
synthesis added at Phase 8 (e.g. a closing discussion) enters as a new section file
under the same rules: cite the record, hand-write no numbers. Publication ships the
repository history with it, so every pre-registration timestamp this paper leans on is
independently checkable (RULES Amendment 2; D-074; SPEC §18).
