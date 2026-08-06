---
title: How a Claude session sees the VPS
date: 2026-08-06
status: living
related: [D-065, D-053, D-064, D-019, D-030]
---

# How a Claude session sees the VPS

## The question

Every integrator session so far has been blind to the recording node. It asks
the operator to run a command block, the operator pastes the output back, and
that round trip is the only channel. The operator asked whether that is
fixable permanently.

## The finding: it is not an `ssh` problem

The obvious guess is that the Claude Code cloud container is missing the `ssh`
binary and installing it would fix things. It would not. Measured from inside
the container on 2026-08-06:

```
64.225.31.215:22  ->  TimeoutError (timed out)
github.com:443    ->  OK
```

Outbound traffic leaves through an HTTPS proxy (`HTTPS_PROXY` is set to a
loopback port); **raw TCP on port 22 does not leave the container at all.**
Installing an ssh client would produce the same timeout with a better error
message. This is the environment's network policy doing exactly what it is
designed to do, not a bug.

Two consequences follow:

1. Any permanent fix has to speak **HTTPS**, because that is the only protocol
   that gets out.
2. The direction has to be **VPS pushes out**, not session reaches in. Nothing
   in the container can open a connection to the droplet.

## Why "just give Claude ssh" is the wrong goal anyway

Even if the network policy were widened to allow port 22 and a private key were
injected as an environment secret, it would be a bad trade. The integrator's
first duty is protecting the data clock, and the single most effective way to
break the 72h zero-gap window is `systemctl restart commonwealth-recorder`. An
agent with root on the droplet has that power permanently, along with the power
to delete the store — the one asset in this project that cannot be bought back.

The asymmetry worth engineering for: **read everything, touch nothing.** A
push-based status channel gives a session ~95% of the practical benefit of ssh
(it can see unit states, disk, logs, and the QC report without asking) while
being structurally incapable of stopping a recorder. That is the same posture
SPEC §12 and D-019/D-030 already take toward LLM components everywhere else in
this system: observation is free, action goes through a human.

## The mechanism (D-065)

`tools/vps_status.sh` on the VPS collects unit states, disk, log tails and the
latest QC report into one markdown block. It is read-only by construction —
every command in it inspects, none starts or stops anything.

- Run bare, it prints the block for the operator to paste. Useful immediately,
  no credential, no setup: it replaces three ask-blocks with one.
- Run with `--publish`, it also commits that block to the `ops/vps-status`
  branch, which any Claude session reads over HTTPS through the GitHub MCP with
  no operator in the loop.

A systemd timer polls every 2 minutes and publishes **only when material state
changes** (D-073), with an hourly liveness beat. Quiet time costs nothing; a
restart or a failed audit is readable within ~2 minutes.

### Why there is no "live" option, measured rather than assumed

The obvious upgrade is for a session to read the droplet on demand. It cannot,
and not because of the polling interval. The agent proxy answers **403 to
CONNECT for every host not on its allowlist** — verified 2026-08-06 against
both `example.com:443` and the droplet itself:

```
connect_rejected  gateway answered 403 to CONNECT   example.com:443
connect_rejected  gateway answered 403 to CONNECT   64.225.31.215:443
```

So a status endpoint served from the VPS would be unreachable no matter how it
was built. GitHub is on the allowlist, which is why the push channel works —
and it is the *only* channel available. Freshness is therefore bounded by how
often the VPS pushes, which is what makes publish-on-change the right design
rather than a compromise.

Worth stating plainly: a session only reads at the start of a turn, so "live"
would buy less than it sounds like. What matters is that when a session *does*
look, every material event since the last look is present and timestamped —
which publish-on-change gives, and a sampled live view would not.

### What this costs in credentials

One fine-grained GitHub personal access token stored on the VPS:

- scope: **contents: write**, on `abelmeyer/Commonwealth` only
- lives in the VPS environment, **never in a Claude session**
- grants the ability to write to this one repository — *not* shell on the
  droplet, not access to any other repo, not anything on the operator's account

Compare with the ssh alternative, whose credential is a key granting root on
the box holding the tape. The blast radius of the token leaking is "someone can
push commits to a repo whose main branch is protected and requires green CI".

**Set to no expiration** (operator choice, 2026-08-06). That means it does not
self-revoke — the operator asked to be told explicitly if this channel is ever
no longer needed, so they can revoke it themselves (GitHub → Settings →
Developer settings → Personal access tokens → Fine-grained tokens → this
token → Delete). **Any session that removes `--publish` usage, retires
`tools/vps_status.sh`, decommissions the VPS, or otherwise makes this channel
unnecessary MUST say so explicitly to the operator** — this is a standing
obligation, not a one-time note. Until then the token stays live by design.

### Branch hygiene

`ops/vps-status` is a snapshot branch, not history: the publisher force-pushes
a single commit each time so it cannot grow to thousands of commits. It is
excluded from CI (`.github/workflows/ci.yml` `branches-ignore`) because a
status push is not a code change and must not burn Actions minutes or create
the impression of a failing build. It is never merged into main.

## Setup (operator, one time — only after approving the token)

Full command blocks live in `docs/runbook.md` under "Publish VPS status
automatically". The short version: create the fine-grained PAT, append it to
the VPS `.env`, install the timer unit.

## Status

The script and the CI exclusion are merged and ready. The **token and timer are
not installed** — that is a credential decision and waits on the operator.
Until then the bare (paste-back) form works with no setup at all.
