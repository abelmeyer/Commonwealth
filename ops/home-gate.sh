#!/usr/bin/env bash
# The only thing the home-node runner may run on the operator's Mac (D-190).
#
# .github/workflows/home.yml runs on the self-hosted runner labelled `home-node`
# and calls this script with one allowlisted action. Everything runs inside the
# operator's own checkout (~/Commonwealth) with its own virtualenv.
#
# What is deliberately NOT here, and must never be added:
#   * `intake.register` without --dry-run, `funnel.run` without --dry-run —
#     registration and trial spend are the operator's irreversible acts
#   * deleting recorded tape, anything touching the droplet's store
#   * anything that reads or prints .env or a secret
#   * a shell, `eval`, or a free-form argument
set -euo pipefail
R="${COMMONWEALTH_REPO:-$HOME/Commonwealth}"
cd "$R"
py="$R/.venv/bin/python"
raw="lmdb://$R/data/arctic-droplet-raw"
out="lmdb://$R/data/arctic-droplet-rebuilt"
channels="trades kalshi_trades book_l2 kalshi_book"
action="${1:-status}"
echo "== home-node $action  $(date -u +%FT%TZ)  at $(git -C "$R" log -1 --format=%h) on $(git -C "$R" rev-parse --abbrev-ref HEAD)"
case "$action" in
  status)
    git status -sb | head -5; df -h "$HOME" | tail -1
    du -sh data/arctic-droplet-raw data/arctic-droplet-rebuilt data/d2 data/arctic-backfill 2>/dev/null || true
    pgrep -f run_mlflow_server >/dev/null && echo "mlflow: running" || echo "mlflow: not running"
    pgrep -f cornucopia.kalshi.backfill >/dev/null && echo "kalshi backfill: RUNNING" || echo "kalshi backfill: not running"
    grep -c "FAILED" data/kalshi-backfill.log 2>/dev/null | sed "s/^/backfill FAILED lines: /" || true
    grep -E "^.*backfill (done|KX[A-Z]+15M:)" data/kalshi-backfill.log 2>/dev/null | tail -4 || true ;;
  pull)
    # The runner's launchd service has no GitHub credentials; update from the
    # checkout the workflow already made (same commit that was dispatched).
    src="${GITHUB_WORKSPACE:?pull runs only inside the workflow}"
    git fetch -q "$src" HEAD && git merge --ff-only FETCH_HEAD
    now=$(git rev-parse HEAD); want=$(git -C "$src" rev-parse HEAD)
    git log -1 --format="now at %h %s"
    [ "$now" = "$want" ] || { echo "PULL DID NOT REACH $want"; exit 1; } ;;
  store-copy)
    # D-188 step 1: copy the droplet's store home. Read-only on the droplet, and
    # refused while the recorder runs (a store copied mid-append is inconsistent).
    # Stopping the recorder stays an operator block.
    key="$HOME/.ssh/commonwealth"; host=root@64.225.31.215
    st=$(ssh -i "$key" -o BatchMode=yes "$host" 'systemctl is-active commonwealth-recorder' 2>&1 || true)
    [ "$st" = "inactive" ] || { echo "refused: droplet recorder is '$st', not inactive — the operator stops it first"; exit 65; }
    mkdir -p data/arctic-droplet-raw
    rsync -a -e "ssh -i $key -o BatchMode=yes" "$host:/opt/commonwealth/data/arctic/" data/arctic-droplet-raw/
    du -sh data/arctic-droplet-raw; du -sh data/arctic-droplet-raw/* | sort -h ;;
  backfill-tail)   tail -n 40 data/kalshi-backfill.log 2>&1 || echo "(no kalshi-backfill.log)" ;;
  rebuild-check)   for c in $channels; do "$py" tools/rebuild_store.py --source "$raw" --dest "$out" --channel "$c" --check || true; done ;;
  rebuild)         for c in $channels; do "$py" tools/rebuild_store.py --source "$raw" --dest "$out" --channel "$c"; done; du -sh data/arctic-droplet-rebuilt ;;
  mlflow-check)    "$py" tools/check_mlflow.py || true ;;
  venues-check)    "$py" tools/check_venues.py || true ;;
  t0007-rehearsal)
    "$py" tools/preflight_first_trial.py --tribute T-0007 --data-end 2024-06-28 --skip-tests || true
    "$py" -m intake.register tributes/reversal/T-0007-short-term-reversal.md --dry-run || true
    "$py" -m funnel.run T-0007 --dry-run --data-end 2024-06-28 || true ;;
  *) echo "refused: '$action' is not on the home-node allowlist (ops/home-gate.sh)"; exit 64 ;;
esac
