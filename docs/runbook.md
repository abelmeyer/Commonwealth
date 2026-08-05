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

Update to the latest code:

```bash
cd /opt/commonwealth
git pull
systemctl restart commonwealth-recorder
systemctl is-active commonwealth-recorder
```
