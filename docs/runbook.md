---
title: Home-node runbook
date: 2026-08-04
status: living
related: [D-047, D-049, D-043, D-039, D-042, D-191, D-192]
---

# Home-node runbook

Every command block here is **commands only** (macOS zsh parses `#` as
arguments, not comments — CLAUDE.md operator rule). Long-running processes go
to log files under `data/` so terminals stay clean.

> **Retired 2026-12-25 (D-211).** The droplet, the home-node runner and their workflows are gone.
> Blocks below that use them are history, not instructions.

## The `droplet` SSH alias

Every block below says `root@droplet`. The address itself is kept out of the repo (D-210):
GitHub Actions reads it from the `DROPLET_HOST` repository secret, and the home node reads it
from `~/.ssh/config`:

```
Host droplet
  HostName <address, from the DigitalOcean console>
  HostKeyAlias droplet
```

## Glossary — what the words mean

| Term | What it actually is |
|---|---|
| **home node** | The operator's MacBook Air. Not a terminal, not a window — the physical machine. Any terminal on it is "on the home node". |
| **VPS node** | A rented always-on Linux box (not provisioned yet). The second recorder; never sleeps. |
| **the repo** | `~/Commonwealth` on the home node. |
| **the recorder** | `run_recorder.py` — the cryptofeed → ArcticDB process. Must be running for D1 data to exist. |
| **72h clock** | The Phase 0 acceptance window: 72 hours of continuous recording, zero unexplained gaps. Any recorder death restarts it. |
| **the store** | ArcticDB at `data/arctic` — the irreplaceable tape. |
| **`activating`** | For the recorder and the Kalshi poller this never means "starting up": it is the pause between a death and the next restart attempt — a crash loop (D-150). |
| **asset class** | How the Capitol's Data page groups feeds: prediction markets (Kalshi, D3), crypto (Kraken, D1), equities (WRDS/CRSP, D2). One bar each, opening on every feed it records (D-149). |
| **the droplet** | The VPS `commonwealth-recorder` on DigitalOcean. Runs the recorder, the Kalshi poller and the Capitol's own export. |
| **R2** | Cloudflare's cheap cloud storage — the destination for the exported tape (D-191/D-192). Reached like Amazon S3 (same API), never like a filesystem you `ssh` into. |
| **feed-day** | One symbol's recorded rows for one UTC calendar day — the unit the tape export ships, verifies, and can resume by (D-192). |
| **manifest** | A small JSON receipt beside each feed-day's file in R2, recording its row count and a sha256 hash — the fact that lets a later run tell "already verified" from "still to do" without re-reading the data. |

## Is everything running?

```bash
cd ~/Commonwealth
pgrep -fl run_recorder.py || echo "RECORDER DOWN"
pgrep -fl run_mlflow_server || echo "MLFLOW DOWN"
tail -3 data/recorder.log
```

## Restart the recorder (after a sleep, crash, or code update)

Safe to run any time; the pkill clears a half-dead process first. A second
recorder against the same store now refuses to start (D-047 pid lock).

```bash
cd ~/Commonwealth
pkill -f run_recorder.py; sleep 3
source .venv/bin/activate
git checkout main && git pull
mkdir -p data
nohup caffeinate -is python run_recorder.py > data/recorder.log 2>&1 &
sleep 8
pgrep -fl run_recorder.py
tail -5 data/recorder.log
```

Healthy output: a pid line, then `added kraken: 3 symbols, channels=['l2_book', 'trades']`
and `Recorder started: node=home`. Harmless noise you can ignore:
`NotOpenSSLWarning` (macOS LibreSSL) and `Column trade_id does not have non
null elements` (an honestly-empty column).

## Start MLflow (the trial counter)

Must be up before any backtest ever runs (SPEC §3). Re-run after a reboot.

```bash
cd ~/Commonwealth
source .venv/bin/activate
mkdir -p data
nohup python run_mlflow_server.py > data/mlflow_server.log 2>&1 &
sleep 10
python tools/check_mlflow.py
```

Expect three `OK` lines ending in `global N = <count>`. UI: http://127.0.0.1:5000

**If the check reports HTTP 403 rather than a refused connection, MLflow is not
what answered.** macOS binds port 5000 to **AirPlay Receiver**, which replies
403 to everything and is on by default. That is what the 2026-09-12 preflight
hit. Turn it off in **System Settings → General → AirDrop & Handoff → AirPlay
Receiver** (on macOS 12 it lives in **System Preferences → Sharing**), then
start MLflow again. The alternative is to move MLflow with
`MLFLOW_PORT=5050`, but every tool here defaults to 5000, so freeing the port
is the smaller change. Distinguish the two answers before doing either:

```
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5000/health; curl -s http://127.0.0.1:5000/health | head -3
```

`403` with an empty body is AirPlay. A refused connection means MLflow is
genuinely not running. `200` with JSON is MLflow, healthy.

## MLflow as a launchd service (home node)

**Why this exists, in plain terms.** The block above (`nohup python
run_mlflow_server.py &`) works from an operator terminal, but it does NOT
work if the home-node GitHub Actions runner (`ops/home-gate.sh`, D-190) ever
tries to start MLflow itself: when a dispatched job ends, the runner kills
everything that job spawned, nohup or not — that is how job sandboxing
works, not a bug. MLflow being down is a stop condition (CLAUDE.md: "if
MLflow is down, do not run experiments"), and it must be up before trial #1
(T-0007), so it cannot depend on a human remembering to run the block above
after every reboot. **launchd** is the supervisor macOS itself ships (the
same role systemd plays on Linux servers): a small XML file (a "plist")
describing a command, and macOS starts it at login and restarts it if it
ever exits, independent of any terminal or Actions job. `ops/launchd/
com.commonwealth.mlflow.plist` is that file, checked into the repo so it
travels with the code; installing it is a one-time copy into
`~/Library/LaunchAgents` (the folder macOS scans for per-user services).

The plist cannot contain your real home directory path (property lists have
no `~` expansion), so it uses the placeholder `__HOME__`; the install block
below substitutes your actual `$HOME` with `sed` when it copies the file —
the checked-in copy in the repo is never edited in place.

Install and verify, on the **home node**:

```bash
cd ~/Commonwealth
mkdir -p data ~/Library/LaunchAgents
sed "s|__HOME__|$HOME|g" ops/launchd/com.commonwealth.mlflow.plist > ~/Library/LaunchAgents/com.commonwealth.mlflow.plist
pkill -f run_mlflow_server.py || true
sleep 2
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.commonwealth.mlflow.plist
sleep 5
source .venv/bin/activate
python tools/check_mlflow.py 2>&1 | tools/report.sh mlflow-launchd
```

Expected output: three `OK` lines ending in `global N = <count>`, then
`REPORTED <timestamp>-mlflow-launchd.txt` from the report script (CLAUDE.md
rule 11) — no screenshot or paste needed, the integrator reads the report
off the `home-node-reports` branch.

The `pkill` line stops an MLflow started earlier by the manual `nohup` block above,
if one is running: otherwise the launchd copy cannot bind port 5000, crash-loops under
`KeepAlive`, and `check_mlflow.py` still says OK because it is talking to the old process.
It prints nothing either way.

**The one line that can fail:** `launchctl bootstrap` refuses with "service
already loaded" if this LaunchAgent was bootstrapped before (e.g. a retry
after a plist edit). Unload it first, then repeat the block above:

```bash
launchctl bootout gui/$(id -u)/com.commonwealth.mlflow
```

Uninstall (stop MLflow being launchd-managed entirely), on the **home node**:

```bash
launchctl bootout gui/$(id -u)/com.commonwealth.mlflow
rm ~/Library/LaunchAgents/com.commonwealth.mlflow.plist
```

Expected output: no output on success; `Could not find specified service`
if it was already unloaded — harmless, it means this step is already done.

**Proposed follow-up, not built here:** a read-only `mlflow-status` action on
the home-node gate (`ops/home-gate.sh`) so the integrator can check the
service from a dispatched job without an operator block — see D-201 in
`docs/decisions-inbox/w18-mlflow-launchd.md` for the exact command and why
it stays a proposal.

## Kalshi poller (D3)

Self-test one cycle:

```bash
cd ~/Commonwealth
source .venv/bin/activate
python run_kalshi_poller.py --once
```

Run it continuously alongside the recorder:

```bash
cd ~/Commonwealth
source .venv/bin/activate
nohup python run_kalshi_poller.py > data/kalshi.log 2>&1 &
sleep 5
pgrep -fl run_kalshi_poller.py
```

## QC audit — what actually landed on disk

The honest check on the 72h clock: gaps, schema breaches, row counts.

```bash
cd ~/Commonwealth
source .venv/bin/activate
python run_qc.py --once
```

Report is written to `data/qc/YYYY-MM-DD.md`. Exit 0 = clean.

## Slack alerts

One-way only; the system can post notifications and nothing else (D-019/D-043).
Webhook URLs live in `.env` (gitignored, never committed).

```bash
cd ~/Commonwealth
source .venv/bin/activate
python -c "from dotenv import load_dotenv; load_dotenv(); import os; from cornucopia.recorder.alerts import SlackAlerter; print(SlackAlerter(os.environ['QC_SLACK_WEBHOOK_URL']).send('Test','Trading Games alert wiring works'))"
```

Expect `True` and a message in `#qc`.

### What the health alerts mean, and how often they post (D-187)

Every 15 minutes the droplet checks three things and posts to Slack only when
something *changes*: once when a problem starts, a `STILL:` reminder every 6
hours while it lasts, and a `RECOVERED:` message when it clears. So a message
means "look now", not background noise.

* **Droplet disk low** — less than 20% of the disk is free. A full disk
  stops every writer (it happened on 2026-09-16 and went unseen for 11 days).
* **Nightly QC report missing** — the newest report in `data/qc/` is more
  than 26 hours old, i.e. last night's audit did not produce one.
* **Recorder health** — a recorded feed has gone quiet. A new message comes
  only when the *list* of quiet feeds changes, not every time they get older.

The memory of what was already posted is `data/health/alert_state.json` on
the droplet. Deleting it is harmless: the next check simply re-posts whatever
is still wrong.

### Kalshi 15-minute books: one snapshot per market (D-187)

For KXBTC15M, KXETH15M and KXSOL15M the poller keeps only the order-book
snapshot taken just before the 8-minutes-to-close mark (the moment T-0008
decides), instead of one every 2 minutes — about 400 times less data for
those books. Their trades, and every other series, are recorded as before.
Each `cycle done` line in `data/kalshi.log` now ends with
`lead_books= lead_missed= lead_late= lead_no_close=`: `lead_books` should
tick up by about 3–4 every quarter hour; a `lead_missed` or `lead_no_close`
above zero means a market lost its snapshot and is worth a look.

