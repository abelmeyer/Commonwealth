#!/usr/bin/env bash
# The only thing the GitHub Actions deploy key may run on the droplet (D-180).
#
# Installed as a forced command in /root/.ssh/authorized_keys:
#   command="/opt/commonwealth/ops/actions-gate.sh",restrict ssh-ed25519 AAAA… commonwealth-actions
# so a session opened with that key never reaches a shell: sshd runs THIS
# script and hands it the requested command in $SSH_ORIGINAL_COMMAND. The
# script matches that against the fixed list below and refuses everything
# else. `restrict` additionally disables port/agent forwarding and ptys.
#
# What is deliberately NOT here, and must never be added:
#   * anything that restarts commonwealth-recorder — a restart resets the
#     72-hour zero-gap clock (SPEC §18 Phase 0; tools/preflight_first_trial.py)
#   * anything that reads or edits .env, or prints a secret
#   * a shell, `eval`, or a free-form argument passed to a command
# Editing this file changes what the key can do; it ships only through a
# reviewed PR to main and reaches the droplet on the next `pull`.
set -euo pipefail
cd /opt/commonwealth

req="${SSH_ORIGINAL_COMMAND:-}"
action="${req%% *}"
arg="${req#"$action"}"; arg="${arg# }"

# The one argument shape allowed: a line count for the two log tails.
lines=60
if [ -n "$arg" ]; then
  case "$action" in
    kalshi-log|recorder-log|snapshot-log) ;;
    *) echo "REFUSED: '$action' takes no argument (got '$arg')"; exit 64 ;;
  esac
  case "$arg" in
    ''|*[!0-9]*) echo "REFUSED: argument must be a line count (got '$arg')"; exit 64 ;;
  esac
  [ "$arg" -le 1000 ] || { echo "REFUSED: at most 1000 lines"; exit 64; }
  lines="$arg"
fi

py=/opt/commonwealth/.venv/bin/python
units="commonwealth-recorder commonwealth-kalshi"

case "$action" in
  status)
    echo "== $(date -u '+%Y-%m-%d %H:%M:%SZ')  $(git log -1 --format='%h %s' | cut -c1-90)"
    for u in $units; do
      printf '%-24s %s  restarts=%s  since=%s\n' "$u" "$(systemctl is-active "$u")" \
        "$(systemctl show -p NRestarts --value "$u")" "$(systemctl show -p ActiveEnterTimestamp --value "$u")"
    done
    systemctl list-timers --no-pager 'commonwealth-*' | sed -n '1,9p'
    df -h / | tail -1; free -m | sed -n '2p'
    echo "-- recorder.log:"; tail -3 data/recorder.log 2>/dev/null || echo "(no recorder.log)"
    echo "-- kalshi.log (last cycles):"; grep -E "cycle done" data/kalshi.log 2>/dev/null | tail -2 || echo "(no cycle line)"
    ;;
  pull)
    git pull --ff-only --quiet && git log -1 --format='now at %h %s' | cut -c1-100
    ;;
  restart-kalshi)
    systemctl restart commonwealth-kalshi; sleep 150
    systemctl is-active commonwealth-kalshi
    grep -E "cycle done|resolution|429|400" data/kalshi.log | tail -6
    ;;
  deploy-kalshi)
    git pull --ff-only --quiet && git log -1 --format='now at %h %s' | cut -c1-100
    systemctl restart commonwealth-kalshi; sleep 150
    systemctl is-active commonwealth-kalshi
    grep -E "cycle done|resolution|429|400" data/kalshi.log | tail -6
    ;;
  kalshi-log)    tail -n "$lines" data/kalshi.log ;;
  recorder-log)  tail -n "$lines" data/recorder.log ;;
  snapshot-log)  tail -n "$lines" data/snapshot.log 2>/dev/null || echo "(no snapshot.log yet)" ;;
  qc-latest)
    f="$(ls -1 data/qc/*.md 2>/dev/null | sort | tail -1)"
    [ -n "$f" ] && { echo "== $f"; cat "$f"; } || echo "(no QC report yet)"
    ;;
  timers)        systemctl list-timers --no-pager 'commonwealth-*' ;;
  disk)          df -h /; du -sh data/arctic data/arctic-snapshot data/qc data/*.log 2>/dev/null ;;
  preflight)     "$py" tools/preflight_first_trial.py --skip-tests || true ;;
  count-probe)   "$py" tools/kalshi_count_probe.py ;;
  snapshot)
    # Runs detached so the job log returns at once; read it with snapshot-log.
    nohup "$py" tools/snapshot_store.py --channels trades > data/snapshot.log 2>&1 &
    echo "snapshot started in the background (pid $!); poll with: snapshot-log"
    ;;
  *)
    echo "REFUSED: unknown action '${action:-<empty>}'. Allowed: status pull restart-kalshi deploy-kalshi kalshi-log [N] recorder-log [N] snapshot-log [N] qc-latest timers disk preflight count-probe snapshot"
    exit 64
    ;;
esac
