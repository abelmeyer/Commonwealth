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
#
# The detection is in python3 rather than bash because macOS ships bash 3.2,
# which has no associative arrays — the first version of this script used
# `declare -A` and died on line 15 on the operator's machine.
set -euo pipefail
DEST="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.claude/skills"

dupes="$(python3 - "$DEST" <<'PY'
import pathlib, re, sys
dest = pathlib.Path(sys.argv[1])
keep = {}       # declared name -> folder we keep
dupes = []
for md in sorted(dest.glob("*/SKILL.md")):
    folder = md.parent.name
    m = re.search(r"^name:\s*(.+?)\s*$", md.read_text(encoding="utf-8", errors="replace"), re.M)
    name = m.group(1).strip().strip('"\'') if m else folder
    if name not in keep:
        keep[name] = folder
    elif folder == name:            # the canonical folder wins over a namespaced copy
        dupes.append(keep[name]); keep[name] = folder
    else:
        dupes.append(folder)
print("\n".join(dupes))
PY
)"

if [ -z "$dupes" ]; then
  echo "No duplicate skills found. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) vendored."
  exit 0
fi

count="$(printf '%s\n' "$dupes" | wc -l | tr -d ' ')"
echo "$count duplicate folder(s) would be removed:"
printf '%s\n' "$dupes" | sed 's/^/  /'
echo
read -r -p "Remove them? [y/N] " reply
case "$reply" in
  [yY]*)
    printf '%s\n' "$dupes" | while IFS= read -r d; do
      [ -n "$d" ] && rm -rf "${DEST:?}/$d"
    done
    echo "Removed. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) remain." ;;
  *) echo "Nothing removed." ;;
esac