### Install the standing timers through the runner (`install-units`)

The integrator can install the allowlisted timers on the droplet itself by
dispatching `droplet.yml` with action `install-units` (after a `pull`). Today
the list is the nightly DSR re-check (`commonwealth-dsr-recheck.timer`). It
copies the unit files, reloads systemd, and starts only those timers; it can
never install or start the recorder or the Kalshi poller.

## Sleep behavior — the thing that keeps killing the clock

`caffeinate -is` stops *idle* sleep while on AC power. It does **not** stop
lid-close sleep: closing the lid on an Apple-silicon laptop sleeps the machine
unless an external display is attached. So while the home node is the only
recorder: **plugged in, lid open**. This constraint is the entire argument for
the VPS node (see PROGRESS blocked table).

---

# VPS node runbook (D-053)

The VPS is the **primary** recorder: always on, never sleeps, no babysitting.
The laptop reverts to a dev machine that may sleep freely.

## Provisioning (operator, one time)

**Provider: DigitalOcean** — billed in USD, best docs, resize in two clicks.
Cheapest reliable spec for this workload:

- Droplet → **Ubuntu 24.04 LTS**
- **Basic / Regular · $6/mo** (1 vCPU, 1 GB RAM, 25 GB SSD)
- Region **NYC3**
- Authentication: **SSH key** (not password)
- Hostname: `commonwealth-recorder`

$6 is the starting point, not a commitment: if the recorder gets memory-tight
we resize to the $12 2 GB droplet in-place from the dashboard. Starting small
and scaling on evidence is D-046's doctrine, and the resize is reversible.

Vultr and Akamai/Linode offer the same thing at $5; the $1 buys DigitalOcean's
documentation, which is worth more than the dollar on a first VPS.

Paste the droplet's IP back; the bootstrap block below fills in from there.

## Bootstrap (run once on the VPS, as root)

```bash
apt-get update && apt-get install -y python3-venv python3-pip git
git clone https://github.com/abelmeyer/Commonwealth.git /opt/commonwealth
cd /opt/commonwealth
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt
mkdir -p data
```

## Configure (VPS)

`RECORDER_NODE_ID` must differ from the home node so the two feeds stay
distinguishable. `BOOK_MAX_DEPTH=10` bounds disk growth to roughly an order of
magnitude below full depth — top-of-book is what microstructure work needs.

```bash
cd /opt/commonwealth
cat >> .env <<'ENVEOF'
RECORDER_NODE_ID=vps-nyc3
RECORDER_BOOK_MAX_DEPTH=10
ENVEOF
.venv/bin/python tools/check_venue_access.py
```

Expect `OK kraken reachable`.

## Run under systemd (survives reboots, restarts on crash)

The unit is a file in the repo — `deploy/commonwealth-recorder.service` — so
it can be diffed and reviewed. It was a heredoc here until 2026-09-12, which
meant the one unit the whole data clock depends on lived in prose (D-150).
Copy it, do not retype it:

```bash
cd /opt/commonwealth
cp deploy/commonwealth-recorder.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now commonwealth-recorder
sleep 15
systemctl is-active commonwealth-recorder
tail -5 /opt/commonwealth/data/recorder.log
```

Expect `active` and `added kraken: 3 symbols`. `sleep 15` clears the unit's
10-second restart hold-off, so `activating` here means a crash loop, not a
slow start — see that section below. **This is the 72h clock's real start** —
systemd restarts the process on crash and on reboot, so the clock survives
everything short of the droplet being destroyed. Install
`commonwealth-recorder-health.timer` with it (the §deploy block): nothing
else on the box notices a recorder that is dying.

## Day-to-day (VPS)

```bash
systemctl status commonwealth-recorder --no-pager
tail -20 /opt/commonwealth/data/recorder.log
df -h /
```

Update to the latest code — **NOT while a zero-gap clock is running.** The
restart kills the recorder process, which resets the 72h acceptance window.
While a clock is live, `git pull` alone is always safe (the running process
keeps its already-loaded code); save the restart for after the clock completes.

```bash
cd /opt/commonwealth
git pull
systemctl restart commonwealth-recorder
systemctl is-active commonwealth-recorder
```

## How VPS blocks are written (D-065) — read this before copying one

Every VPS block below is a **single `ssh` line with the remote commands quoted
inside it**, never `ssh` on one line followed by loose commands on the next.
This is not style. On 2026-08-06 a multi-line block whose first line was `ssh`
lost its remaining six lines: the local terminal echoed them while the SSH
handshake was still completing, and they were swallowed before the remote shell
existed. The QC audit that block was supposed to run simply never ran, and
nothing in the output said so — it looked like a clean session.

The quoted form is atomic: the commands travel as one argument and either all
run remotely or the connection fails loudly.

If a block is already being pasted into a shell **on the VPS**, its leading
`ssh` line will fail with `Permission denied (publickey)` (the key lives on the
Mac, not the droplet) and the rest still runs correctly. That warning is
cosmetic in that situation.

## One-command VPS status (D-065)

Replaces the three separate ask-blocks. Read-only — it inspects units, disk,
logs and the latest QC report and starts/stops nothing. Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && bash tools/vps_status.sh'
```

Paste the whole markdown block back. To make this automatic (no operator in the
loop at all), see `docs/vps-observability.md` and the publish section below.

## Run the QC audit on the VPS (D-064)

`run_qc.py --once` audits the last 24h of the store in place: gap scan
(including window edges), pandera schema audit, row counts. It only READS the
store — concurrent reads beside the live recorder are supported by ArcticDB —
so it is safe to run any time, including mid-clock. Exit code 0 means the
audit found nothing; the report lands in `data/qc/YYYY-MM-DD.md` either way.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && .venv/bin/python run_qc.py --once; echo "exit=$?"; cat "data/qc/$(ls -t data/qc | head -1)"'
```

Paste back the `exit=` line and the report. This is how the 72h acceptance is
evidenced — the claim "zero unexplained gaps" is read from this report, not
from the absence of Slack alerts. While the pre-D-060 recorder build is still
running, **trade**-gap findings up to 300s are expected false positives
(D-060); any **book** gap over 30s is real.

## Launch the D3 Kalshi poller on the VPS (D-064) — ✅ DONE 2026-08-06

Kept for reference and for rebuilding the node from scratch. The unit is
installed and `active`; to restart it after a code update, use the block in
"Restart the Kalshi poller" below instead — it is the safe one to run mid-clock.

The poller shares the recorder's ArcticDB store (its own `kalshi_book` /
`kalshi_trades` libraries — no symbol overlap with the recorder, which is the
condition ArcticDB requires for concurrent multi-process writes). It runs as
its own systemd unit, so starting it never touches the recorder process or
the 72h clock. All deps are already in the VPS venv (`requirements.txt`).

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && { grep -q KALSHI_NODE_ID .env || echo "KALSHI_NODE_ID=vps-nyc3" >> .env; } && .venv/bin/python run_kalshi_poller.py --once'
```

Expect the summary line: `markets=` (~347), `book_rows=` and `trade_rows=`
both non-zero, `failures=0`. If that is green, install the long-lived unit:

```bash
cat > /etc/systemd/system/commonwealth-kalshi.service <<'UNITEOF'
[Unit]
Description=Commonwealth D3 Kalshi poller
After=network-online.target

[Service]
WorkingDirectory=/opt/commonwealth
ExecStart=/opt/commonwealth/.venv/bin/python run_kalshi_poller.py
Restart=always
RestartSec=10
StandardOutput=append:/opt/commonwealth/data/kalshi.log
StandardError=append:/opt/commonwealth/data/kalshi.log

[Install]
WantedBy=multi-user.target
UNITEOF
systemctl daemon-reload
systemctl enable --now commonwealth-kalshi
sleep 8
systemctl is-active commonwealth-kalshi
tail -5 /opt/commonwealth/data/kalshi.log
```

Expect `active` and a first-cycle summary in the log. Day-to-day it joins the
recorder checks:

```bash
systemctl status commonwealth-kalshi --no-pager
tail -10 /opt/commonwealth/data/kalshi.log
```

## Restart the Kalshi poller (D-066)

**Safe mid-clock.** The Kalshi poller is a different process from the recorder;
restarting it does not touch `commonwealth-recorder` and cannot reset the 72h
zero-gap window. Use this after any code update that touches `cornucopia/kalshi`.
Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && systemctl restart commonwealth-kalshi && sleep 150 && systemctl is-active commonwealth-kalshi && grep -E "cycle done|trade-size|unparseable" data/kalshi.log | tail -5'
```

Expect `active`, one `cycle done:` line, and — the point of the D-066 build —
any `trade-size` warning showing the RAW count value behind the ~1,600
`dropped_unparseable` trades per cycle. Paste those lines back; they decide
whether the rounding is wrong or the trades are genuinely empty.

## Add the Kalshi Slack webhook to the VPS

The VPS logs `alert (no webhook configured)` because only the recorder's
webhook is in its `.env`. Alerting is log-only until this is added — harmless,
but the poller's failure alerts are not reaching the phone. Run on the home
node, substituting the `#qc` webhook URL already in the Mac's `.env`.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'grep -q KALSHI_SLACK_WEBHOOK_URL /opt/commonwealth/.env || echo "KALSHI_SLACK_WEBHOOK_URL=PASTE_URL_HERE" >> /opt/commonwealth/.env; systemctl restart commonwealth-kalshi; sleep 5; systemctl is-active commonwealth-kalshi'
```

## Publish VPS status automatically (D-065)

Turns the paste-back loop into a channel any Claude session reads by itself.
Requires a **fine-grained** GitHub token: github.com → Settings → Developer
settings → Personal access tokens → Fine-grained tokens → Generate new token →
Repository access: **Only select repositories** → `abelmeyer/Commonwealth` →
Repository permissions: **Contents: Read and write** → Generate.

That token can write to this one repo and nothing else. It is not shell access
to the droplet, and it never enters a Claude session. Rationale in
`docs/vps-observability.md`.

Run on the home node, substituting the generated token:

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'echo "GITHUB_STATUS_TOKEN=PASTE_TOKEN_HERE" >> /opt/commonwealth/.env && cd /opt/commonwealth && set -a && . ./.env && set +a && bash tools/vps_status.sh --publish'
```

Expect `published to ops/vps-status`. Then install the 15-minute timer:

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cat > /etc/systemd/system/commonwealth-status.service <<UNITEOF
[Unit]
Description=Publish Commonwealth VPS status

