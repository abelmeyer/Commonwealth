#!/usr/bin/env bash
# One-command VPS state report (D-065).
#
# READ-ONLY BY CONSTRUCTION. Every command here inspects; none starts, stops,
# restarts or deletes anything. That is the whole point: the integrator session
# must be able to SEE the recording node without being able to BREAK it, and
# the 72h zero-gap clock dies on any recorder restart.
#
# Run it on the VPS. With no arguments it prints a markdown block to stdout for
# the operator to paste back. With --publish it also commits that block to the
# ops/vps-status branch, which any Claude session can then read over HTTPS via
# the GitHub MCP with no operator in the loop (see docs/vps-observability.md).
#
# --publish needs GITHUB_STATUS_TOKEN in the environment (a fine-grained PAT,
# contents:write, this repo only). The token lives on the VPS, never in a
# Claude session, and grants write to this repo only — not shell on the box.
set -uo pipefail

REPO_DIR="${REPO_DIR:-/opt/commonwealth}"
STATUS_BRANCH="ops/vps-status"
STATUS_FILE="ops/vps-status.md"

cd "$REPO_DIR" || { echo "no repo at $REPO_DIR"; exit 2; }

unit_line() {
    local unit="$1"
    printf '| `%s` | %s | %s |\n' \
        "$unit" \
        "$(systemctl is-active "$unit" 2>/dev/null || echo unknown)" \
        "$(systemctl show "$unit" -p ActiveEnterTimestamp --value 2>/dev/null || echo '-')"
}

report() {
    echo "# VPS status — $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
    echo
    echo "host: \`$(hostname)\` · commit: \`$(git rev-parse --short HEAD 2>/dev/null || echo '?')\`"
    echo
    echo "| unit | state | active since |"
    echo "|---|---|---|"
    unit_line commonwealth-recorder
    unit_line commonwealth-kalshi
    echo
    echo '## Disk'
    echo '```'
    df -h "$REPO_DIR" 2>/dev/null | tail -2
    du -sh "$REPO_DIR/data/arctic" 2>/dev/null || echo "no store yet"
    echo '```'
    echo
    echo '## Recorder log (last 10)'
    echo '```'
    tail -10 "$REPO_DIR/data/recorder.log" 2>/dev/null || echo "no recorder.log"
    echo '```'
    echo
    echo '## Kalshi log (last 10)'
    echo '```'
    tail -10 "$REPO_DIR/data/kalshi.log" 2>/dev/null || echo "no kalshi.log"
    echo '```'
    echo
    echo '## Latest QC report'
    local latest
    latest="$(ls -t "$REPO_DIR"/data/qc/*.md 2>/dev/null | head -1)"
    if [ -n "$latest" ]; then
        echo "source: \`$latest\`"
        echo '```'
        head -40 "$latest"
        echo '```'
    else
        echo "_none yet — run \`.venv/bin/python run_qc.py --once\`_"
    fi
}

# MATERIAL state only — deliberately excludes the wall clock and the log tails.
# This is what makes a SHORT timer affordable (D-073): polling every 2 minutes
# and publishing only when one of these changes means an interesting event is
# visible within ~2 minutes, while a quiet hour costs zero pushes. Including the
# timestamp here would make every poll a "change" and turn the branch into a
# heartbeat log, which is the thing a 15-minute interval was trying to avoid.
fingerprint() {
    for unit in commonwealth-recorder commonwealth-kalshi; do
        systemctl is-active "$unit" 2>/dev/null || echo unknown
        systemctl show "$unit" -p NRestarts -p ActiveEnterTimestamp --value 2>/dev/null
    done
    git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null
    df -P "$REPO_DIR" 2>/dev/null | awk 'NR==2 {print $5}'
    ls -t "$REPO_DIR"/data/qc/*.md 2>/dev/null | head -1
    # QC verdict line, so a new FAIL publishes even if the filename repeats.
    grep -m1 -i "^Result:" "$(ls -t "$REPO_DIR"/data/qc/*.md 2>/dev/null | head -1)" 2>/dev/null
    # Recorder death signatures since the last poll.
    journalctl -u commonwealth-recorder --since "-10min" 2>/dev/null |
        grep -ciE "traceback|killed|oom|error" || true
}

OUT="$(report)"

if [ "${1:-}" != "--publish" ]; then
    echo "$OUT"
    exit 0
fi

if [ -z "${GITHUB_STATUS_TOKEN:-}" ]; then
    echo "--publish needs GITHUB_STATUS_TOKEN (see docs/vps-observability.md)" >&2
    exit 2
fi

# Skip the push when nothing material moved, unless --force or the periodic
# liveness beat is due. The beat matters: a branch that goes quiet is ambiguous
# between "nothing happened" and "the publisher itself died", and those must not
# look the same to a reader.
STAMP_DIR="$REPO_DIR/data"
FP_FILE="$STAMP_DIR/.vps_status_fingerprint"
BEAT_FILE="$STAMP_DIR/.vps_status_lastbeat"
BEAT_SECONDS="${STATUS_BEAT_SECONDS:-3600}"
mkdir -p "$STAMP_DIR"

FP_NOW="$(fingerprint | md5sum | cut -d' ' -f1)"
FP_WAS="$(cat "$FP_FILE" 2>/dev/null || echo none)"
LAST_BEAT="$(cat "$BEAT_FILE" 2>/dev/null || echo 0)"
NOW_EPOCH="$(date +%s)"
BEAT_DUE=$(( NOW_EPOCH - LAST_BEAT >= BEAT_SECONDS ))

if [ "${2:-}" != "--force" ] && [ "$FP_NOW" = "$FP_WAS" ] && [ "$BEAT_DUE" -eq 0 ]; then
    echo "unchanged (fingerprint $FP_NOW) — not publishing"
    exit 0
fi
printf '%s' "$FP_NOW" > "$FP_FILE"
printf '%s' "$NOW_EPOCH" > "$BEAT_FILE"

# Publish from a scratch worktree so the recording node's own checkout is never
# touched: a status push must not be able to move the code the recorder runs.
WORKTREE="$(mktemp -d)"
trap 'git worktree remove --force "$WORKTREE" >/dev/null 2>&1; rm -rf "$WORKTREE"' EXIT

REMOTE="https://x-access-token:${GITHUB_STATUS_TOKEN}@github.com/abelmeyer/Commonwealth.git"

git fetch --quiet "$REMOTE" "$STATUS_BRANCH" 2>/dev/null \
    && git worktree add --quiet --detach "$WORKTREE" FETCH_HEAD \
    || git worktree add --quiet --detach "$WORKTREE" HEAD

mkdir -p "$WORKTREE/$(dirname "$STATUS_FILE")"
printf '%s\n' "$OUT" > "$WORKTREE/$STATUS_FILE"

git -C "$WORKTREE" add "$STATUS_FILE"
git -C "$WORKTREE" -c user.name="commonwealth-vps" \
    -c user.email="vps@commonwealth.local" \
    commit --quiet -m "vps status $(date -u '+%Y-%m-%d %H:%M UTC')" 2>/dev/null || {
        echo "nothing changed"; exit 0; }

# Force-push: this branch is a status snapshot, not history worth keeping, and
# it must never accumulate thousands of commits. It is not main and is excluded
# from CI, so nothing else reads its history.
git -C "$WORKTREE" push --quiet --force "$REMOTE" "HEAD:refs/heads/$STATUS_BRANCH" \
    && echo "published to $STATUS_BRANCH"
