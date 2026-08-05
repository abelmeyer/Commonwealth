---
title: Terminal fluency — a 3-week path
date: 2026-08-05
status: living
related: [runbook.md]
---

# Terminal fluency — a 3-week path

Written for this project's operator. Roughly 30 minutes a day; every drill uses
the real repo on the **home node** (your Mac) and none of them can hurt the VPS
recorder — the laptop is a dev machine now, so this is a safe sandbox.

The plan is tailored to the three incidents that actually cost us time:
a `#` comment that silently ate half a command block, a VPS block run on the
Mac, and a `pkill` pattern that matched nothing while the old server kept
running. Each week targets one of those failure classes.

## The four resources (in priority order)

| Resource | What it is | When to use |
|---|---|---|
| [MIT — The Missing Semester](https://missing.csail.mit.edu/) | Free lecture series + notes; the single best structured course on exactly this material | The backbone: one lecture per week (below) |
| [explainshell.com](https://explainshell.com/) | Paste any command, it annotates every flag from the man pages | Every time a runbook block contains something you don't recognize |
| [tldr pages](https://tldr.sh/) | Community "man pages, but just the examples" | Quick "how do I use X" lookups (`tail`, `grep`, `ssh`) |
| [Julia Evans — Wizard Zines](https://wizardzines.com/comics/) | Free one-page comics on individual commands; the "Bite Size Command Line" zine collects them | When a concept isn't clicking — clearest explanations in existence |

## Week 1 — processes: what's running, and how to stop it

Missing Semester: **"Course overview + the shell"** and the job-control half of
**"Command-line Environment"**. Concepts: foreground vs background (`&`), why
`nohup` keeps a process alive after the terminal closes, `pgrep`/`pkill`
match *patterns* not names (the MLflow incident: the process had re-exec'd
under a different name, so the pattern missed it), and `$?` (exit code —
`0` means the last command succeeded, anything else means it failed).

Safe drill on the home node — start a throwaway process, find it, kill it,
prove it's gone:

```bash
cd ~/Commonwealth
sleep 300 &
jobs
pgrep -fl sleep
pkill -f "sleep 300"
pgrep -fl sleep || echo "gone, and this line ran because pgrep exited nonzero"
```

## Week 2 — the two-machine model: where a command runs

Missing Semester: the ssh section of **"Command-line Environment"**. The single
most important idea: **a terminal window is a remote control, and `ssh` changes
which machine it points at.** `ssh host 'command'` runs one command over there
and comes back; plain `ssh host` moves your whole prompt over there until you
type `exit`. This is why every VPS block in the runbook starts with `ssh` —
the block itself picks the machine, so pasting it into the "wrong" terminal
can't hurt you.

Drill — prove you can tell which machine you're on at a glance:

```bash
hostname
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'hostname'
ssh -i ~/.ssh/commonwealth root@64.225.31.215 'uptime'
```

The first line prints your Mac's name; the second prints
`commonwealth-recorder` without ever leaving your Mac's prompt. When in doubt,
`hostname` answers "where am I?"

## Week 3 — logs: reading what the system is telling you

Missing Semester: **"Shell Tools and Scripting"** (first half). Concepts:
pipes (`|` feeds one command's output into the next), `tail -f` (watch a log
grow live — Ctrl-C stops *watching*, it does not stop the program writing the
log), `grep` to filter, `wc -l` to count, and Ctrl-R to search your own shell
history instead of retyping.

Drill on the home node against the real Kalshi log:

```bash
cd ~/Commonwealth
tail -20 data/kalshi.log
grep -c "cycle" data/kalshi.log
grep -i "warn" data/kalshi.log | tail -5
history | grep ssh | tail -5
```

## After the three weeks

You'll cover 90% of daily operation with: `cd`, `ls`, `pwd`, `hostname`,
`pgrep`/`pkill`, `nohup ... &`, `tail`, `grep`, `ssh`, `git pull`,
`systemctl status`. Everything else, look up on demand — fluency is knowing
*what kind* of tool you need, not memorizing flags. When a block in the
runbook confuses you, paste it into explainshell before running it; that habit
alone would have caught two of our three incidents.