[Service]
Type=oneshot
WorkingDirectory=/opt/commonwealth
EnvironmentFile=/opt/commonwealth/.env
ExecStart=/bin/bash /opt/commonwealth/tools/vps_status.sh --publish
UNITEOF
cat > /etc/systemd/system/commonwealth-status.timer <<UNITEOF
[Unit]
Description=Publish Commonwealth VPS status (polls 2min, pushes on change)

[Timer]
OnBootSec=5min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
UNITEOF
systemctl daemon-reload && systemctl enable --now commonwealth-status.timer && systemctl list-timers commonwealth-status.timer --no-pager'
```

### Cadence (D-073)

The timer above polls every **2 minutes** and publishes only when *material*
state changes — unit states, restart counts, deployed commit, disk bucket, the
latest QC verdict, or recorder error/OOM signatures in the last 10 minutes. A
quiet hour therefore costs **zero** pushes, while a recorder restart or a failed
audit is readable within ~2 minutes.

A liveness beat publishes hourly regardless (`STATUS_BEAT_SECONDS`, default
3600). Without it, a silent branch would be ambiguous between "nothing
happened" and "the publisher itself is dead" — and those must never look the
same to a reader.

To force a publish now, ignoring the fingerprint:

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && set -a && . ./.env && set +a && bash tools/vps_status.sh --publish --force'
```

## `activating` means a crash loop, not a slow start (D-150)

`systemctl is-active commonwealth-recorder` printing **`activating`** is not
"still starting up". The unit is `Type=simple` with no readiness signal, so
systemd calls it `active` the instant the process is spawned — before the
config loads, before the store opens, before Kraken answers. The only
`activating` it can ever show is the 10-second hold-off *after a death*. It
also exits non-zero, which is why an `&&`-joined block stops there and you
never see the lines that would explain it.

Diagnose first, read-only, `;`-joined so no step can swallow another. It
prints the two `RECORDER_BOOK*` lines from `.env` — depth numbers, nothing
secret — because those decide the most likely cause. Run on the **home node**:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; systemctl show commonwealth-recorder -p ActiveState -p SubState -p NRestarts -p ExecMainStatus -p ExecMainCode; systemctl is-active commonwealth-kalshi; journalctl -u commonwealth-recorder -n 12 --no-pager; tail -25 data/recorder.log; grep -E "^RECORDER_BOOK" .env; grep -A2 "^  kraken:" config/d1_universe.yaml | grep channels; git log --oneline -1; free -m | head -2; df -h / | tail -1'
```

How to read it:

| what the paste shows | cause |
|---|---|
| `ValidationError … book_record_depth=10 exceeds book_max_depth=3`, and **no** `starting recorder` line | the `.env` still has `RECORDER_BOOK_MAX_DEPTH=3` from 2026-08-06. The D-114 code deployed on 08-31 refuses it, and `channels: [trades]` does **not** switch that guard off (`cornucopia/recorder/MIGRATION-D114-book-depth.md`). Fix: delete that one line |
| `starting recorder`, then `No space left on device` | the disk, again (D-078/D-079) |
| `code=killed, status=9/KILL` + a kernel line naming the process | OOM on the 1 GB box (D-071) |
| `another recorder (pid N) already holds` | a stale `data/recorder.pid` |

**Confirmed on 2026-09-12**: the paste was the first case, word for word —
`ValidationError … book_record_depth=10 exceeds book_max_depth=3`,
`RECORDER_BOOK_MAX_DEPTH=3`, `channels: [trades]`, `NRestarts=429`,
`SubState=auto-restart`, and `commonwealth-kalshi` `inactive`. It also showed
**`/dev/vda1 24G 23G 256M 99%`** — the box that has already died of disk-full
twice was 256 MB from doing it again, and a recorder cannot start into that
even with a valid config.

So the fix block does both, in one pass: it frees the two things that are
always safe to free (the systemd journal, which had been absorbing 52,000
crash-loop restarts, and the apt cache), then deletes the dead setting,
restarts both units, waits past the 10-second hold-off, and prints what
happened. `df` prints before and after, so the paste says how much the
cleanup actually bought. `.env` is copied to `.env.bak` first. Run on the
**home node**:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && df -h / | tail -1 && cp .env .env.bak && journalctl --vacuum-size=100M > /dev/null 2>&1 && apt-get -qq clean && sed -i "/^RECORDER_BOOK_MAX_DEPTH=/d" .env && systemctl restart commonwealth-recorder && systemctl enable --now commonwealth-kalshi && sleep 15; df -h / | tail -1; systemctl is-active commonwealth-recorder; systemctl is-active commonwealth-kalshi; systemctl show commonwealth-recorder -p NRestarts --value; tail -8 data/recorder.log; tail -4 data/kalshi.log'
```

Expected: two `df` lines with the second one freer, then `active`, `active`,
a restart count that stops climbing, and `added kraken: 3 symbols,
channels=['trades']` in the recorder log.

**Read the second `df` line before anything else.** Trades-only recording is
about 2 MB a day (198,832 trades over 72 hours was 4.9 MB, D-144), so a
couple of gigabytes free is comfortable for months — but if the cleanup
freed little and the box is still near 99%, the store itself is the problem,
not the log, and the next step is `tools/archive_store.py --cutoff <date>
--archive --prune` (archive first, verify, then delete — never the other way
round), **not** `tools/rebuild_store.py`, which copies the store and needs
room for a second copy that does not exist.

## Resize the droplet to the $12 plan, then reclaim the store (2026-09-12)

Chosen by the operator over the free-but-slow alternative. The $12 Basic plan
is **2 GB RAM / 1 vCPU / 50 GB disk**: it doubles the disk, which is what the
rebuild needs room for, and doubles the memory, which removes the
out-of-memory risk that killed this box twice (D-071, D-078). DigitalOcean
can grow a disk and can never shrink one, so this is a one-way door on the
disk and reversible on nothing else; at $12/mo it is the cheapest plan that
ends the problem rather than postponing it.

**Step 1 — stop the units cleanly and power off.** A resize needs the droplet
off, and an LMDB store should not be mid-write when that happens. On the
**home node**:

```
ssh -i ~/.ssh/commonwealth root@droplet 'systemctl stop commonwealth-recorder commonwealth-kalshi && sync && systemctl is-active commonwealth-recorder; systemctl is-active commonwealth-kalshi; shutdown -h now'
```

The ssh session drops as the box goes down; `inactive` twice before that is
the expected output, and a dropped connection at the end is success, not a
failure.

**Step 2 — resize, in the browser.** <https://cloud.digitalocean.com/droplets>

1. Click **commonwealth-recorder** (the only droplet).
2. Left-hand menu: **Resize**.
3. The page offers two kinds of resize. Choose **Disk, CPU and RAM** — the
   other one ("CPU and RAM only") leaves the disk at 25 GB and is the whole
   reason for doing this. This choice is permanent: the disk can never be
   made smaller again.
4. Plan type **Basic**, then **Regular** (the disk-and-RAM plans, not
   Premium Intel/AMD unless you want to pay more for a faster CPU we do not
   need). Pick the **$12/mo — 2 GB / 1 vCPU / 50 GB** card.
5. Click **Resize**. It takes a few minutes and the droplet stays off.
6. When it finishes, **Power on** from the droplet's top-right control.

**Step 3 — confirm the disk grew and the units came back.** Both units are
`enabled`, so they start on boot. On the **home node**, a minute after power
on:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; df -h / | tail -1; free -m | head -2; systemctl is-active commonwealth-recorder; systemctl is-active commonwealth-kalshi; tail -4 data/recorder.log'
```

Expect a 49G filesystem with ~26 GB available, ~2 GB of memory, `active`
twice, and a fresh `starting recorder` line. **If `df` still says 24G**, the
filesystem did not grow with the disk: run `resize2fs /dev/vda1` and check
again — DigitalOcean's image normally does this at boot, but a resize that
lands mid-boot occasionally skips it.

**Step 4 — reclaim the store.** Only now is there room. The store holds 104.7
million rows in 21.6 GB at roughly six times the size a well-encoded copy
needs; rebuilding writes a fresh store of about 3 GB. The recorder is stopped
for the copy, because a store being appended to while it is copied loses
whatever lands during the copy. Cheap channel first, exactly as
`tools/rebuild_store.py`'s own header sets out:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && systemctl stop commonwealth-recorder commonwealth-kalshi && .venv/bin/python tools/rebuild_store.py --channel trades --check; df -h / | tail -1'
```

That one is read-only (`--check`). The copies themselves, one channel per
block, each verified before the next:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && .venv/bin/python tools/rebuild_store.py --channel trades; df -h / | tail -1'
```

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && .venv/bin/python tools/rebuild_store.py --channel kalshi_trades && .venv/bin/python tools/rebuild_store.py --channel kalshi_book; df -h / | tail -1'
```

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && .venv/bin/python tools/rebuild_store.py --channel book_l2; df -h / | tail -1'
```

The old store comes out only after every channel reports a verified copy, and
that deletion is the one irreversible step here: recorded tape cannot be
bought back (D-011). It gets its own block, written when the verification
lines are in hand.

## The droplet's disk: what is actually on it, and how to get it back

Measured 2026-09-12, after the fix block freed six megabytes and settled
what is *not* filling the box:

```
book_l2         3 symbols   70,576,648 rows   16.09 GB   228.0 B/row
kalshi_book   320 symbols   33,490,974 rows    5.04 GB   150.4 B/row
trades          3 symbols      549,523 rows    0.46 GB   845.8 B/row
kalshi_trades 319 symbols      124,444 rows    0.02 GB   190.7 B/row
TOTAL                      104,741,589 rows   21.62 GB
```

This is **not** August's picture. D-094 found 8.8M book rows at 2,063 B/row —
pathological retained-version bloat, since fixed. Today's 228 B/row is the
writer behaving: 104.7 million rows is genuinely a lot of tape for a 24 GB
disk. There is still real overhead (a book row's payload is about 34 bytes,
and well-encoded columnar storage lands at 15–40 B/row), so a rebuild would
shrink 21.6 GB to roughly 3 GB — but **a rebuild writes its output before it
can free anything, and there are 255 MB free.** That is the whole problem in
one sentence.

Three ways out, cheapest first:

1. **Copy the store to the home node, delete it on the droplet, rebuild it
   there, copy the compacted store back.** No purchase, no data lost: the
   home node has the room the droplet does not. Two transfers of 21 GB and
   ~3 GB over the tailnet.
2. **Attach a DigitalOcean block-storage volume** (about $1/mo per 10 GB,
   detachable), rebuild onto it, delete the old store, move the compacted
   store back, detach the volume. One small charge, one evening.
3. **Give up the `book_l2` tape** — 16 GB of the 21 GB, and the one channel
   our own QC refuses (depth-capped without removals; it reconstructs a
   crossed book in 120 of 120 sampled states, D-114/D-128) and that D-144
   switched off. Deleting it is the fastest fix and the only irreversible
   one: recorded tape cannot be bought back (D-011). It is the operator's
   call, never an agent's, and option 1 keeps the tape *and* fixes the disk.

Whichever is chosen, the ordering rules do not change: the recorder is
stopped for the copy (a store being appended to while it is copied loses
whatever lands during the copy), `tools/rebuild_store.py` verifies before
anything is deleted, and the delete is a separate deliberate act with the
verification line in hand.

Measure again any time, read-only, on the **home node**:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; df -h / | tail -1; du -sh data/* 2>/dev/null | sort -h | tail -8; .venv/bin/python tools/store_stats.py'
```

