#!/usr/bin/env bash
# Operator report channel (D-189): pipe any block's output through this script and the
# integrator reads it from the `home-node-reports` branch — no screenshots, no pasting.
#
#   <block> 2>&1 | tools/report.sh <name>
#
# Writes ops/reports/<UTC>-<name>.txt in a dedicated worktree (~/Commonwealth-reports, created
# on first use, checked out on branch home-node-reports), commits it there and pushes. The main
# checkout is never touched. Output is echoed to the terminal as well. NEVER pipe anything that
# prints a secret (.env, keys) — the branch is in the repository.
set -u
name="${1:?usage: <block> 2>&1 | tools/report.sh <name>}"
repo="${COMMONWEALTH_REPO:-$HOME/Commonwealth}"
wt="${COMMONWEALTH_REPORTS:-$HOME/Commonwealth-reports}"
if [ ! -d "$wt/.git" ] && [ ! -f "$wt/.git" ]; then
  git -C "$repo" fetch -q origin home-node-reports 2>/dev/null \
    && git -C "$repo" worktree add -q "$wt" home-node-reports \
    || git -C "$repo" worktree add -q -b home-node-reports "$wt" origin/main
fi
mkdir -p "$wt/ops/reports"
f="$wt/ops/reports/$(date -u +%Y%m%dT%H%M%SZ)-$name.txt"
{ echo "== $name  $(date -u +%FT%TZ)  $(hostname)"; cat; echo "== end"; } | tee "$f"
git -C "$wt" add ops/reports >/dev/null \
  && git -C "$wt" commit -q -m "report: $name $(date -u +%FT%TZ)" \
  && git -C "$wt" push -q -u origin home-node-reports \
  && echo "REPORTED $(basename "$f")" \
  || echo "REPORT PUSH FAILED — the file is at $f; run: git -C $wt push -u origin home-node-reports"
