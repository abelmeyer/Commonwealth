# `capitol/site/data/` — the snapshot mount point

Nothing in here is committed. The site fetches `./data/<name>.json` relative to
itself and nowhere else; this directory is where the exporter's output has to
appear for that to work.

The exporter (`capitol/export/`, built in parallel under the same
`capitol/CONTRACT.md`) writes to `data/capitol/` at the repo root by default.
Point it here instead and the site is current every time you re-export:

```
cd "$(git rev-parse --show-toplevel)" && python -m capitol.export --out capitol/site/data
```

Do **not** try to replace this directory with a symlink (`ln -sfn … capitol/site/data`):
it is a real tracked directory, so `ln` puts the link *inside* it as
`capitol/site/data/capitol` and every page fetches a 404 (2026-09-12). If you
already ran that, remove the stray link with `rm capitol/site/data/capitol`.
To publish a frozen copy from a default-location export, copy instead:

```
mkdir -p "$(git rev-parse --show-toplevel)/capitol/site/data" && cp "$(git rev-parse --show-toplevel)"/data/capitol/*.json "$(git rev-parse --show-toplevel)/capitol/site/data/"
```

Note for reviewers: the repo-root `.gitignore` ignores `data/` everywhere, which
covers this directory too — so snapshots here can never be committed by
accident, and this README plus the local `.gitignore` had to be added with
`git add -f` to exist at all. If a root-level exception is ever wanted, that is
a change to the root `.gitignore`, outside this track's directories.

Then serve. See `../README.md` for the full block.

## What the site does when a file is not here

It renders a **could-not-read** panel for that file — a hatched, dotted,
violet-bordered state that says so in words. It does *not* render an empty
state: "nothing has happened yet" and "we could not look" are different facts
and the site never merges them. So an unlinked `data/` directory looks
obviously wrong, on purpose.