## ⚠️ Did the OOM kill the recorder? (D-071)

Run this FIRST after any OOM event. `ActiveEnterTimestamp` is when the recorder
process last started: if it is later than the 72h clock's start
(2026-08-05 20:15 UTC), systemd restarted it and **the clock reset to that
time**. The `journalctl` line names which process the kernel actually killed.
Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'systemctl show commonwealth-recorder -p ActiveEnterTimestamp -p NRestarts --value; journalctl -k --since "-6h" | grep -i "killed process" | tail -5; free -m'
```

`NRestarts=0` and an `ActiveEnterTimestamp` of 2026-08-05 20:15 UTC means the
recorder never died and the clock is intact.

## Add swap (D-071) — the OOM mitigation that does NOT touch the recorder

The droplet has 1 GB of RAM and no swap, so any memory spike kills the largest
process. Adding swap is safe mid-clock: it starts no service, stops no service,
and the recorder never notices. Do this before re-running the QC audit. Run on
the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && grep -q "/swapfile" /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab; free -m'
```

Expect a non-zero `Swap:` row. **Do not resize the droplet instead** — a resize
reboots the box, which restarts the recorder and resets the 72h clock. Resizing
is fine after ~2026-08-08 20:15 UTC.

## Re-run the QC audit (streaming build, D-071)

The audit now reads the window in slices, so its memory use is independent of
how much history it covers. `QC_CHUNK_MINUTES` lowers the slice further if 30
minutes is still too much. Run on the home node.

**Start with a SHORT window.** The audit has failed twice (OOM, then a stall on
~700 tiny D3 feeds), so prove the pipeline on 2 hours before asking it for 24.
A 2h window is also a real gap check — it just covers less ground.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && QC_WINDOW_HOURS=2 .venv/bin/python run_qc.py --once; echo "exit=$?"; ls -t data/qc | head -1'
```

It now prints progress as it goes (`auditing expected feed …`, `auditing N
observed-only kalshi_book feeds`, then every 50). **Silence means a problem;
output means it is working.** Once a 2h run completes, the full window is:

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && nohup .venv/bin/python run_qc.py --once > data/qc_run.log 2>&1 & sleep 120; tail -5 data/qc_run.log'
```

That one backgrounds the run so a long audit does not hold your terminal; check
back with `tail -20 /opt/commonwealth/data/qc_run.log`.

`exit=0` is a clean audit; any other value means findings, and the report names
them. Then print the report:

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cat "/opt/commonwealth/data/qc/$(ls -t /opt/commonwealth/data/qc | head -1)"'
```

## What restarted the recorder? (D-075)

`NRestarts=0` with a fresh `ActiveEnterTimestamp` means systemd did not restart
it — so either the droplet rebooted or someone ran `systemctl restart`. This
distinguishes them: if boot time is close to the recorder's start time, it was a
reboot. Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'uptime -s; systemctl show commonwealth-recorder -p ActiveEnterTimestamp --value; journalctl -u commonwealth-recorder --since "2026-08-06 05:30" --until "2026-08-06 06:30" --no-pager | head -20'
```

## Settle what Kalshi's `count_fp` means (D-072)

Decides whether 4% of D3 trades are genuine dust or whether every recorded
trade size is 100× too small. Read-only — GETs public market data, writes
nothing. Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --quiet && .venv/bin/python tools/kalshi_count_probe.py'
```

Paste the whole output. It ends with a READING line naming (A), (B), or
INCONCLUSIVE; the parser stays unchanged until it does.

## Install the standing units on the droplet — the "§deploy" block (B2)

Three timers watch what the recorder and the poller are doing and what the
Cryochamber is holding. None of them exists on the droplet yet, which is why a
crash loop ran 52,000 times in August with nobody to notice (D-150), and why no
nightly QC report has been written since. They are `oneshot` units: the timer
*is* the schedule, and nothing here ever touches the recorder process (that
invariant is enforced by a test in `tests/flows/`).

| unit | what it does | cadence |
|---|---|---|
| `commonwealth-recorder-health.timer` | reads the **store** and alerts when a feed has gone quiet — the check the recorder's own process cannot make about itself | every 15 min |
| `commonwealth-qc.timer` | the nightly audit: gaps, schema, missing feeds → `data/qc/YYYY-MM-DD.{md,json}` (and from there, the Capitol's Data page) | 03:30 UTC |
| `commonwealth-warden.timer` | the nightly Cryochamber sweep: for every frozen tribute, does every one of its pre-registered revival conditions hold tonight? → `data/warden.log` | 04:00 UTC |
| `commonwealth-bench.timer` | the daily Bench review: for every benched tribute, summarise its shadow-trading record and, if an `ExitPolicy` is stated, form an exit/re-promotion recommendation → `data/bench.log` | 05:00 UTC |
| `commonwealth-reconcile.timer` | the hourly reconciliation sweep: read each pod's latest SPEC §12 report, alert within the hour on any mismatch, record the verdict → `data/reconcile.log` | hourly |
| `commonwealth-dsr-recheck.timer` | the nightly RULES §2 standing re-check: for every currently judged/ALIVE tribute, re-read today's trial count and recompute DSR; a tribute that no longer clears is recorded `judged -> cryo` (reason `dsr_decay`) → `data/dsr_recheck.log` | 04:30 UTC |

The Warden runs half an hour after QC on purpose, so it judges data QC has just
checked. It is the one unit here that can *change* something — a frozen tribute
whose conditions all hold is re-entered to the Arena, which spends an MLflow
trial — so it is deliberately conservative in two ways. A predicate whose
reading is missing, unusable or more than two days old does **not** count as
satisfied: the tribute stays frozen, the run exits non-zero, and the alert
fires (D-155). And until `WARDEN_REVIVAL_DATA_START` is set in
`/opt/commonwealth/.env`, the last step — the re-entry itself — refuses rather
than guessing how far back the re-run should reach. Everything up to that point
still runs, so the sweep is useful before that decision is made.

Bench (05:00, after the Warden) and reconciliation (hourly) are the last two
standing loops SPEC §16/§9/§12 call for. Neither can do anything real yet:
`python -m flows.bench_flow` exits 1 today because the roster of currently-
benched tributes is lifecycle state that has no store in this repo, and
`python -m flows.reconcile_flow` exits 1 because the venue-statement source
SPEC §12 compares against needs the Victors' Village execution shell, also not
built. Installing them now is what makes that gap visible in
`systemctl --failed` from day one instead of silently, the same posture as the
other three units — see each service file's own header comment for the exact
exit-code meanings (0 ran, 2 honestly nothing to do yet, 1 failed).

Run on the **home node**. Expected: six `active (waiting)` lines and the next
fire times.

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --ff-only --quiet && cp deploy/commonwealth-qc.service deploy/commonwealth-qc.timer deploy/commonwealth-recorder-health.service deploy/commonwealth-recorder-health.timer deploy/commonwealth-warden.service deploy/commonwealth-warden.timer deploy/commonwealth-bench.service deploy/commonwealth-bench.timer deploy/commonwealth-reconcile.service deploy/commonwealth-reconcile.timer deploy/commonwealth-dsr-recheck.service deploy/commonwealth-dsr-recheck.timer /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now commonwealth-qc.timer commonwealth-recorder-health.timer commonwealth-warden.timer commonwealth-bench.timer commonwealth-reconcile.timer commonwealth-dsr-recheck.timer; systemctl is-active commonwealth-qc.timer; systemctl is-active commonwealth-recorder-health.timer; systemctl is-active commonwealth-warden.timer; systemctl is-active commonwealth-bench.timer; systemctl is-active commonwealth-reconcile.timer; systemctl is-active commonwealth-dsr-recheck.timer; systemctl list-timers --no-pager | head -9'
```

To see the first health pass without waiting 15 minutes:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; systemctl start commonwealth-recorder-health.service; sleep 5; tail -12 data/recorder_health.log'
```

To see a Warden sweep without waiting for 04:00 — safe to run at any time, and
with the Cryochamber empty it reports `0 evaluated` and exits 0:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; systemctl start commonwealth-warden.service; sleep 5; tail -20 data/warden.log'
```

