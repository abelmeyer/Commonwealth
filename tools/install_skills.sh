#!/usr/bin/env bash
# Vendor third-party Claude Code skills into .claude/skills/ (the D-139 convention).
#
# Why this is a script the OPERATOR runs rather than something the agent does:
# writing into .claude/skills/ changes the agent's own instruction surface, and
# the session permission classifier refuses that as self-modification. It is
# right to refuse. A human reading and running this script is the loop that
# guard exists to keep.
#
# Usage, from the repo root:
#   bash tools/install_skills.sh            core set (recommended)
#   bash tools/install_skills.sh --all      every skill in every listed repo
#   bash tools/install_skills.sh --list     print what each set contains, install nothing
#
# Re-vendoring: re-run it. Each repo is re-cloned at HEAD and copied over the
# previous copy, matching THIRD_PARTY.md's "do not edit the skill texts in
# place" rule. Update the pinned commits recorded in THIRD_PARTY.md afterwards.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$REPO_ROOT/.claude/skills"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# CORE: general engineering skills that auto-trigger. Judged useful here and
# free of methods that collide with this repo's invariants.
CORE_REPOS=(
  dietrichgebert/ponytail
  addyosmani/agent-skills
  obra/superpowers
  pbakaus/impeccable
)

# GATED: installed with `disable-model-invocation: true`, so they never
# auto-trigger and are only reachable when you ask for them by name. Two
# reasons, both structural rather than stylistic:
#
#   OmniRoute  — 47 skills for operating an LLM-router product (API keys,
#                tunnels, cloud sync, webhooks, routing). This repo's hard
#                invariants say secrets live only in .env and are never
#                printed, and that nothing routes around a failing check.
#                Skills that coach an agent through key handling and tunnels
#                should not be able to fire on their own here.
#   graphify   — clones repos, runs Whisper, pushes to Neo4j/FalkorDB. Same
#                class as `tastemaker` in THIRD_PARTY.md: network-reaching
#                tooling, run deliberately or not at all. Needs its own pip
#                package to actually work.
#   claude-mem — persists conversation memory across sessions. That is a real
#                change to how context is carried, and it should be a decision
#                you make explicitly, not one a description match makes.
#   skillspool-find-skill, one-skill-to-rule-them-all — both are skill-routing
#                meta-skills. They would be competing for the same selection
#                they are trying to arbitrate.
GATED_REPOS=(
  diegosouzapw/OmniRoute
  Graphify-Labs/graphify
  thedotmack/claude-mem
  mechanicianwang/skillspool-find-skill
  rebelytics/one-skill-to-rule-them-all
)

gate_skill() {  # add disable-model-invocation to a SKILL.md's frontmatter
  python3 - "$1" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
t = p.read_text(encoding="utf-8", errors="replace")
if not t.startswith("---") or "disable-model-invocation" in t:
    raise SystemExit(0)
end = t.find("\n---", 3)
if end == -1:
    raise SystemExit(0)
p.write_text(t[:end] + "\ndisable-model-invocation: true" + t[end:], encoding="utf-8")
PY
}

install_repo() {  # $1 = owner/name, $2 = "gated" or "auto"
  local slug="$1" mode="$2" name src licence dest_name count=0
  name="${slug##*/}"
  src="$WORK/$name"
  git clone --depth 1 --quiet "https://github.com/$slug.git" "$src"
  echo "  $slug @ $(git -C "$src" rev-parse --short HEAD)  ($mode)"

  local seen_names=""
  while IFS= read -r skill_md; do
    local dir skill_name; dir="$(dirname "$skill_md")"
    # Most of these repos ship ONE skill packaged for a dozen hosts
    # (.cursor/, .gemini/, .github/, .pi/, cursor-plugin/, plugin/ ...).
    # Installing every copy would install the same skill many times under
    # different folder names, which is worse than useless: it multiplies the
    # description-match field the selector has to choose from. Dedupe on the
    # declared `name:`, first copy wins.
    skill_name="$(sed -n 's/^name:[[:space:]]*//p' "$skill_md" | head -1)"
    skill_name="${skill_name:-$(basename "$dir")}"
    case " $seen_names " in *" $skill_name "*) continue ;; esac
    seen_names="$seen_names $skill_name"
    dest_name="$(basename "$dir")"
    # Collisions are real: OmniRoute ships its own copy of `ponytail`.
    # Namespace only a folder that belongs to a DIFFERENT source repo. The
    # provenance marker is written as `.vendored-from` and is NEVER deleted —
    # an earlier version cleaned the markers up at the end of each run, so the
    # next run saw every folder as a stranger's, namespaced all of them, and
    # doubled the tree (85 skills became 130). A re-run must replace what it
    # installed last time, not shadow it.
    if [ -e "$DEST/$dest_name" ] && [ "$(cat "$DEST/$dest_name/.vendored-from" 2>/dev/null)" != "$name" ]; then
      dest_name="${name}-${dest_name}"
    fi
    rm -rf "${DEST:?}/$dest_name"
    cp -r "$dir" "$DEST/$dest_name"
    printf '%s\n' "$name" > "$DEST/$dest_name/.vendored-from"
    [ "$mode" = "gated" ] && gate_skill "$DEST/$dest_name/SKILL.md"
    count=$((count + 1))
  done < <(find "$src" -name SKILL.md -not -path '*/.*/*' -not -path '*/tests/*' -not -path '*/test/*' | sort)

  licence="$(find "$src" -maxdepth 1 -iname 'LICENSE*' | head -1 || true)"
  if [ -n "$licence" ]; then
    mkdir -p "$DEST/_licenses"
    cp "$licence" "$DEST/_licenses/${slug//\//_}-LICENSE"
  fi
  echo "    $count skill(s)"
}

case "${1:-}" in
  --list)
    echo "CORE (auto-trigger):"; printf '  %s\n' "${CORE_REPOS[@]}"
    echo "GATED (user-invoked only):"; printf '  %s\n' "${GATED_REPOS[@]}"
    exit 0
    ;;
  --all)   SETS=("${CORE_REPOS[@]}" "${GATED_REPOS[@]}"); GATED_FROM=${#CORE_REPOS[@]} ;;
  "")      SETS=("${CORE_REPOS[@]}"); GATED_FROM=${#CORE_REPOS[@]} ;;
  *)       echo "unknown option: $1 (use --all, --list, or no argument)" >&2; exit 2 ;;
esac

mkdir -p "$DEST"
echo "Vendoring into $DEST"
i=0
for slug in "${SETS[@]}"; do
  if [ "$i" -ge "$GATED_FROM" ]; then install_repo "$slug" gated; else install_repo "$slug" auto; fi
  i=$((i + 1))
done

total=$(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ')
echo
echo "Done. $total skill(s) now vendored in .claude/skills/."
echo "Record the pinned commits above in .claude/skills/THIRD_PARTY.md before committing."
