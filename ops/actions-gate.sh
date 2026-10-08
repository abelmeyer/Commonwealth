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
# Overridable only for tests (tests/tools/test_actions_gate_tape.py): the
# droplet never sets either variable, so production always gets the two
# hardcoded paths below.
cd "${COMMONWEALTH_REPO:-/opt/commonwealth}"

req="${SSH_ORIGINAL_COMMAND:-}"
action="${req%% *}"
arg="${req#"$action"}"; arg="${arg# }"

# --- the tape (D-193) --------------------------------------------------------
# Four actions for shipping recorded tape to R2 from a GitHub-hosted runner
# (.github/workflows/tape-ship.yml). They take positional arguments, so they are
# dispatched HERE, before the line-count parsing below, each in its own arm, and
# every argument is matched against a fixed pattern before anything runs; the
# Python side (cornucopia/tape/gate.py) validates the same names again and
# against the disk. The droplet holds no cloud credential: R2 is the runner's.
#   tape-compact                               close yesterday: parts -> one file
#   tape-days                                  JSON of closed days + sha256 per file
#   tape-pull  <channel> <feed> <date> <file>  raw bytes of one closed file
#   tape-prune <channel> <feed> <date> <sha256> delete a day only if > 14 days old
#                                              AND the digest matches its bytes
tape_root=/opt/commonwealth/data/tape
tape_py=/opt/commonwealth/.venv/bin/python
tape_refuse() { echo "REFUSED: $1" >&2; exit 64; }
tape_args4() {
  # exactly four words, no more, each checked against its pattern below
  set -f
  # shellcheck disable=SC2086
  set -- $arg
  set +f
  [ "$#" -eq 4 ] || tape_refuse "'$action' takes exactly 4 arguments (got $#)"
  [[ "$1" =~ ^[a-z][a-z0-9_]{0,39}$ ]] || tape_refuse "bad channel"
  [[ "$2" =~ ^[A-Za-z0-9_]{1,32}\.[A-Za-z0-9_.-]{1,96}$ ]] && [[ "$2" != *..* ]] || tape_refuse "bad feed"
  [[ "$3" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || tape_refuse "bad date"
  t_ch="$1"; t_feed="$2"; t_date="$3"; t_last="$4"
}
case "$action" in
  tape-compact)
    [ -z "$arg" ] || tape_refuse "'$action' takes no argument"
    exec "$tape_py" -m cornucopia.tape.gate --root "$tape_root" compact
    ;;
  tape-days)
    [ -z "$arg" ] || tape_refuse "'$action' takes no argument"
    exec "$tape_py" -m cornucopia.tape.gate --root "$tape_root" days
    ;;
  tape-pull)
    tape_args4
    [[ "$t_last" =~ ^live-[A-Za-z0-9_-]{1,80}\.parquet$ ]] || tape_refuse "bad file name"
    exec "$tape_py" -m cornucopia.tape.gate --root "$tape_root" pull "$t_ch" "$t_feed" "$t_date" "$t_last"
    ;;
  tape-prune)
    tape_args4
    [[ "$t_last" =~ ^[0-9a-f]{64}$ ]] || tape_refuse "bad sha256"
    exec "$tape_py" -m cornucopia.tape.gate --root "$tape_root" prune "$t_ch" "$t_feed" "$t_date" "$t_last"
    ;;
esac

# The argument shapes allowed: a line count for the log tails, or (for
# tape-stream only) a channel/symbol/date triple validated in its own case
# arm below. Every other action takes no argument.
lines=60
if [ -n "$arg" ]; then
  case "$action" in
    kalshi-log|recorder-log|snapshot-log|qc-log)
      case "$arg" in
        ''|*[!0-9]*) echo "REFUSED: argument must be a line count (got '$arg')"; exit 64 ;;
      esac
      [ "$arg" -le 1000 ] || { echo "REFUSED: at most 1000 lines"; exit 64; }
      lines="$arg"
      ;;
    tape-stream) ;;  # shape (3 words: channel symbol date) checked in its own arm
    *) echo "REFUSED: '$action' takes no argument (got '$arg')"; exit 64 ;;
  esac
fi