To see a Bench pass or a reconciliation sweep without waiting for their next
fire time — safe to run at any time; today both are expected to fail (exit 1)
with a `NotImplementedError` naming the still-unbuilt lifecycle store, and that
red `systemctl status` is the correct, honest answer until it is built:

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth; systemctl start commonwealth-bench.service; systemctl start commonwealth-reconcile.service; sleep 5; systemctl is-active commonwealth-bench.service; systemctl is-active commonwealth-reconcile.service; tail -5 data/bench.log; tail -5 data/reconcile.log'
```

## The pending Supabase migrations — the "§migrations" block (B1)

Nine migrations are drafted in `supabase/migrations/`; **three are applied**
(`system_of_record_v1`, `mechanism_floor_and_sign`, `verdict_evidence`). The
other six are listed below with what each one buys. **None of them blocks
trial #1** — a tribute registers and a verdict is written today — so they are
applied one at a time, on the operator's item-by-item approval (the standing
instruction from 2026-08-12), not as a batch.

| migration | what it adds | needed for |
|---|---|---|
| `lifecycle_integrity` | state-transition constraints on the lifecycle columns | Phase 6 hardening |
| `holdout_crystallization` | database-side guard on the crystallized holdout dates | belt-and-braces over the Python guard (D-120) |
| `manifest_parity` | constraint that a row's manifest fields match the committed manifest | intake hardening |
| `realtime_publication` | Supabase realtime on the roster tables | Mission Control push |
| `regime_readings` | the Observatory's regime table | Phase 7 |
| `village_persistence` | Victors' Village positions and mandates | Phase 5 |

To see which the database itself thinks are applied (read-only):

```
cd ~/Commonwealth && source .venv/bin/activate && python -c "import os,json,urllib.request;print(sorted(p.name for p in __import__('pathlib').Path('supabase/migrations').glob('*.sql')))"
```

Then say which one to apply, and a block is issued for exactly that file.

## The Capitol on your phone (Tailscale, launched 2026-09-06)

**The URL — bookmark this one:**

<http://commonwealth-recorder.tail9df440.ts.net/>

Works on any device signed into the `abelmeyer.github` tailnet (Mac, iPhone).
It is **not reachable from the public internet**: the droplet's public IP
answers on neither port 80 nor 8765 (verified at launch). Tailscale membership
IS the login — there is no separate password, and there is nothing to leak.

Use the full name, not the short `commonwealth-recorder` — `tailscale serve`
routes on the Host header, so the bare hostname and the raw `100.67.40.45`
both miss.

### What is running on the droplet

| unit | what it does |
|---|---|
| `commonwealth-capitol.service` | `python3 -m http.server 8765 --bind 127.0.0.1` — loopback only |
| `commonwealth-capitol-export.timer` | re-runs `python -m capitol.export` every 10 minutes |
| `tailscale serve --http=80 8765` | proxies the tailnet name to that loopback port |

All three survive a reboot (two are systemd-enabled; the serve config lives in
tailscaled's own state).

### Reading it as a monitor

The freshness banner is the outage alarm and it watches the watcher: the
exporter refreshes every 10 minutes, so if the exporter, the droplet, or the
network dies, the snapshot age climbs and the banner goes **amber past 24 h,
red past 72 h** on its own. The Health board lists what the snapshots can
*prove* is wrong, each row expanding to its fix.

### If it stops answering

One line, from the home node. Expect `active`, `active`, and a proxy line:

```
ssh -i ~/.ssh/commonwealth root@droplet 'systemctl is-active commonwealth-capitol commonwealth-capitol-export.timer; tailscale serve status'
```

To turn the proxy off entirely:

```
ssh -i ~/.ssh/commonwealth root@droplet 'tailscale serve --http=80 off'
```

## WRDS / CRSP research access (D-142)

The two setup blocks, the licence rules and the per-dataset two-timestamp mapping live in
`docs/wrds.md`. Preflight: `python tools/check_wrds_access.py` on the home node.

## Pull District 2's real universe from CRSP (D-152)

Until this runs, District 2's universe is the five-name illustrative fixture in
`config/d2_universe.yaml` — two survivors and three famous failures, there to
prove the survivorship machinery works, not to be traded on. This block
replaces it with the real thing: every common-share listing interval CRSP
knows about on NYSE, AMEX and Nasdaq, **delisted names included**, which is
the whole point — a universe built from today's survivors would make every
backtest look better than the world was.

It runs on the **home node**, because that is where the WRDS credentials live
(`WRDS_USERNAME` in `.env`, the password only in `~/.pgpass`). The table it
writes is licensed academic data: it goes to `data/d2/universe.csv.gz`, which
is gitignored, and the writer refuses outright to write anywhere inside the
repository that is not `data/`. It is this machine's copy, never committed and
never shared — a second machine re-runs this block. The query takes a few
minutes; nothing it prints is a data row, only counts and date spans.

```
cd ~/Commonwealth && git pull --ff-only && source .venv/bin/activate && python -m districts.d2.universe_loader
```

Expected: one `wrote data/d2/universe.csv.gz` line, then a summary reading
roughly `N listing intervals · N distinct tickers · N with a delisting date ·
first listed 1925-12-31 · last listed <recent>`. A count in the tens of
thousands with a large delisted share is right; a few hundred means the query
came back thin and is worth reporting back. If it fails with `the wrds package
is not installed`, run `pip install -r requirements-wrds.txt` first; if it
fails on credentials, `python tools/check_wrds_access.py` is the preflight that
says which half is missing. Add `--dry-run` to count without writing.

## Pull District 2's price panel from CRSP (D-161)

The universe block above says which names existed on a date. This one says
what they traded at — the daily OHLCV panel every District 2 backtest reads.
Same machine (**home node**, where the WRDS credentials are), same licence
rule: it writes `data/d2/bars.csv.gz`, which is gitignored, and the writer
refuses any target inside the repository that is not `data/`.

Two things about it are deliberate and worth knowing before you read the
output. **The end date stops at 2024-06-30** — the day before District 2's
locked holdout opens (RULES §1, 2024-07-01 → 2026-06-30). The WRDS source
refuses a window that reaches into the holdout before any SQL leaves the
machine, so the default simply never has to be refused. **The `--max-symbols`
cap is alphabetical, not a liquidity screen.** "The 500 most liquid names"
would mean reading prices to decide what to study, which is a selection no
manifest declared; the liquidity condition belongs inside a registered
strategy. If you want more names, raise the cap; the ordering stays arbitrary
on purpose.

Start with the dry run, which opens no connection and writes nothing:

```
cd ~/Commonwealth && git pull --ff-only && source .venv/bin/activate && python -m districts.d2.bars_loader --dry-run
```

Expected: one `D2 bar pull: N symbols · 2004-01-01 → 2024-06-30` line and a
chunk count. If it says no universe table, run the universe block above first.
Then the real pull — it takes a while (one round trip per hundred names) and
prints a progress line per chunk:

```
cd ~/Commonwealth && source .venv/bin/activate && python -m districts.d2.bars_loader
```

Expected: chunk lines, then `wrote data/d2/bars.csv.gz` and a summary reading
roughly `N bars · 500 symbols · 2004-01-02 → 2024-06-28 · N sessions`. Around
two and a half million bars for 500 names over twenty years is right. Nothing
it prints is a price — the summary is counts and date spans only, by design.

## Rehearse T-0007, then register and run it (D-184)

T-0007 (H7 short-term reversal, District 2) reads the two CRSP tables on the
home node and nothing else — no recorder, no droplet, no tape (D-160). Its
rehearsal is D-156's twin: nothing below registers, spends or writes. Run it on
the **home node**. Action half `&&`-joined, verification half `;`-joined
(D-150): each of the three verification lines is expected to exit non-zero
until the machine is ready, and their answers are the point.

```
cd ~/Commonwealth && git checkout main && git pull --ff-only && source .venv/bin/activate; python tools/preflight_first_trial.py --tribute T-0007 --data-end 2024-06-28 --skip-tests; python -m intake.register tributes/reversal/T-0007-short-term-reversal.md --dry-run; python -m funnel.run T-0007 --dry-run --data-end 2024-06-28
```

**What each line should say.** The **preflight** swaps the five recorder-clock
checks and the D1 cost-model check for three District 2 checks: `D2 universe
table` and `D2 bars panel` read counts only (never a row, D-142) and say `OK`
with a summary line when `data/d2/universe.csv.gz` and `data/d2/bars.csv.gz`
exist, `STOP` naming the loader block when they do not; `--data-end for the
real run` says `OK` for `2024-06-28` (the last session before the locked
holdout opens on 2024-07-01) and `STOP` for any value inside or past it.
`step-1 audit credentials` must read `2 of 2 present`. Expect `READY` or
`READY WITH CAVEATS`; a `NOT READY` names the line to fix.

The **intake dry run** prints `district : D2`, then `DRY RUN — nothing written.
Registration would:` and the three acts it would take. It must NOT print the `already carries a crystallized holdout
snapshot` block — if it does, stop and report it.

The **gauntlet dry run** stops at `REFUSED AT THE HOLDOUT BOUNDARY`, exit 4,
because T-0007 is not registered: the proof the boundary is enforced at the
read. After registration the same line walks on — resolves the universe at the
run's data end, prints the 27-cell grid (D-160, #154) and the D2 cost basis
(D-173) — and stops at the next honest refusal (exit 5 MLflow down, exit 3 the
audit settings absent). No exit code from a `--dry-run` spends a trial.

Paste the preflight verdict block and the last line of each dry run.

**The real run** — only after the integrator has read the rehearsal paste and
you have said go. Registration crystallizes the holdout and cannot be undone
(RULES §1, D-120); the run spends the first trial in the reversal×D2 scope.
**Run once, never twice.** `--data-end 2024-06-28` is the rehearsed value; the
gauntlet refuses any value that reaches the holdout.

```
cd ~/Commonwealth && source .venv/bin/activate && python -m intake.register tributes/reversal/T-0007-short-term-reversal.md && git add tributes/reversal/T-0007-short-term-reversal.md && git commit -m "T-0007 registered: holdout crystallized" && git push origin HEAD:refs/heads/t-0007-registered && nohup python -m funnel.run T-0007 --yes --data-end 2024-06-28 > data/funnel-T-0007.log 2>&1 & sleep 30; tail -8 ~/Commonwealth/data/funnel-T-0007.log
```

Expected: the registration lines (a `holdout_snapshot` written into the
manifest), one commit pushed to `t-0007-registered` (the integrator merges it —
the registered manifest must reach `main` before any other machine reads it),
then the funnel's first log lines. Paste the tail; later, `tail -20
~/Commonwealth/data/funnel-T-0007.log` until it ends in a verdict line.

### Where District 2's day-by-day returns live (D-207)

A District 2 tribute's day-by-day returns (the series its luck-adjusted score, DSR, is computed from) are kept only on the **home node**, in `data/dsr-returns/<tribute>/<sha256>.json`, and never go to Supabase, the droplet or GitHub; Supabase gets the summary numbers (Sharpe, DSR, PBO, the verdict) and a stub with a fingerprint (sha256) of the series. The reason is the WRDS academic licence: CRSP data, and what is computed from it, stays on the account holder's machine (D-142) — so the nightly re-check of a District 2 tribute can only run on the home node, and the droplet's re-check reports it as "returns held on the home node — re-check runs there" instead of failing.

## Send a block's output to the integrator (D-189) — no screenshots

Every operator block can end in `2>&1 | tools/report.sh <name>`. The output still prints on your
terminal, and a copy lands in `ops/reports/<UTC>-<name>.txt` on branch `home-node-reports`, pushed
from a separate worktree at `~/Commonwealth-reports` (created on first use; your main checkout is
never touched). The integrator reads the branch. Nothing that prints a secret goes through it. One-off
check that it works (home node, expect `REPORTED …`):

```
cd ~/Commonwealth && git pull --ff-only && echo hello | tools/report.sh smoke
```

## Update the home node to a branch (D-145) — `checkout` is not `pull`

`git checkout <branch>` on a branch that **already exists locally** leaves it at
whatever commit it had; it does not fetch and it does not fast-forward. On
2026-09-10 that made a file added on the branch look missing (`Could not open
requirements file`) and served a three-commit-old Capitol, in the same session.
Git said so — `Your branch is behind 'origin/<branch>' by 3 commits, and can be
fast-forwarded` — but the `&&` chain had already moved on.

Every "get the latest code" block therefore ends with `git pull --ff-only`.
Run on the **home node**:

```
cd ~/Commonwealth && git fetch origin && git checkout main && git pull --ff-only && git log --oneline -1
```

For a feature branch, substitute its name for `main`. `--ff-only` is deliberate:
it refuses rather than creating a merge commit on a checkout that has drifted,
and the refusal is the signal to look.

## Look at the Capitol on the home node

Serves the snapshots on <http://localhost:8765/> and keeps re-exporting them
while it runs, so the page you leave open stays current. The first line frees
the port if an earlier session left a server on it — without it the new server
dies with `Address already in use` and **the browser keeps showing the older
page**, which is what happened on 2026-09-10. The exporter writes straight into
`capitol/site/data/`, the directory the pages fetch from; that directory's own
`.gitignore` keeps every snapshot out of git. The earlier `ln -sfn` route is
gone: `capitol/site/data/` is a real tracked directory, so the link landed
*inside* it and every page fetched a 404 and showed "could not read" everywhere
(2026-09-12). The server is `tools/serve_capitol.py`, not `python3 -m
http.server`: it answers every request with `Cache-Control: no-store`, because
Safari kept running a cached `boot.js` across reloads and showed the old
scaled-frame Atlas an hour after the fluid one had been pulled (2026-09-12,
D-147). Ctrl-C stops it.

`--every 600` (D-153) re-runs the exporter once at startup and then every ten
minutes, into the directory being served — so there is no separate export step
any more. **Three clocks are involved and they are independent.** The recorder
on the droplet writes the tape continuously. The *export* turns that tape into
the JSON files: every 10 minutes on the droplet (`commonwealth-capitol-export.timer`,
untouched by this flag) and, with `--every 600`, every 10 minutes here as well.
The *page* re-reads whichever files are on its own server every 30 seconds and
re-renders, which is what makes the "snapshot N minutes ago" line count up by
itself instead of freezing at whatever it said when you opened the tab. A page
can never be fresher than the last export, so matching the two cadences is the
point; a smaller `--every` only costs exporter runs, it does not make the tape
newer. Each export prints one line saying what it wrote, or why it failed —
and a failed export keeps the last good snapshot and keeps serving it.

`--recorder-url` is what makes the Data page truthful on this machine
(D-149). The recorder's tape and the nightly reports live on the droplet;
without the flag your laptop can only report its own empty store and its own
August reports. With it, the droplet's `recorder.json` and `cornucopia.json`
are fetched over the tailnet and shown as they are there — and if the droplet
cannot be reached, the local files stand and say so in words. Drop the flag
if you are off the tailnet. On the **home node**:

```
cd ~/Commonwealth && (lsof -ti tcp:8765 | xargs kill 2>/dev/null; true) && git pull --ff-only && source .venv/bin/activate && python tools/serve_capitol.py 8765 --every 600 --recorder-url http://commonwealth-recorder.tail9df440.ts.net/data
```

## Run the Capitol's layout screen (D-147)

Loads every page in a headless Chromium at thirteen screen sizes in all three
data worlds and fails on mis-spacing a screenshot review catches by eye:
chrome off its edge anchor, overlapping labels, sideways scroll, overflowing
cells, text under 11px, duplicate ids, console errors. CI runs it as
`capitol-layout` whenever `capitol/site/` changes; run it yourself before
committing a Capitol change. One-time setup on the **home node** (≈ 1 min,
downloads a Chromium into Playwright's own cache):

```
cd ~/Commonwealth && source .venv/bin/activate && pip install playwright && python -m playwright install chromium
```

Then, every time (≈ 2½ min). Expected last line: `capitol layout audit: 174
page loads across 3 worlds, 0 finding(s)`; any `FAIL` line names the world,
the screen, the page and the fault.

```
cd ~/Commonwealth && source .venv/bin/activate && python tools/capitol_layout_audit.py
```

Add `--shots data/layout-shots` to save a screenshot of every load.

## Crypto on the VPS — what it records now, and what a bigger box would buy (D-144)

**What is on the droplet** ($6/mo, 1 vCPU / 1 GB RAM / 25 GB disk, NYC3):

| unit | records | district |
|---|---|---|
| `commonwealth-recorder` | Kraken spot **trades** (BTC/ETH/SOL-USD) | D1 crypto |
| `commonwealth-kalshi` | Kalshi books + trades, every 2 min | D3 — the live district |
| `commonwealth-capitol` + `-export.timer` | serves the Capitol, re-exports every 10 min | — |
| `tailscale serve` | the phone URL | — |

**The book channel is off, and that is not a downgrade.** The recorded
`l2_book` was capped at depth 3 with no removals, so `costs.book.book_state`
reconstructs a *crossed* book (best bid above best ask) in 120 of 120 sampled
states on BTC and ETH — D-114/D-128, and the same defect the exporter prints as
`spread calibration kept only 9 of 200 sampled book states`. It is also what
filled the disk twice. `trades` is the half that passed: 198,832 trades,
$287.2M notional, zero gaps over the accepted 72h window, **4.9 MB**. So D1
keeps recording the data its pre-registered tribute actually uses (T-0002's OFI
reads trade events only) at a data rate the box cannot notice.

**What a $12 droplet (2 GB / 50 GB) would buy:** trustworthy book depth, which
is needed for the fill-simulator validation, the spread calibration RULES
Amendment 5 contested, and H11 market-making. It costs the resize *plus* the
D-114 redeploy (unset `RECORDER_BOOK_MAX_DEPTH`, set
`RECORDER_BOOK_RECORD_DEPTH=10`) *plus* ~2 weeks of fresh recording before any
of it is usable — and none of that is on the D3-live / D2-research path
(D-143). Buy it when a book-dependent tribute is scheduled, not before.

**Apply the trades-only recorder.** Run on the **home node**, **after this
branch has merged to `main`** — the droplet tracks `main`, and `channels:
[trades]` lives on the branch until then (run early, the echoed line reads
`[l2_book, trades]`, which is the tell). Expected: `active`, then `[trades]`
echoed from the deployed config, then a `Mem:` line.
The block first moves two files aside: `tools/stream_window.py` and
`tools/qc_clock_audit.py` were copied onto the droplet by hand on 2026-09-06
(operator-log) and are now tracked on the branch, so `git pull` refuses to
overwrite them (that refusal is what the 2026-09-12 run hit). They go to
`/root/untracked/`, nothing is deleted, and the pulled copies are the same
files.

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && mkdir -p /root/untracked && for f in tools/stream_window.py tools/qc_clock_audit.py; do if [ -f "$f" ] && ! git ls-files --error-unmatch "$f" >/dev/null 2>&1; then mv "$f" /root/untracked/; fi; done; git pull --ff-only --quiet && systemctl enable --now commonwealth-recorder && systemctl restart commonwealth-recorder && sleep 15; systemctl is-active commonwealth-recorder; grep -A2 "^  kraken:" config/d1_universe.yaml | grep channels; tail -6 data/recorder.log; free -m | head -2; df -h / | tail -1'
```

