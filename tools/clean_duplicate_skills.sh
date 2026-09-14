#!/usr/bin/env bash
# Remove the duplicate skill folders an earlier install_skills.sh run created.
#
# The bug: provenance markers were deleted at the end of every run, so the
# SECOND run saw each existing folder as belonging to another source and
# installed a namespaced copy beside it (`impeccable` AND `impeccable-impeccable`,
# and so on for all four core repos). 85 skills became 130.
#
# This removes only folders whose declared `name:` is already declared by
# another folder, keeping the one whose directory name matches the skill's own
# name. It prints what it would do and asks before deleting anything.
set -euo pipefail
DEST="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.claude/skills"

declare -A keep
dupes=()
while IFS= read -r md; do
  dir="$(dirname "$md")"
  folder="$(basename "$dir")"
  name="$(sed -n 's/^name:[[:space:]]*//p' "$md" | head -1)"
  name="${name:-$folder}"
  if [ -z "${keep[$name]:-}" ]; then
    keep[$name]="$folder"
  elif [ "$folder" = "$name" ]; then
    dupes+=("${keep[$name]}"); keep[$name]="$folder"
  else
    dupes+=("$folder")
  fi
done < <(find "$DEST" -maxdepth 2 -name SKILL.md | sort)

if [ "${#dupes[@]}" -eq 0 ]; then
  echo "No duplicate skills found. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) vendored."
  exit 0
fi

echo "${#dupes[@]} duplicate folder(s) would be removed:"
printf '  %s\n' "${dupes[@]}"
echo
read -r -p "Remove them? [y/N] " reply
case "$reply" in
  [yY]*) for d in "${dupes[@]}"; do rm -rf "${DEST:?}/$d"; done
         echo "Removed. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) remain." ;;
  *)     echo "Nothing removed." ;;
esac
