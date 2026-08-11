---
title: Capitol snapshot schemas
type: contract
related: [capitol/CONTRACT.md, D-118, D-119, D-030]
---

# Capitol snapshot schemas

One JSON Schema per file the exporter writes to `data/capitol/`. **`capitol/CONTRACT.md`
is the authority**; these files are that contract made machine-checkable, and
where they disagree the contract wins and the schema is the bug.

`tests/capitol/test_schemas.py` validates every emitted snapshot against its
schema on every run, using a validator written in `tests/capitol/_schema.py`
rather than the `jsonschema` package — that package is in none of the repo's
requirements files, and the Capitol adds no third-party dependency (Track CA
charter). The validator's own self-tests prove it rejects documents it should
reject; a validator that cannot fail proves nothing.

## The envelope (identical in all ten files)

```
schema_version   1
name             "tributes"
provenance       generated_at_utc, git_sha, git_dirty, source (human sentence),
                 as_of?, status, note (required when status != live)
data             always present (CONTRACT rule 4)
```

## The honesty rules, expressed as schema

* **rule 3 — the three states are never collapsed.** `provenance.oneOf`
  requires a `note` whenever `status` is `empty` or `unavailable`, so a view
  can never be blank without saying which kind of blank it is.
* **rule 5 — never invent a zero.** Optional numbers are *omitted*, not
  nulled: `trials.global_n`, `meta.files[].rows`, `spend.run_rate_usd`,
  `arena_map.center.motes`, every `fillsim` measurement. `trials.schema.json`
  spells the named case out — an `unavailable` trials snapshot may not carry
  `global_n` at all — and `Snapshot.__post_init__` enforces the general form
  by rejecting *any* number, boolean or populated list on an `unavailable`
  snapshot.
* **rule 6 — no secrets, hosts or home paths.** Not expressible in a schema;
  enforced by `tests/capitol/test_secret_leak.py`, which also proves its own
  patterns fire.

## Versioning

`schema_version` is a `const`. Adding an optional field leaves it unchanged
**only if** the site still renders correctly without knowing about it; anything
a consumer could mis-read — a renamed field, a changed unit, a removed field, a
widened enum — bumps it, and the site is expected to show a loud banner rather
than render a file whose version it does not know.
