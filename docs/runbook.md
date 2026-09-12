---
title: Home-node runbook
date: 2026-08-04
status: living
related: [D-047, D-049, D-043, D-039, D-042]
---

# Home-node runbook

Every command block here is **commands only** (macOS zsh parses `#` as
arguments, not comments — CLAUDE.md operator rule). Long-running processes go
to log files under `data/` so terminals stay clean.

## Glossary — what the words mean

| Term | What it actually is |
|---|---|
| **home node** | The operator's MacBook Air. Not a terminal, not a window — the physical machine. Any terminal on it is "on the home node". |
| **VPS node** | A rented always-on Linux box (not provisioned yet). The second recorder; never sleeps. |
| **the repo** | `~/Commonwealth` on the home node. |
| **the recorder** | `run_recorder.py` — the cryptofeed → ArcticDB process. Must be running for D1 data to exist. |
| **72h clock** | The Phase 0 acceptance window: 72 hours of continuous recording, zero unexplained gaps. Any recorder death restarts it. |
| **the store** | ArcticDB at `data/arctic` — the irreplaceable tape. |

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

```bash
cat > /etc/systemd/system/commonwealth-recorder.service <<'UNITEOF'
[Unit]
Description=Commonwealth D1 recorder
After=network-online.target

[Service]
WorkingDirectory=/opt/commonwealth
ExecStart=/opt/commonwealth/.venv/bin/python run_recorder.py
Restart=always
RestartSec=10
StandardOutput=append:/opt/commonwealth/data/recorder.log
StandardError=append:/opt/commonwealth/data/recorder.log

[Install]
WantedBy=multi-user.target
UNITEOF
systemctl daemon-reload
systemctl enable --now commonwealth-recorder
sleep 8
systemctl is-active commonwealth-recorder
tail -5 /opt/commonwealth/data/recorder.log
```

Expect `active` and `added kraken: 3 symbols`. **This is the 72h clock's real
start** — systemd restarts the process on crash and on reboot, so the clock
survives everything short of the droplet being destroyed.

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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && bash tools/vps_status.sh'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && .venv/bin/python run_qc.py --once; echo "exit=$?"; cat "data/qc/$(ls -t data/qc | head -1)"'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && { grep -q KALSHI_NODE_ID .env || echo "KALSHI_NODE_ID=vps-nyc3" >> .env; } && .venv/bin/python run_kalshi_poller.py --once'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && systemctl restart commonwealth-kalshi && sleep 150 && systemctl is-active commonwealth-kalshi && grep -E "cycle done|trade-size|unparseable" data/kalshi.log | tail -5'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'grep -q KALSHI_SLACK_WEBHOOK_URL /opt/commonwealth/.env || echo "KALSHI_SLACK_WEBHOOK_URL=PASTE_URL_HERE" >> /opt/commonwealth/.env; systemctl restart commonwealth-kalshi; sleep 5; systemctl is-active commonwealth-kalshi'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'echo "GITHUB_STATUS_TOKEN=PASTE_TOKEN_HERE" >> /opt/commonwealth/.env && cd /opt/commonwealth && set -a && . ./.env && set +a && bash tools/vps_status.sh --publish'
```

Expect `published to ops/vps-status`. Then install the 15-minute timer:

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cat > /etc/systemd/system/commonwealth-status.service <<UNITEOF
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && set -a && . ./.env && set +a && bash tools/vps_status.sh --publish --force'
```

## ⚠️ Did the OOM kill the recorder? (D-071)

Run this FIRST after any OOM event. `ActiveEnterTimestamp` is when the recorder
process last started: if it is later than the 72h clock's start
(2026-08-05 20:15 UTC), systemd restarted it and **the clock reset to that
time**. The `journalctl` line names which process the kernel actually killed.
Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'systemctl show commonwealth-recorder -p ActiveEnterTimestamp -p NRestarts --value; journalctl -k --since "-6h" | grep -i "killed process" | tail -5; free -m'
```

`NRestarts=0` and an `ActiveEnterTimestamp` of 2026-08-05 20:15 UTC means the
recorder never died and the clock is intact.

## Add swap (D-071) — the OOM mitigation that does NOT touch the recorder

The droplet has 1 GB of RAM and no swap, so any memory spike kills the largest
process. Adding swap is safe mid-clock: it starts no service, stops no service,
and the recorder never notices. Do this before re-running the QC audit. Run on
the home node.

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && grep -q "/swapfile" /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab; free -m'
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && QC_WINDOW_HOURS=2 .venv/bin/python run_qc.py --once; echo "exit=$?"; ls -t data/qc | head -1'
```

