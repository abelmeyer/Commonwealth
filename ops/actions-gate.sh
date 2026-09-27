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

# install-units (W14, Round 20): the unit files the gate may copy from deploy/
# into $unit_dir, and the subset of timers it may enable and start. Fixed
# here, reviewed in git. NEVER commonwealth-recorder.service (a restart resets
# the 72-hour clock) and NEVER commonwealth-kalshi.service (the poller returns
# only by the operator's word) — the arm re-checks this at run time and
# tests/ops/test_install_units_gate.py pins it.
unit_dir=/etc/systemd/system
install_units="commonwealth-dsr-recheck.service commonwealth-dsr-recheck.timer"
install_timers="commonwealth-dsr-recheck.timer"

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
  install-units)
    for f in $install_units; do
      case "$f" in
        commonwealth-recorder.*|commonwealth-kalshi.*) echo "REFUSED: $f is never installed by the gate"; exit 64 ;;
      esac
      test -f "deploy/$f" || { echo "REFUSED: deploy/$f is missing (pull first?)"; exit 65; }
    done
    for t in $install_timers; do
      case "$t" in *.timer) ;; *) echo "REFUSED: only timers are started (got $t)"; exit 64 ;; esac
      case " $install_units " in *" $t "*) ;; *) echo "REFUSED: $t is not in the unit allowlist"; exit 64 ;; esac
    done
    for f in $install_units; do
      install -m 644 "deploy/$f" "$unit_dir/$f"
      echo "installed $f"
    done
    systemctl daemon-reload
    for t in $install_timers; do
      systemctl enable --now "$t"
      printf '%-36s %s\n' "$t" "$(systemctl is-active "$t")"
    done
    systemctl list-timers --no-pager 'commonwealth-*' | sed -n '1,12p'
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
    echo "REFUSED: unknown action '${action:-<empty>}'. Allowed: status pull restart-kalshi deploy-kalshi kalshi-log [N] recorder-log [N] snapshot-log [N] qc-latest timers disk preflight count-probe snapshot install-units"
    exit 64
    ;;
esac
