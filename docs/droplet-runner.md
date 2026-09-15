# Letting the integrator run droplet blocks itself — design, awaiting the operator's approval

**Status: PROPOSED (2026-09-15). Nothing here is built.** Writing the two files was
refused by the session's permission layer as an access mechanism the operator has not
approved, which is the correct refusal: this document is the approval request.

## The problem in one paragraph

The integrator session runs in a cloud container with no route to the droplet (port 22 is
unreachable; Kalshi's API is also blocked there). So every deploy, restart and diagnostic
on the droplet has been an operator block: paste, wait, paste back. On 2026-09-14 that cost
two rounds on the deploy alone. The home node is the operator's laptop and stays theirs —
WRDS is licensed to a person, `.env` holds their keys — but the *droplet* is a server the
project owns, and GitHub Actions runners can reach it.

## The design (three pieces, each reviewable in git)

1. **A dedicated key, not the operator's.** One `ssh-keygen` on the home node makes
   `~/.ssh/commonwealth-actions`; its public half goes into the droplet's
   `authorized_keys` as a **forced command** with `restrict`:
   `command="/opt/commonwealth/ops/actions-gate.sh",restrict ssh-ed25519 … commonwealth-actions`.
   A session with this key never gets a shell — sshd runs the gate and hands it the
   requested word. `restrict` also disables forwarding and ptys. The private half is
   pasted once into the repository secret `DROPLET_SSH_KEY` and never appears in chat.
2. **`ops/actions-gate.sh`**: a fixed `case` over allowlisted words — `status`, `pull`,
   `restart-kalshi`, `deploy-kalshi`, `kalshi-log [N]`, `recorder-log [N]`, `qc-latest`,
   `timers`, `disk`, `preflight`, `count-probe`, `snapshot` — and nothing else. The only
   argument it accepts is a line count for the two log tails. Deliberately absent, and to
   stay absent: anything that restarts `commonwealth-recorder` (a restart resets the
   72-hour clock), anything that reads or edits `.env`, any free-form command.
3. **`.github/workflows/droplet.yml`**: `workflow_dispatch` with the action as a `choice`
   input, inputs passed through `env` (never interpolated into the script), the droplet's
   host key pinned in `ops/droplet.known_hosts` with `StrictHostKeyChecking=yes`, one run
   at a time (`concurrency: droplet`), `permissions: contents: read`. The integrator
   triggers it with the GitHub tool it already has and reads the job log.

## What it changes about trust — stated plainly

The gate lives in the repo and the `pull` action updates it, so a PR merged to `main` can
change what the key may do. That is the same trust boundary every other file in this
repository already sits on (the integrator writes the risk logic too); the difference is
that a reviewer now sees the allowlist as a diff. The hard invariants in CLAUDE.md are
untouched: no live-trading flag, no credential, no `risk.yaml` change is reachable through
this path, and the key cannot reach the home node at all.

## What the operator does, once (after approval)

One block on the home node: generate the key, install the forced-command line on the
droplet, print the droplet's host key, and copy the private key to the clipboard. Then one
click-path: GitHub → repository → Settings → Secrets and variables → Actions → New
repository secret → name `DROPLET_SSH_KEY` → paste. Paste the printed host-key line back
to the integrator, who commits it as `ops/droplet.known_hosts`. From then on the deploy,
probe, preflight and snapshot blocks are the integrator's to run.

## Not chosen

* Reusing `~/.ssh/commonwealth` (the operator's root key) as the secret — unrestricted
  root from a runner, and the operator's own key in a second place.
* A self-hosted runner on the droplet — a long-lived GitHub agent with the repo token on
  the recording node; heavier and a larger surface than one forced-command key.
* Tailscale from the runner — another credential to store, and still a shell at the end.