It now prints progress as it goes (`auditing expected feed …`, `auditing N
observed-only kalshi_book feeds`, then every 50). **Silence means a problem;
output means it is working.** Once a 2h run completes, the full window is:

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && nohup .venv/bin/python run_qc.py --once > data/qc_run.log 2>&1 & sleep 120; tail -5 data/qc_run.log'
```

That one backgrounds the run so a long audit does not hold your terminal; check
back with `tail -20 /opt/commonwealth/data/qc_run.log`.

`exit=0` is a clean audit; any other value means findings, and the report names
them. Then print the report:

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cat "/opt/commonwealth/data/qc/$(ls -t /opt/commonwealth/data/qc | head -1)"'
```

## What restarted the recorder? (D-075)

`NRestarts=0` with a fresh `ActiveEnterTimestamp` means systemd did not restart
it — so either the droplet rebooted or someone ran `systemctl restart`. This
distinguishes them: if boot time is close to the recorder's start time, it was a
reboot. Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'uptime -s; systemctl show commonwealth-recorder -p ActiveEnterTimestamp --value; journalctl -u commonwealth-recorder --since "2026-08-06 05:30" --until "2026-08-06 06:30" --no-pager | head -20'
```

## Settle what Kalshi's `count_fp` means (D-072)

Decides whether 4% of D3 trades are genuine dust or whether every recorded
trade size is 100× too small. Read-only — GETs public market data, writes
nothing. Run on the home node.

```bash
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && git pull --quiet && .venv/bin/python tools/kalshi_count_probe.py'
```

Paste the whole output. It ends with a READING line naming (A), (B), or
INCONCLUSIVE; the parser stays unchanged until it does.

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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'systemctl is-active commonwealth-capitol commonwealth-capitol-export.timer; tailscale serve status'
```

To turn the proxy off entirely:

```
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'tailscale serve --http=80 off'
```

## WRDS / CRSP research access (D-142)

The two setup blocks, the licence rules and the per-dataset two-timestamp mapping live in
`docs/wrds.md`. Preflight: `python tools/check_wrds_access.py` on the home node.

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

Serves the freshly exported snapshots on <http://localhost:8765/>. The first
line frees the port if an earlier session left a server on it — without it the
new server dies with `Address already in use` and **the browser keeps showing
the older page**, which is what happened on 2026-09-10. The exporter writes
straight into `capitol/site/data/` (`--out`), the directory the pages fetch
from; that directory's own `.gitignore` keeps every snapshot out of git. The
earlier `ln -sfn` route is gone: `capitol/site/data/` is a real tracked
directory, so the link landed *inside* it and every page fetched a 404 and
showed "could not read" everywhere (2026-09-12). The server is
`tools/serve_capitol.py`, not `python3 -m http.server`: it answers every
request with `Cache-Control: no-store`, because Safari kept running a cached
`boot.js` across reloads and showed the old scaled-frame Atlas an hour after
the fluid one had been pulled (2026-09-12, D-147). Ctrl-C stops it.

```
cd ~/Commonwealth && (lsof -ti tcp:8765 | xargs kill 2>/dev/null; true) && git pull --ff-only && source .venv/bin/activate && python -m capitol.export --out capitol/site/data && python tools/serve_capitol.py 8765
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
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'cd /opt/commonwealth && mkdir -p /root/untracked && for f in tools/stream_window.py tools/qc_clock_audit.py; do if [ -f "$f" ] && ! git ls-files --error-unmatch "$f" >/dev/null 2>&1; then mv "$f" /root/untracked/; fi; done; git pull --ff-only --quiet && systemctl enable --now commonwealth-recorder && systemctl restart commonwealth-recorder && sleep 5 && systemctl is-active commonwealth-recorder && grep -A2 "^  kraken:" config/d1_universe.yaml | grep channels && free -m | head -2 && df -h / | tail -1'
```

If it prints `error: Your local changes to the following files would be
overwritten` instead, a tracked file was edited by hand on the droplet; paste
the file names and a `git stash` block will be issued for exactly those.