Note the shape (D-150): the **action** half is `&&`-joined so a failed step
stops the change, and the **verification** half is `;`-joined so every fact
prints even when one of them is bad news. `sleep 15` clears the unit's
10-second restart hold-off, so `activating` in the output means a crash loop
rather than an ambiguous "maybe still starting" — read it with the
`activating` section above.

If it prints `error: Your local changes to the following files would be
overwritten` instead, a tracked file was edited by hand on the droplet; paste
the file names and a `git stash` block will be issued for exactly those.

## Backfill Kalshi's history for the 15-minute series (D-174)

The venue serves its own past — every settled market, every trade, and 1-minute
candles with the best bid and ask — and this pulls it into a store of its own,
`data/arctic-backfill/` (never the recorder's `data/arctic`). Run it on the
**home node**: it needs the network and nothing else, takes a while (about two
requests per market at the poller's pacing, ~8,600 markets per series-month), and
records every window it fetched in `data/arctic-backfill/backfill-ledger.jsonl` so
the same window is never fetched twice.

```
cd ~/Commonwealth && git checkout main && git pull --ff-only && source .venv/bin/activate && nohup python -m cornucopia.kalshi.backfill --days 30 > data/kalshi-backfill.log 2>&1 &
```

Then, any time later:

```
tail -5 ~/Commonwealth/data/kalshi-backfill.log
```

Expect `backfill window … (30 days) period=1m`, then one line per series —
`backfill KXBTC15M: markets=N resolutions=N trades=N candles=N FAILED_markets=0` —
and `backfill done: series=3 FAILED_markets=0`. A `FAILED_markets` above zero lists
the tickers on `failed:` lines; paste them. `REFUSED … overlaps a fetched window`
means it already ran for that window — nothing to do.

## The droplet runner — let the integrator run droplet blocks (D-180)

One-time setup, on the **home node**. This generates a NEW key (never your own
`~/.ssh/commonwealth`), installs its public half on the droplet as a forced command that can
only run `ops/actions-gate.sh`, prints the droplet's host key, and copies the private key to
your clipboard. Nothing secret is printed.

```
ssh-keygen -q -t ed25519 -N "" -C commonwealth-actions -f ~/.ssh/commonwealth-actions && ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --ff-only --quiet && chmod +x ops/actions-gate.sh && printf "command=\"/opt/commonwealth/ops/actions-gate.sh\",restrict %s\n" "'"$(cat ~/.ssh/commonwealth-actions.pub)"'" >> /root/.ssh/authorized_keys && tail -1 /root/.ssh/authorized_keys | cut -c1-70' && ssh-keyscan -t ed25519 droplet 2>/dev/null && pbcopy < ~/.ssh/commonwealth-actions && echo "PRIVATE KEY IS ON YOUR CLIPBOARD"
```

Expected: one `command="/opt/commonwealth/ops/actions-gate.sh",restrict ssh-ed25519 …` line
(the installed entry, truncated), one `droplet ssh-ed25519 AAAA…` line (the host key —
paste it back to the integrator, who commits it as `ops/droplet.known_hosts`), then the
clipboard line. If `ssh-keygen` says the file exists, the key was already made: skip to the
click-path.

Click-path, once: GitHub → the repository → **Settings** → **Secrets and variables** →
**Actions** → **New repository secret** → Name `DROPLET_SSH_KEY` → paste → **Add secret**.

From then on the integrator dispatches `.github/workflows/droplet.yml` and reads the job log.
Allowed actions: `status`, `pull`, `restart-kalshi`, `deploy-kalshi`, `kalshi-log [N]`,
`recorder-log [N]`, `snapshot-log [N]`, `qc-latest`, `timers`, `disk`, `preflight`,
`count-probe`, `snapshot`. Nothing on that list restarts the recorder or touches `.env`; the
list changes only through a reviewed PR to `ops/actions-gate.sh`.

## Bring the tape home for a funnel run (D-172)

The recorded tape lives on the droplet; the funnel, MLflow and your `.env` live
on the home node. This copies the tape across as a *consistent* snapshot —
`tools/snapshot_store.py` reads the live store through ArcticDB and writes each
feed once into a fresh store, so the copy cannot be torn by the recorder
writing underneath it (an `rsync` of the live directory could be). Run it from
the **home node**; the first half runs on the droplet over one `ssh` line, the
second pulls the result down into `data/arctic-droplet/` — never over the home
node's own `data/arctic`.

`--channels trades` is what T-0002 reads and takes a minute; drop the flag to
copy every recorded channel (Kalshi books and trades included) for a D3 study.

```
ssh -i ~/.ssh/commonwealth root@droplet 'cd /opt/commonwealth && git pull --ff-only --quiet && .venv/bin/python tools/snapshot_store.py --channels trades > data/snapshot.log 2>&1; grep -E "^(trades|kalshi_|snapshot done)" data/snapshot.log' && rsync -az --delete -e "ssh -i ~/.ssh/commonwealth" root@droplet:/opt/commonwealth/data/arctic-snapshot/ ~/Commonwealth/data/arctic-droplet/ && du -sh ~/Commonwealth/data/arctic-droplet
```

Expect one line per feed — `trades kraken.BTC-USD: copied rows=… chunks=… <first> .. <last>` —
then `snapshot done: feeds=3 copied=3 empty=0 FAILED=0 rows=…`, then the size.
`FAILED=1` or more means a feed could not be read; paste the line, do not proceed
to a run on a partial tape. `NO STORE at …` means the droplet checkout is behind
or the store path moved; paste it.

The funnel then reads the copy with `--arctic-uri lmdb://$HOME/Commonwealth/data/arctic-droplet`
(the trial #1 blocks below pass it).

## Rehearse trial #1 before you spend it (D-156)

Registering T-0002 crystallizes its holdout dates at that instant and cannot be
undone (RULES §1, D-120); the gauntlet then spends trial number 1 of a counter
that only ever goes up. Everything below is the rehearsal for those two acts,
and none of it registers anything, spends anything, or writes anything. Run it
on the **home node**, from the checkout that will do the real run.

Note the shape (D-150): the **action** half — get the latest code, enter the
virtualenv — is `&&`-joined so a failed step stops there, and the three
**verification** commands after it are `;`-joined. That is deliberate: **each of
the three is expected to exit non-zero on a machine that is not yet ready**, and
a chain that stopped at the first would hide the other two answers, which are
the point of running it.

```
cd ~/Commonwealth && git pull --ff-only && source .venv/bin/activate; python tools/preflight_first_trial.py --skip-tests; python -m intake.register tributes/microstructure/T-0002-order-flow-imbalance.md --dry-run; python -m funnel.run T-0002 --dry-run
```

**What each line should say.**

The **preflight** prints fourteen check lines and one verdict. Expect `NOT
READY` today, and read *which* lines are red rather than the verdict alone —
every line names the machine that can answer it. `recorder feeds` and `T-0002's
trades tape` say `the droplet (the recorder node — D-053)`: they read
`data/capitol/recorder.json`, which only exists where the store is, so on the
home node they read `could not check`. That is the correct answer here, not a
fault. `step-1 audit credentials` will read `2 of 2 absent: ANTHROPIC_API_KEY,
LLMCLIENTS_LIVE_ENABLED` — that is the one blocking line only you can clear, and
it is checked by presence, never by value. To see the tape's real state, first
run `python -m capitol.export --recorder-url <droplet>` so this machine holds
the droplet's snapshot instead of its own blind view (D-149).

The **intake dry run** prints `tribute : T-0002`, `district : D1`, `status :
draft`, then three `DRY RUN — nothing written` lines naming what registration
would do. It must NOT print a `⚠️ this manifest already carries a crystallized
holdout snapshot` block: that would mean T-0002 has already been registered and
the real run would MOVE its boundary, which is a methodological event, not a
re-run. If you see it, stop and report it.

The **gauntlet dry run** is expected to stop at `REFUSED AT THE HOLDOUT
BOUNDARY` with exit code 4, saying the manifest carries no `holdout_snapshot`.
That is the correct answer until registration happens, and it is the proof the
boundary is enforced at the read rather than assumed. After you register, this
line walks further and stops at the next honest refusal — exit 5 `MLFLOW
UNREACHABLE` if the counter is not up, exit 7 `NO DATA` if this machine has no
recorded tape, exit 3 if the two audit settings are still absent. No exit code
from this line spends a trial; only a run without `--dry-run` does.

If the first line fails with `Could not open requirements file` or an import
error, the checkout is behind — `git pull --ff-only` on its own, then re-run. If
`source .venv/bin/activate` fails, the virtualenv is elsewhere; run the three
python lines with the interpreter you normally use.

## Cloudflare R2 stays free (D-194)

**What this is, in plain words.** R2 is Cloudflare's file storage; our recorded market data
(the "tape") is archived there. Cloudflare gives every account a free allowance each month, and
charges beyond it — but it has **no switch that stops spending at zero**; its budget alerts only
send an email. So the stop is built into our code: one small program, `tools/r2_budget.py`, is
the only thing in the repository allowed to talk to the bucket, and it refuses any action that
would go past the limits below. A test in CI (`tests/tools/test_r2_single_door.py`) fails any
change that tries to reach R2 some other way, so the limits cannot be bypassed by accident.

**The limits, and how they compare to what is free.**

| What Cloudflare counts | Free each month | Our hard stop | What happens at the stop |
|---|---|---|---|
| Storage (whole bucket) | 10 GB | **8.0 GB** (warning at 6.0 GB) | the upload is refused and that run fails |
| "Class A" operations — writes and listings | 1,000,000 | **500,000** per month, 25,000 per run | the operation is refused and the run fails |
| "Class B" operations — reads | 10,000,000 | **5,000,000** per month, 250,000 per run | the operation is refused and the run fails |
| Deletes | free | not limited | — |

Also fixed in code: every upload is a single file of at most 100 MB stored in the **Standard**
class (the cheaper-looking "Infrequent Access" class has no free allowance at all), and the
multi-part upload method is never used (half-finished multi-part uploads quietly hold storage for
a week). The monthly operation counts are kept in the bucket itself, in `_budget/<YYYY-MM>.json`,
and are written every 2,000 operations *with 2,000 extra reserved ahead*, so a run that crashes
can only make the count look higher than it really was, never lower. Every workflow that holds
the R2 secrets shares one queue (`concurrency: group: r2`), so two runs never check the limit at
the same moment. For scale: overshooting the free storage by a full 10 GB for a month would cost
$0.15.

**Reading the report.** The workflow **R2 usage** (`.github/workflows/r2-usage.yml`) runs every
Monday and whenever the integrator dispatches it. Its log ends in one line:

* `R2 OK — 1.23 of 8.00 GB, A 1,234/500,000, B 5,678/5,000,000` — bucket size against the 8 GB
  stop, then this month's writes (A) and reads (B) against their stops. Nothing to do.
* `R2 WARN — 6.10 of 8.00 GB, …` — the bucket has passed 6 GB. Nothing is broken yet; the
  integrator decides what to prune or whether the cap should be revisited (a decision entry).
* `R2 STOP — …` — this month has hit an operation stop; the run is red on purpose. Nothing more
  can be written until the 1st of next month (UTC). Tell the integrator.
* `R2 not configured yet — …` — the four `R2_*` secrets are not in GitHub yet. Expected until you
  add them; the run stays green.

**Your optional second line (informational only).** In the Cloudflare dashboard: **Manage
Account → Billing → Budget alerts → Create**, amount **$1**, your email. It cannot stop anything —
it only emails you — but if it ever fires, something outside our code (another product on the
same Cloudflare account, or a leaked key) is spending, and you want to know.

**Keep the bucket private.** In the dashboard: **R2 → the bucket → Settings → Public access**:
the `r2.dev` subdomain stays **Disabled** and no custom domain is connected. A public bucket would
let strangers' downloads count against your read allowance. When you create the API token for
the secrets, give it **Object Read & Write** on **this one bucket only** — then even a leaked key
cannot touch anything else on the account.

## Export the tape to R2 (D-192)

**What this is, in plain terms.** The droplet's disk kept filling up because
the way it recorded data (a tiny write every 5 seconds, forever) wasted far
more space on write history than the data itself ever needed (D-094, D-191):
24 GB on disk for roughly 0.1 GB of real trade data is the shape of the
problem, not an unlucky one-off. Copying the store to a bigger disk, or to the
operator's own laptop for a rebuild (D-188), only postpones the same failure.
The fix the operator chose instead (2026-09-27): pull the actual DATA — not
the write history around it — off the droplet into small, compressed files in
the operator's Cloudflare **R2** bucket (see the glossary above), check every
single one is byte-for-byte correct, and only then delete the droplet's old
store. One feed, `book_l2`, is thrown away unread rather than exported: our
own quality checks have said since D-114/D-128 that it reconstructs an
impossible ("crossed") order book, and the operator said directly to delete
it (2026-09-27, DECISIONS.md D-191).

This is not an operator `ssh` block — the copying itself runs as a GitHub
Actions workflow, `.github/workflows/tape-export.yml`, dispatched the same
way `.github/workflows/droplet.yml` already is. It reaches the droplet over
the same D-180 forced-command channel (`ops/actions-gate.sh`) that
`status`/`pull`/etc. use, so the droplet never holds an R2 credential — only
the hosted runner does, and only for the length of one dispatch.

**One-time setup, alongside the existing `DROPLET_SSH_KEY`.** Four more
repository secrets, from the operator's Cloudflare dashboard (R2 → Manage API
Tokens → Create API Token, permission "Object Read & Write", scoped to the
one bucket): `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`,
`R2_BUCKET`. Click-path: GitHub → the repository → **Settings** → **Secrets
and variables** → **Actions** → **New repository secret**, once per name.
None of the four is ever printed by the workflow; a dispatch with any of them
missing refuses immediately and names which ones.

**Dispatching.** Actions tab → **Tape export to R2** → **Run workflow**, or
the integrator's `actions_run_trigger`. Two inputs:

* `channel` — one of `trades`, `funding`, `open_interest`, `kalshi_book`,
  `kalshi_trades`, `kalshi_resolutions`, or `all`. (`book_l2` is not offered —
  see above.)
* `mode` — `export` ships feed-days to R2; `verify` checks what is already
  there against a fresh read of the droplet's store.

**What `export` does and why re-running it is always safe.** For every
symbol in the chosen channel(s), for every UTC calendar day it spans, the
workflow first asks "is this feed-day already verified in R2?" (a cheap
existence check — no data moves) and skips it if so. Otherwise it streams
that one day off the droplet (`tape-stream`, read-only, the droplet's disk is
never touched) straight into a Parquet file, uploads it, **downloads it back
down and checks the hash and row count match**, and only then writes the
small JSON receipt (the manifest) that marks the day done. Because "done" is
never recorded until after that round-trip check passes, a run that gets cut
off by GitHub's 6-hour job limit — expected for `kalshi_book`, which is
300+ symbols — can simply be dispatched again: every day already verified is
skipped, so it picks up exactly where it stopped rather than starting over.
One matrix job runs per channel, so `all` dispatches several channels'
exports in parallel.

**What `verify` does — the one line the delete decision is issued against.**
It re-reads the droplet's store fresh (`tape-list`) and, separately, sums up
every manifest already sitting in R2 for each feed, then prints one line per
feed — `OK <channel> <symbol> rows=<n>` or `MISMATCH <channel> <symbol>
tape-list=<x> r2=<y>` — and a final line: either

```
VERIFIED ALL <n> feeds <rows> rows
```

or the count of mismatches. **Only that exact final line, from a `verify`
dispatch run AFTER every `export` dispatch has finished, is what the
droplet's old store gets deleted against** — never an `export` run's own
tally, and never a partial run that timed out. `docs/decisions-inbox/w12.md`
(folded into DECISIONS.md as D-192) carries the operator delete-block
template; the integrator fills in the real numbers from that `VERIFIED ALL`
line before issuing it.

**Reading a stuck or failed dispatch.** The job log names the failing
`channel`/`symbol`/`date` directly (`FAILED: <channel> <symbol> <date>`) —
re-dispatching the same channel resumes past everything already verified, so
there is no need to figure out exactly where it stopped. A `qc-log` action
was added to the same droplet gate (`.github/workflows/droplet.yml`,
`ops/actions-gate.sh`) to read `journalctl -u commonwealth-qc` — useful here
too, since the QC job reads the same store and would be the first thing to
notice a layout it can no longer make sense of.

## How the tape is recorded and shipped (D-193)

**In one paragraph.** The recorder (crypto trades) and the Kalshi poller used to write into an
ArcticDB database on the droplet. That database grew with the *number of writes*, not with the
amount of data — about 0.1 GB of trades took 24 GB — and filled the disk twice (D-094, D-191).
Now both write plain compressed files ("Parquet": a columnar table file, like a very compact CSV)
that are written once and never touched again, so the disk holds exactly the data. Every night a
GitHub job copies finished days to the operator's Cloudflare R2 bucket, checks every copy byte for
byte, and — only for days older than two weeks that R2 verifiably holds — deletes the droplet's
copy.

**Where things live on the droplet** (`/opt/commonwealth/data/tape/`):

| Path | What it is |
|---|---|
| `_spool/<channel>/<YYYYMMDDTHH>-<id>.arrows` | This hour's rows, appended and flushed to disk on every write. A crash loses at most the one batch being written (a few seconds). |
| `tape/v1/<channel>/<venue>.<symbol>/<YYYY-MM-DD>/live-<hour>-<id>.parquet` | One file per feed per hour, made when the hour ends. Never rewritten. |
| `tape/v1/.../<YYYY-MM-DD>/live-c-<hash>.parquet` | After the day is over: that day's hourly files folded into one, checked row for row before the hourly files are removed. |
| `tape/v1/.../<YYYY-MM-DD>/_manifest.json` | The day's list of files with row counts, time range and a sha256 fingerprint of each. Readers only read what a manifest lists. |

"Day" always means the UTC day of `known_ts` — when we received the row — never the exchange's
own timestamp (the two-timestamp rule, SPEC §5).

**The switch.** `RECORDER_STORE_BACKEND` in the droplet's environment: `tape` (the default — no
setting needed) or `arctic` (the old database, kept for one round as an escape hatch).
`RECORDER_TAPE_ROOT` moves the tape (default `data/tape` under the repo). The recorder, the
Kalshi poller, QC, recorder health, the Capitol and the funnel all read this one switch.

**The nightly ship** (`.github/workflows/tape-ship.yml`, 01:15 UTC, or by hand from the Actions
tab with `mode = dry-run` to see what it would do). The droplet has no R2 password; the job does.
It calls four fixed droplet actions through the same locked-down key as the Droplet workflow:

| Gate action | What it does |
|---|---|
| `tape-compact` | Folds each finished day's hourly files into one verified file. The only rewrite, and only of a finished day. |
| `tape-days` | Lists finished days as JSON, with every file's sha256 recomputed from the disk. |
| `tape-pull <channel> <feed> <date> <file>` | Sends one finished file's bytes. |
| `tape-prune <channel> <feed> <date> <sha256>` | Deletes one local day — only if it is more than 14 days old and the fingerprint (computed by the job from R2's copy) matches the droplet's files exactly. Otherwise it refuses and deletes nothing. |

A green run's last line reads `== tape-ship: days=… verified=… uploaded=… pruned=… errors=0`.
`errors=0` is the only acceptable ending; any `ERROR` line names the day and why it was not
shipped, and that day stays on the droplet untouched.

**Needed once, before the first run:** the four repository secrets `R2_ACCOUNT_ID`,
`R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` (Settings → Secrets and variables →
Actions). The job checks they are present and never prints them.

**What it does not do.** It never restarts the recorder or the poller, never deletes a day R2
does not verifiably hold, and never touches the old ArcticDB store (`data/arctic/`) — deleting
that is the operator's act, after the historical export (D-192) is verified.

## London Strategic Edge's 1-second crypto candles (D-134, D-191, D-209)

**In plain English.** You asked for second-by-second crypto price data. The
London Strategic Edge (LSE) key you already have serves exactly that — a
price every second, for BTC, ETH and SOL, back to 2017 — but with one
catch that decides everything about how it can be used: LSE's own crypto
listing does not say *which exchange* those prices came from (D-134 found
this back in September). So until we check, a price from LSE is "a crypto
price from somewhere", not "Kraken's price" — and Kraken is the one exchange
we actually trade and have our own recorded prices for. Two new pieces
land with this entry:

* `districts/d1/lse_source.py` — pulls LSE's 1-second candles (and,
  optionally, its raw tick-by-tick tape) into a local cache, one day at a
  time, same as the existing Kraken puller. It refuses to fetch anything
  from the future, and it never writes a row that claims the price came
  from Kraken — every row it writes says `venue=lse`, honestly unattributed,
  until the next tool below says otherwise.
* `tools/lse_venue_check.py` — the check itself (this project calls it
  "C23"). It lines up LSE's prices against our own recorded Kraken trades
  for the same stretch of time and reports one of three verdicts: **MATCH**
  (LSE's tape tracks Kraken closely enough to treat as a stand-in — median
  price difference under half a basis point in a test run), **NO_MATCH**
  (it doesn't track closely enough — don't use it as Kraken's history), or
  **INCONCLUSIVE** (not enough overlapping data to say either way — this is
  never silently treated as a pass).

**The one thing this cannot tell you yet: whether the real LSE API answers
the way this code assumes it does.** The vendor's website is blocked from
every sandboxed session that has touched this, so the exact call shape
(`client.candles(symbol, "1s", start=..., end=...)`) and the exact symbol
spelling (`BTC/USD`) are both best guesses read off the site map, not
something anyone has actually run. The smoke test below is the first real
answer.

**Size — read this before pulling more than a day or two.** A day of
1-second candles for one symbol, written the same way this cache writes
everything (zstd-compressed Parquet), measured at **~58 bytes/row ≈ 5 MB/day
≈ 1.7 GB/symbol-year**. The cache's cap for this source is a hard 5 GB
(`districts/d1/cache.py`, shared by BTC, ETH and SOL together, refused
rather than silently trimmed). That means **one full year of all three
symbols already uses essentially the whole cap** — the full 2017→2026
history for all three would need roughly **9x the cap** (~46 GB) and simply
does not fit. Pull a bounded window (a year, a quarter, or one symbol at a
time) rather than "all of it" until you decide to raise the cap on purpose.
The raw tick tape is not sized here — it is at least as dense as the trade
tape and likely denser; treat it as short-window-only (the days C23 needs to
compare, not a history to keep).

**Smoke test — one real call, before trusting any of this.** This is a
*proposed* action, not yet wired into `ops/home-gate.sh` (out of scope for
this branch on purpose — the gate is reviewed separately). Run on the
**home node**, where `LSE_API_KEY` is already in `.env`:

```
cd ~/Commonwealth && git pull --ff-only && source .venv/bin/activate && python3 -m pip install -q lse-data && LSE_API_KEY=$(grep '^LSE_API_KEY=' .env | cut -d= -f2-) python3 -m districts.d1.loader --channel d1_lse_bars_1s --symbols BTC-USD --start "$(date -u -d '2 days ago' +%Y-%m-%d)" --end "$(date -u -d '1 day ago' +%Y-%m-%d)"
```

Expected: `done: N row(s) written` with `N` somewhere near 86,400 (one row
per second in the day pulled). If it instead errors on `candles()` with a
`TypeError` about `start`/`end`, that is exactly the "unverified call shape"
above — paste the error back and the fix is a one-function change in
`districts/d1/lse_source.py`. Never paste back the key itself or the raw
`.env` line.

**Then run the venue check** (needs a day of our own recorded Kraken trades
as a local Parquet file for the same day — see `tools/lse_venue_check.py`'s
own docstring for where that comes from):

```
cd ~/Commonwealth && source .venv/bin/activate && python3 -m tools.lse_venue_check --symbol BTC-USD --date 2026-09-27 --kraken-parquet data/tape/trades/kraken.BTC-USD/2026-09-27/*.parquet
```

Expected: one of `MATCH`, `NO_MATCH` or `INCONCLUSIVE`, with the median/max
price deviation (in basis points) and the best-fit timestamp offset it
found. **Nothing downstream should treat LSE crypto data as Kraken's until
this line says `MATCH`** — that is the whole point of building the check
before building on top of the data.
