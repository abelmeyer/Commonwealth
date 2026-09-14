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
# Written for macOS bash 3.2, which is what the operator's machine ships. Two
# earlier versions died there: `declare -A` (no associative arrays in 3.2) and
# then a heredoc inside `$(...)` (3.2 mis-parses that as an unterminated
# backquote). So the detection is a python3 script written to a temp file and
# run from there — no bash-4 features, no heredoc inside a substitution.
set -euo pipefail
DEST="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.claude/skills"

detector="$(mktemp)"
listing="$(mktemp)"
trap 'rm -f "$detector" "$listing"' EXIT

cat > "$detector" <<'PY'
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

python3 "$detector" "$DEST" > "$listing"

if [ ! -s "$listing" ]; then
  echo "No duplicate skills found. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) vendored."
  exit 0
fi

count="$(wc -l < "$listing" | tr -d ' ')"
echo "$count duplicate folder(s) would be removed:"
sed 's/^/  /' "$listing"
echo
printf 'Remove them? [y/N] '
read -r reply
case "$reply" in
  [yY]*)
    while IFS= read -r d; do
      [ -n "$d" ] && rm -rf "${DEST:?}/$d"
    done < "$listing"
    echo "Removed. $(find "$DEST" -maxdepth 2 -name SKILL.md | wc -l | tr -d ' ') skill(s) remain." ;;
  *) echo "Nothing removed." ;;
esac