py="${COMMONWEALTH_PY:-/opt/commonwealth/.venv/bin/python}"
units="commonwealth-recorder commonwealth-kalshi"
# D-192: every non-empty ArcticDB library except book_l2 is exported to R2.
# book_l2 is being deleted UNREAD (D-191, operator 2026-09-27) — it is never
# named in a tape-list/tape-stream allowlist, and is refused explicitly below
# on top of that so a typo in this list can never accidentally open it.
tape_channels="trades funding open_interest kalshi_book kalshi_trades kalshi_resolutions"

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
  qc-log)
    # D-192: the nightly QC report has written nothing since 09-16 — this is
    # read-only journal access to see why, nothing the QC unit itself prints.
    journalctl -u commonwealth-qc -n "$lines" --no-pager 2>&1 || echo "(no commonwealth-qc unit/journal)"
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
  disk)          df -h /; du -sh data/arctic data/arctic-snapshot data/tape data/tape/_spool data/qc data/*.log 2>/dev/null ;;
  preflight)     "$py" tools/preflight_first_trial.py --skip-tests || true ;;
  count-probe)   "$py" tools/kalshi_count_probe.py ;;
  snapshot)
    # Runs detached so the job log returns at once; read it with snapshot-log.
    nohup "$py" tools/snapshot_store.py --channels trades > data/snapshot.log 2>&1 &
    echo "snapshot started in the background (pid $!); poll with: snapshot-log"
    ;;
  tape-list)
    # D-192: JSON on stdout, read-only, one entry per non-book_l2 library.
    # tools/tape_list.py itself skips book_l2 by name and survives a config
    # entry (_arctic_cfg) whose directory the operator has already removed.
    "$py" tools/tape_list.py
    ;;
  tape-stream)
    # D-192: <channel> <symbol> <date>, streamed as Arrow IPC on stdout by
    # tools/stream_window.py. Every piece is validated here BEFORE it reaches
    # python, and every piece reaches python as a separate argv element
    # (never a shell string), so nothing a symbol/date contains — dots,
    # dashes, quotes, `;`, backticks — is ever interpreted as shell syntax.
    set -f          # word-split $arg without pathname expansion
    # shellcheck disable=SC2086
    set -- $arg
    set +f
    if [ "$#" -ne 3 ]; then
      echo "REFUSED: 'tape-stream' needs exactly 3 words: <channel> <symbol> <date> (got '$arg')"
      exit 64
    fi
    tchannel="$1"; tsymbol="$2"; tdate="$3"
    # $tchannel is the case WORD here, never spliced into a PATTERN, so a
    # value like '*' or 'trades|kalshi_book' matches nothing but itself —
    # no glob metacharacter in it can widen the allowlist.
    case "$tchannel" in
      trades|funding|open_interest|kalshi_book|kalshi_trades|kalshi_resolutions) ;;
      book_l2)
        echo "REFUSED: book_l2 is deleted unread (D-191) and never streamed"
        exit 64
        ;;
      *)
        echo "REFUSED: unknown or disallowed channel '$tchannel'. Allowed: $tape_channels"
        exit 64
        ;;
    esac
    case "$tdate" in
      [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;;
      *) echo "REFUSED: date must be YYYY-MM-DD (got '$tdate')"; exit 64 ;;
    esac
    [ -n "$tsymbol" ] || { echo "REFUSED: symbol must not be empty"; exit 64; }
    # Whether tsymbol actually exists in the library is verified inside
    # stream_window.py itself (an exact-match lookup against
    # lib.list_symbols() — never a shell interpolation); refusing here on
    # shape alone keeps this script free of any need to open the store.
    "$py" tools/stream_window.py --channel "$tchannel" --symbol "$tsymbol" --date "$tdate"
    ;;
  *)
    echo "REFUSED: unknown action '${action:-<empty>}'. Allowed: status pull restart-kalshi deploy-kalshi kalshi-log [N] recorder-log [N] snapshot-log [N] qc-latest qc-log [N] timers disk preflight count-probe snapshot tape-list 'tape-stream <channel> <symbol> <date>' install-units tape-compact tape-days tape-pull tape-prune"
    exit 64
    ;;
esac
