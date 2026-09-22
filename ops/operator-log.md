---
title: Operator action log
status: append-only
related: [D-061, D-075]
---

# Operator action log

**Every operator command block that completes gets one line here, by whichever
session asked for it, at the moment the result comes back.**

## Why this file exists (D-075)

Parallel Claude sessions share **nothing** except this repository. A session
cannot see another session's chat, cannot see what the operator ran there, and
cannot see results pasted into it. On 2026-08-06 that cost a full round trip:
the operator had already run four command blocks in another session, and this
session — having no way to know — asked for them again. The operator's reaction
("Is this not in your memory?") is the right question with an uncomfortable
answer: **no, and it never can be, unless it is written here.**

This is D-061's principle applied to operator actions rather than decisions:
the repo is the memory. A result that lives only in a chat window did not
happen, as far as every other session and every future session is concerned.

## Rules

- Append; never edit or reorder existing lines. Conflicts are then trivial.
- Log it when the result **comes back**, not when the block is sent.
- One line: UTC timestamp · block name · outcome · session.
- Log failures and hangs too. "Block C hung, killed after 20 min" is exactly
  the fact the next session needs and the one most likely to go unrecorded.
- Facts that change project state still go to PROGRESS.md / DECISIONS.md as
  well. This file is the ledger of *what was run*, not a replacement for the
  record of *what it means*.

## Log

| UTC | Block | Outcome | Session |
|---|---|---|---|
| 2026-08-06 02:39 | Kalshi `--once` on VPS | ✅ 347 markets, book 7777, trades 36243, failures 0 | integrator-7lqpni |
| 2026-08-06 02:40 | Install `commonwealth-kalshi` unit | ✅ active; poller started node=vps-nyc3 | integrator-7lqpni |
| 2026-08-06 05:48 | QC audit `--once` (pre-streaming build) | ❌ **OOM-killed**, exit 137, no report (D-071) | integrator-7lqpni |
| 2026-08-06 05:49 | Kalshi poller restart for D-066 evidence | ✅ counts are fractional: 0.21, 0.01, 0.33, 0.03 (D-072) | integrator-7lqpni |
| 2026-08-06 06:18 | **Recorder became active** — cause not established | ⚠️ **72h clock reset** from 2026-08-05 20:15 to this time | unknown / parallel |
| 2026-08-06 06:31 | Block A — OOM post-mortem | ✅ NRestarts=0; OOM killed PID 11135 (the QC process, not the recorder) | integrator-7lqpni |
| 2026-08-06 06:32 | Block B — add 2 GB swap | ✅ `Swap: 2047` active | integrator-7lqpni |
| 2026-08-06 06:34 | Block B rerun | ⚠️ `fallocate failed: Text file busy` — expected, swap already present; harmless | integrator-7lqpni |
| 2026-08-06 06:32+ | Block C — QC audit (streaming build) | ❌ **hung, never finished** — ~700 Kalshi feeds × 144 slices (D-075) | integrator-7lqpni |
| (unrecorded) | Blocks A/B/D/E in an earlier session | ⚠️ operator reports these ran; results were never written to the repo, so no session can see them | other |
| 2026-08-06 07:47 | Block 1 — restart cause (`uptime -s` + journal) | ✅ **SOLVED**: boot was 2026-08-05 18:51:40, so NOT a reboot. Two manual `systemctl restart` at 06:17:11 and 06:18:04. Clock runs from 06:18:08 | integrator-7lqpni |
| 2026-08-06 07:54 | Block 2 — QC audit, 2h window | ✅ **FIRST QC REPORT EVER PRODUCED.** exit=1, `QC FAIL: 694 feeds audited, 6 missing, 694 with findings`. Ran in 34s. Adaptive chunking + progress logging both working | integrator-7lqpni |
| 2026-08-06 ~07:55 | 24h QC run (backgrounded) | ⏳ started by operator; overwrites `data/qc/2026-08-06.md` | integrator-7lqpni |
| 2026-08-06 08:0x | Delete merged worker branches | ❌ `403` — this session's token cannot delete refs; branches left in place | integrator-7lqpni |
| 2026-08-06 07:54 | 24h QC run (adaptive build, backgrounded) | ✅ completed; report at data/qc/2026-08-06.md; gap detail pasted and analyzed (D-077) | integrator-7lqpni |
| 2026-08-06 08:2x | Gap-detail paste | ✅ leading edges = pre-recording (explained). ❌ REAL D1 gap 07:01–07:16 all symbols both channels → **clock restarts from 07:16:05**. ⚠️ Kalshi feeds silent 07:07→07:54, poller possibly down (D-077) | integrator-7lqpni |
| 2026-08-06 08:2x | Repo visibility | ✅ operator flipped Commonwealth to PRIVATE (D-074 executed) | operator |
| 2026-08-06 08:2x | Count probe first run | ❌ ModuleNotFoundError (missing sys.path bootstrap — script bug, fixed same hour) | integrator-7lqpni |
| 2026-08-06 20:07 | Depth 10 → 3 + recorder restart | ✅ `RECORDER_BOOK_MAX_DEPTH=3`, recorder writing clean. ⚠️ disk still 98% (556M free) — swapoff was never run | operator |
| 2026-08-06 20:0x | Swapoff block | ⏳ NOT YET RUN — 2.1G still reclaimable, this is the fastest headroom available | operator |
| 2026-08-06 ~20:3x | Round 4 launched: Tracks M + N | ✅ operator running J/K/L/M/N — five worker sessions in parallel | operator |
- 2026-08-06 ~21:30 UTC — INTEGRATOR (no operator action): reviewed PRs #41/#43/#44/#45/#46/#47.
  #46 HELD, real defect (D-087). Installed `arcticdb` locally to run tests CI skips.
  Attempted no merges: Actions is queuing jobs without runners (D-089). Nothing run on the VPS.
- 2026-08-07 ~02:15 UTC — INTEGRATOR: merged PRs #41/#43/#44/#45/#46/#47 (CI recovered on its own).
  Operator ran store_stats -> D-094: store is 98.5% retained-version bookkeeping. Recorder STOPPED
  by operator; kalshi libraries deleted earlier (~1.4 GB). Disk 360 MB free. Rebuild pending.
- 2026-08-09 ~03:00 UTC — OPERATOR: book_l2 rebuild on the fixed tool: 8,984,104 rows verified,
  18.75 GB -> 0.193 GB (1.0%). All feeds ORDERED. Old store not yet freed; recorder still stopped.
- 2026-08-09 ~03:30 UTC — INTEGRATOR: opened + reviewed + merged Q/R/S/T (#51-#54) and #49/#50.
  Gauntlet steps 1-7 all on main; 2,226 tests. Round 7 chartered (U-AA), tracks doc newest-first.
- 2026-08-09 ~05:00 UTC — OPERATOR: store swap OK (21G free, recorder active, NEW 72h CLOCK from
  ~02:55 UTC -> completes ~08-12). QC first report EVER: FAIL explained by restart-straddling
  window (D-099); next in-clock run is the real test. Fixture export failed: no pyarrow in VPS
  venv; redo block issued. All Round 7 tracks launched; AB chartered build-only; #55 merged.
- 2026-08-09 ~06:45 UTC — INTEGRATOR: wave 3 merged (#67-#73: V calibration, AC schema, AD d2,
  AF mc-pages, AG village, AI chronicle, AJ mirofish) + #59/#61-#66 earlier. Journal verdict:
  NO blackout — recorder started 04:54:42, clock -> ~08-12 04:55 UTC (D-101). AE only absent
  letter. Round 9 chartered (AK-AP). Expect ONE spurious QC Slack ping ~08-10 03:30 UTC.
- 2026-08-09 ~07:20 UTC — OPERATOR: QC edge fix deployed to VPS (git pull). AE closed after #75
  merged. Round 10 launched. INTEGRATOR: Round 11 chartered (AW red team, AX paper) — gated on
  Rounds 9-10 merging; the worker buildout phase is ending.
- 2026-08-09 ~08:50 UTC — INTEGRATOR: #77-#88 ALL MERGED (Rounds 9+10 complete). D-107 flake fixed
  (was failing every PR's py3.9). Round 11 (AW/AX) is GO. Operator closed AK/AL/AN/AO/AP + rest.
- 2026-08-09 ~09:15 UTC — OPERATOR DECISION: first real trial (T-0002, H2 order-flow imbalance)
  WAITS for the 72h clock to complete ~08-12 04:55 UTC. Recorded D-111. Rounds 11+12 launched
  (AW/AX/AY/AZ/BA/BB/BC/BD). Reconcile side/symbol bug fixed (#90, D-110).
- 2026-08-29 ~23:55 UTC — OPERATOR: stopped `commonwealth-recorder` + `commonwealth-kalshi` on the
  VPS (crash-looping since 08-24 disk-full; 52k restarts). `failed` / `inactive` confirmed.
- 2026-08-30 — OPERATOR: appended SUPABASE_URL + SUPABASE_SERVICE_KEY (new sb_secret key) to home
  `.env`; first syslog-truncate block FAILED (`gzip: No space left on device` — the && chain never
  reached truncate).
- 2026-08-31 ~03:33 UTC — OPERATOR: plain truncate of /var/log/syslog OK → 108M free (tail saved
  to home `data/syslog-crashloop-tail-20260830.log` beforehand by integrator).
- 2026-08-31 ~03:53 UTC — INTEGRATOR (ssh): rsyslog was dumping a ~50k "message lost" backlog into
  the fresh syslog (27MB in 20min) — restarted rsyslog, spam stopped. Purged pip cache (127M) +
  /var/lib/apt/lists (193M) → 427M free. Installed tailscale 1.102.3 (re-cleared lists after) →
  ~354M free. Deployed main @ e7487ab to /opt/commonwealth; `pip install supabase` (2.31.0) into
  VPS venv; SUPABASE_* copied into VPS .env. Units created + enabled: `commonwealth-capitol`
  (http.server, 127.0.0.1:8765 only) + `commonwealth-capitol-export.timer` (10min); first export
  10/10 snapshots. `tailscale up` issued — auth URL awaiting operator click; serve config follows.
- 2026-08-31 ~04:10 UTC — INTEGRATOR (ssh, read-only): 72h QC audit over the completed clock
  window (2026-08-09 04:54:47 → 08-12 04:54:47 UTC) launched on the VPS via
  `run_once(QCConfig(window_hours=72), now=<clock end>)` — Phase 0 acceptance evidence. Result
  pending (backgrounded).
- 2026-09-01 — INTEGRATOR (ssh): 72h acceptance audit finally ran to completion on the VPS after
  three instrument failures (SSH-drop, heredoc-EOF, sys.path) and a second disk-full
  (unattended-upgrades re-downloaded 283MB of apt caches — both apt timers now DISABLED until the
  resize). Result: **D1 PERFECT — six kraken feeds, zero gaps of any kind, schema-valid** over
  2026-08-09 04:54:47 → 08-12 04:54:47 UTC; report `data/qc/2026-08-12.{md,json}` (VPS).
  Overall report verdict FAIL = 317 kalshi D3 observed-only feeds with 14–26min interior polling
  holes → open Phase 1 finding. **Phase 0 acceptance recorded (D-127); PROGRESS box ticked.**
  Also this stretch: PR #124 verified + merged (D-126); rsyslog spin (19 CPU-h) killed by restart.
- 2026-09-06 — INTEGRATOR: operator approved the migrations. Live-schema inspection first:
  **the 2026-08-05 mechanism-floor migration was ALREADY APPLIED** (constraint reads >= 200,
  `predicted_sign` is the enum) but is absent from the `supabase_migrations` ledger — re-applying
  would have errored on the existing type. Closes handoff item 2(a). Applied
  `verdict_evidence` only (all four tables empty, so nothing invalidated); verified `judged` now
  admitted. Closed the Python half in `funnel/store.py` (`VERDICT_OUTCOMES`) — the migration alone
  would have relocated the refusal rather than fixed it; one test flipped to the new truth.
  195 funnel+intake tests pass. Did NOT apply the other six drafted audit migrations.
- 2026-09-06 — INTEGRATOR (ssh, read-only): streamed the accepted window off the droplet with the
  new `tools/stream_window.py` (stdout Arrow IPC, zero droplet disk — `extract_window.py` cannot
  run under its 400 MB floor). Local artifacts in `data/accepted-window/`. Measured findings in
  `docs/recorder-data-usability.md` / D-128: trades clean and adopted; legacy book_l2 refused for
  price-level use (BTC/ETH 120/120 crossed); SOL shape-only. Also: tailscaled restarted, fresh
  auth URL issued (previous expired unclicked); apt timers left DISABLED.
- 2026-09-06 — OPERATOR: clicked the fresh Tailscale auth URL; `commonwealth-recorder` joined the
  `abelmeyer.github` tailnet (100.67.40.45), alongside abels-macbook-air and iphone183.
- 2026-09-06 — INTEGRATOR (ssh): `tailscale serve --bg 8765` (HTTPS) HUNG — the tailnet has no
  HTTPS certs enabled, so cert provisioning never returns. Used `--bg --http=80 8765` instead,
  which needs no cert. **The Capitol is LIVE at http://commonwealth-recorder.tail9df440.ts.net/**
  — verified HTTP 200 with the real Arena Map page, snapshots 3 min old, verdicts reading Supabase
  live (`empty`, not `unavailable`). Verified NOT publicly exposed: the droplet's public IP
  returns HTTP 000 on both :80 and :8765. Note the bare short hostname and the raw tailnet IP both
  fail (serve routes on Host header) — the FQDN is the URL. Runbook section added. PR #127 merged.
- 2026-09-06 — OPERATOR: London Strategic Edge free API key added to the home-node `.env` ("LSE key in"). ✅ No probe run yet — `tools/lse_probe.py` lands with PR #128; block in the 2026-09-06 reply.
- 2026-09-06 — INTEGRATOR (scout session): PR #128 opened (D-129..D-132, SPEC v1.6, RULES Amendment 6, Round 14 CB charter). Nothing run on the VPS.
- 2026-09-06 — OPERATOR: `python3 tools/lse_probe.py` on the home node ✅ ran clean (screenshot pasted): DELISTED FAIL, VENUE FAIL, CALENDAR PASS, PIT PASS, MACRO FAIL, ALLOWANCE UNKNOWN → D-134. `.env` still has LSE_API_KEY twice (dedupe block re-issued with step-by-step).
- 2026-09-06 — OPERATOR: `.env` dedupe block ran → printed **0** (both LSE_API_KEY lines were placeholders; the working key lived only in that Terminal's environment). `.env` now has no LSE key; TextEdit re-add steps issued.
- 2026-09-07 — OPERATOR: LSE API key regenerated on the vendor site and re-entered in the home-node `.env` via TextEdit ✅ (`grep -c` → 1). Old key (exposed in a chat screenshot) is dead.
- 2026-09-07 — OPERATOR: WRDS account requested through Duke's registration page ("I requested the WRDS account") — pending approval; the D2-via-CRSP track and the district decision wait on it. Also reported: Atlas needle spun the long way past nine o'clock → fixed in prototype v2.4 (same URL).
- 2026-09-10 — OPERATOR: WRDS account APPROVED (Duke). D2 research via CRSP unblocked → D-142; preflight block in `docs/wrds.md` not yet run.

- 2026-09-10 — OPERATOR (home node): WRDS Block 1 ran on a checkout without the branch → `requirements-wrds.txt` not found (pip FAILED); the `.env` half succeeded: `WRDS_USERNAME=abelmeyer` written. Re-issued as one block that fetches the branch first.
- 2026-09-10 — OPERATOR: district decision "I like D3 + D2" → D-143 (D3 primary live, D2 research on WRDS, D1 recorded/live deferred); VPS focus block issued (stop + disable `commonwealth-recorder`), not yet run.
- 2026-09-10 — OPERATOR: WRDS Block 1 FAILED again — `requirements-wrds.txt` still not found. Root cause: the block used `git checkout` on an existing local branch, which left the checkout 3 commits behind origin (git said so; the `&&` chain moved on). Same cause made the Capitol serve the pre-port Atlas, and port 8765 was still held by an earlier `http.server` (`Address already in use`), so the browser kept the stale page. → D-145; blocks rewritten with `git pull --ff-only` + a port free.
- 2026-09-10 — OPERATOR: `python -m capitol.export` on the home node ✅ 11 snapshots (live=9 empty=2, unavailable=0); the two `spread calibration kept only 9/3 of 200 sampled book states` warnings are the known D-114 crossed-book defect, not a new fault.
- 2026-09-10 — OPERATOR: asked whether the current droplet can handle crypto (offered to pay for a bigger one; prefers something live in each asset class) → D-144: keep the recorder, `channels: [trades]` only, no resize today. VPS block issued, not yet run.
- 2026-09-12 — OPERATOR (home node): WRDS Block 2 (`tools/check_wrds_access.py`) ✅ `WRDS: connected`, 334 libraries visible; crsp, comp, ibes, ff, tfn, wrdssec, taqmsec, optionm, trace PRESENT; audit ABSENT; read probe `crsp.dsf` rows on 2023-01-03 = 9493; **verdict: READY FOR D2 RESEARCH**. Inventory recorded in `docs/wrds.md`.
- 2026-09-12 — OPERATOR (home node): D-145 Capitol block ✅ — branch pulled, `python -m capitol.export` live=9 empty=2, `Serving HTTP on :: port 8765`. The pages seen were the pre-port Research/Data/Testing/Graveyard/Trading (ported after, 72589f3) — re-run the block to see the finals.
- 2026-09-12 — OPERATOR (home node → VPS): D-144 trades-only block ❌ `git pull` aborted: `untracked working tree files would be overwritten by merge: tools/qc_clock_audit.py tools/stream_window.py` (hand-copied on 2026-09-06, now tracked). Recorder unchanged. Block re-issued with the two files moved to `/root/untracked/` first (runbook § D-144) — and held until the branch merges: the droplet tracks `main`, which still says `[l2_book, trades]`.
- 2026-09-12 — OPERATOR (home node): Capitol block re-run ✅ pulled 87de9a5, export live=9 empty=2, served on 8765 — but every `/data/*.json` was a **404** (server log pasted) and every panel showed "could not read". Cause: my block's `ln -sfn` targets `capitol/site/data`, a real tracked directory, so the link landed *inside* it. Block rewritten to `python -m capitol.export --out capitol/site/data` (runbook § "Look at the Capitol on the home node"; README in that directory corrected too). Not a data fault.
- 2026-09-12 — OPERATOR: screenshot of the Atlas on the laptop — scoreboard, dial and pill all floating inward (the 1440×900 frame scaled to 0.82 and centred). → D-147: fluid Atlas, layout screen in CI, motion pass. Asked for the PR ("if it is blocking anything") and approved the wiring plan.
- 2026-09-12 — INTEGRATOR: **PR #129 opened** (D-133 … D-147; 26 commits) at the operator's word ("open the pr if it is blocking anything" — it blocks the VPS trades-only recorder, which tracks `main`). Session subscribed to its CI and review events. Nothing run on the VPS.
- 2026-09-12 — OPERATOR (home node): corrected Capitol block ✅ pulled 85cd105, `python -m capitol.export --out capitol/site/data` live=9 empty=2, served on 8765 — **real data on the Atlas** (4 drafts on the scoreboard, −$11.00 all-time, snapshot 0m ago). But the page still showed the old scaled-frame layout (scoreboard 312px wide, ~170px margins): Safari served a cached `boot.js`/`capitol.css` across the reload. → `tools/serve_capitol.py` (no-store) replaces `python3 -m http.server` in the runbook block.
- 2026-09-12 — OPERATOR: "Merge 129" → **PR #129 merged to main** (8e6f574) by the integrator on the operator's word. Branch restarted from main. VPS trades-only block re-issued (now valid: main carries `channels: [trades]`).
- 2026-09-12 — OPERATOR (home node): corrected Capitol block ✅ — fluid Atlas confirmed on the laptop ("Atlas looks much better"). Asked for the Data page's feeds broken down by asset class, and for Phases 0–2 to be closed so Phase 3 can open.
- 2026-09-12 — OPERATOR (home node → VPS): D-144 trades-only block ran; printed **`activating`** and stopped (`systemctl is-active` exits non-zero on it, so the `&&` chain swallowed the rest). Diagnosed as a crash loop by construction (D-150); read-only diagnostic block issued, with a one-line `.env` fix block behind it. The Kalshi poller has been stopped since 2026-08-29 and the same fix block restarts it. **No D1/D3 data has been recorded since 2026-08-24.**
- 2026-09-12 — OPERATOR (home node → VPS): `activating` diagnostic ✅ ran, and it confirms the predicted cause exactly: `pydantic_core.ValidationError: book_record_depth=10 exceeds book_max_depth=3`, `RECORDER_BOOK_MAX_DEPTH=3` still in the droplet's `.env`, `channels: [trades]` in the YAML (the guard fires regardless), `NRestarts=429`, `ActiveState=activating` / `SubState=auto-restart`, `commonwealth-kalshi` `inactive`, droplet at `8e6f574` (main, post-#129). **New finding in the same paste: `/dev/vda1 24G used 23G, 256M free, 99%`** — the box is 256 MB from its third disk-full. The fix block was rewritten to vacuum the journal and clean the apt cache before touching `.env`, and to print `df` before and after (runbook § "`activating` means a crash loop"). Nothing recorded since 2026-08-24; Kalshi poller down since 2026-08-29.
- 2026-09-12 — INTEGRATOR: **Round 15 launched** — four worker sessions (Capitol auto-refresh, WRDS-as-RESEARCH on the Data page, the Warden's PredicateEvaluator, the trial #1 rehearsal), chartered in `docs/parallel-tracks.md`. Three stalled within a minute on `mcp__…` permission prompts (`list_repos`, `get_session`) that no one was present to answer; unstuck from this session with `create_trigger(persistent_session_id=…)` + `fire_trigger`, and re-briefed with a standing rule: call no MCP tool, push the branch, let the integrator open the PR. Lesson written into `docs/parallel-tracks.md` § Round 15. PRs #130 and #131 merged; main is green again.
- 2026-09-12 — OPERATOR (home node → VPS): the combined fix block ✅ **the recorder is recording again.** `commonwealth-recorder` and `commonwealth-kalshi` both `active`; the log shows `starting recorder node=vps-nyc3` and `added kraken: 3 symbols, channels=['trades'], feed max_depth=None, recording depth=10`; NRestarts stopped at 532. **The disk did not move: 256M → 262M free, still 99%** — the journal and apt cache were not what filled it, and D-094's diagnosis stands (8.9M rows of real data occupying ~21 GB of retained ArcticDB versions). Store rebuild is the remedy and needs its own block. Two live observations from the restarted poller: arcticdb notes `Column trade_id does not have non null elements` (informational), and Kalshi trades with `count_fp` of 0.16 / 0.19 / 0.32 / 0.01 are being **DROPPED** below the 1-contract floor — the open D-072 question, now with a running poller to probe it.
- 2026-09-12 — OPERATOR (home node): D2 CRSP loader block ❌ `WRDS read failed (RuntimeError): set WRDS_USERNAME in .env`. **Not the operator's fault and not a WRDS problem**: `tools/check_wrds_access.py` reads `.env` by hand, while the loader read only `os.environ`, so a username that was already in `.env` was invisible to it. Fixed in `districts/d2/universe_loader.py` (`username_from_env_file`), with the `python -m` double-import warning fixed alongside. Block to re-run after a pull.
- 2026-09-12 — OPERATOR (home node → VPS): disk measurement ✅ and it rewrites the diagnosis. `data/arctic` is 21 GB holding **104,741,589 rows**: `book_l2` 70.6M rows / 16.09 GB / 228 B/row, `kalshi_book` 33.5M / 5.04 GB, `trades` 549k / 0.46 GB, `kalshi_trades` 124k / 0.02 GB. This is **not** D-094's bloat (8.8M rows at 2,063 B/row) — the writer fix held; this is real tape volume plus ~6× encoding overhead. A rebuild would land near 3 GB, but it must write its output before it frees anything and there are 255 MB free, so the rebuild cannot run in place. Three options written into the runbook (copy out and back via the home node; a detachable DO volume; or give up the QC-refused `book_l2` tape). Operator's call; option 1 keeps everything.
- 2026-09-12 — OPERATOR (home node): D2 CRSP loader ✅ **wrote `data/d2/universe.csv.gz`** — 78,716 listing intervals · 26,010 distinct tickers · first listed 1945-10-31 · last listed 2024-12-31. **But all 78,716 carried a delisting date**, which is never true of a live market: CRSP closes every name row at `nameendt`, and for a living company that is the file's end date (2024-12-31), which my code compared against *today*. Survivorship bias with the sign flipped — burying the living instead of dropping the dead, and any universe asked for a date after the file's end would have come back empty. Fixed in `districts/d2/wrds_source.py` (compare against the data's own end, not the wall clock) with a test; the summary now prints the ended/open split so the next paste says it at a glance. **Re-run the loader after a pull.**
- 2026-09-12 — OPERATOR (home node): D2 CRSP loader re-run ✅ after the fix — **78,716 listing intervals · 26,010 distinct tickers · 74,912 ended, 3,804 still open at the end of the data · first listed 1945-10-31 · last listed 2024-12-31**. 3,804 open names is the right order for US common shares on the three major exchanges, and the ended/open split is what the earlier all-78,716-delisted answer was hiding. `data/d2/universe.csv.gz` exists on the home node (gitignored, machine-local by licence). D2's PIT universe is now real data.
- 2026-09-12 — OPERATOR (home node → VPS): Kalshi `count_fp` probe ✅ ran, verdict **INCONCLUSIVE by the distribution test** — 893 trades over 40 markets: 87.1% whole numbers, 100% exact hundredths, 3.0% below 1.0, min 0.01 / max 2500, raw samples `'4.00' '5.00' '2.00' '10.00'`. Too integral for reading B, too fractional for reading A's 95% threshold. The samples argue against B on their own (under B, `'10.00'` would be 1,000 contracts in one trade), but D-072's rule holds: no parser change on a guess. The probe now carries a test that does not depend on a threshold — sum `count_fp` over a market's whole trade history and compare with the venue's own published `volume` in contracts; the ratio is 1 under A and 0.01 under B. Re-run needed.
- 2026-09-12 — OPERATOR: chose **resize the droplet to the $12 plan** (2 GB / 50 GB) over the free copy-out-and-back path. Click-path and the four blocks (stop + power off, resize, verify, rebuild) written into the runbook § "Resize the droplet to the $12 plan".
- 2026-09-12 — OPERATOR: **droplet resized to the $12 plan** (2 GB / 1 vCPU / 50 GB) — the panel shows the $12 card as CURRENT PLAN and the $4/$6 cards greyed as "not available because it has a smaller disk", which is the confirmation that the disk grew and cannot shrink. Powered on. **But ssh to 64.225.31.215:22 times out**, so the §deploy standing-units block did not run and nothing is installed yet. Next: confirm the panel badge reads Online and the Networking tab still shows 64.225.31.215, then reach it; DigitalOcean's own web console (Access → Launch Droplet Console) works when ssh does not.
- 2026-09-12 — OPERATOR (home node): first real `tools/preflight_first_trial.py` run — NOT READY, 3 passed · 2 caveats · 4 blocking · 2 could not check. Two findings worth keeping: **MLflow answered HTTP 403 on /health**, which is macOS AirPlay Receiver holding port 5000 rather than MLflow being down (runbook § "Start MLflow" now says how to tell them apart), and the Supabase check **blocked on five Phase 5-7 tables** the registration never writes — my defect, contradicting D-148, fixed so only the four registration tables block.
- 2026-09-12 — INTEGRATOR: **Round 15 complete.** All four worker pull requests merged (#133 research datasets + Trading asset-class filter, #135 Capitol auto-refresh, #136 the Warden's evaluator/registry/nightly unit, #137 the trial-#1 rehearsal), plus #134. Each needed main merged in by hand; the only conflicts were the append point in DECISIONS.md. D-157 charters a standing triage agent (daily, opens PRs, no ssh, no .env, no merge to main).
- 2026-09-14 — INTEGRATOR (Supabase MCP): migration-ledger repair. `supabase_migrations.schema_migrations`
  lacked the D-057 mechanism-floor row (constraint verified live, `>= 200`, enum present) and held
  `verdict_evidence` under auto-version `20260906161648`. Inserted `20260805120000 mechanism_floor_and_sign`,
  updated verdict_evidence to `20260811120000`. Ledger now: v1 · mechanism_floor_and_sign · verdict_evidence,
  matching `supabase/migrations/`. No schema changed. Session-close sweep otherwise docs-only (D-159).
- 2026-09-12 — OPERATOR (home node → VPS): standing-units §deploy block ✅ **the three timers are installed and running.** Three symlinks created into `timers.target.wants` (`commonwealth-qc.timer`, `commonwealth-recorder-health.timer`, `commonwealth-warden.timer`) and all three `is-active` lines printed `active`. Note for the next session: the block's `systemctl list-timers --no-pager | head -6` did **not** show the three new timers, and that is my block's defect, not a failure — their next fire times (recorder-health ~00:05, qc 03:30, warden 04:00 UTC) all sort after the 00:00:00 rows that `head -6` cut off. The three `active` lines are the proof; a future verification block should filter by name rather than truncate.
- 2026-09-12 — OPERATOR (home node → VPS): post-resize droplet health ✅ **the resize landed and both feeds are recording.** `/dev/vda1 48G total · 23G used · 25G available · 49%` (was 99% full with ~260M free) and `Mem: total 1967` MB — the $12 plan is real on the box, not just in the panel. `commonwealth-recorder` and `commonwealth-kalshi` both `active`. `tail -4 data/recorder.log` showed four arcticdb lines at 23:50:12–23:50:22 UTC, i.e. **writes landing seconds apart** — the recorder is live. All four were `Column trade_id does not have non null elements`, which is the already-documented defect (`docs/recorder-data-usability.md` § "One defect found": `trade_id` NULL on all 198,832 rows, no dedup key, no venue join key), not a new fault and not an error — arcticdb logs it at INFO on every write. Store rebuild is now unblocked: 25G free is ample headroom.
- 2026-09-12 — OPERATOR (home node): `ANTHROPIC_API_KEY` set ✅ (`grep -c "^ANTHROPIC_API_KEY=sk-" .env` → `1`) but **`LLMCLIENTS_LIVE_ENABLED` is absent** — the second grep printed nothing. The key alone does not open the gauntlet; `funnel/assembly.py` refuses on the flag. Preflight re-run: **NOT READY — 5 passed · 2 caveats · 4 blocking · 0 could not be checked.** Two of the four blockers are stale-checkout artifacts, not system faults: the repository-state check reports the home node at **`619a235`, 24 commits behind** the branch head, so (a) the Supabase check still STOPs on the five Phase 5-7 tables although all four registration tables are present — the `REGISTRATION_TABLES` fix is in a later commit — and (b) the run showed no LLM-audit-key check at all, because `AUDIT_ENV_VARS` was added after that commit too. The two real blockers are one fact: **the 72-hour zero-gap clock reads 0.0h of 72h**, because the newest nightly QC report is still `data/qc/2026-08-06.md` and says FAIL. The QC timer installed tonight writes the first fresh report at 03:30 UTC; the clock then counts from the recorder's restart, so the earliest honest trial #1 is ~3 days out and no action shortens it. Also fixed from this run: `.claude/launch.json` was the one uncommitted change — machine-local, now gitignored (`24ff807`).
- 2026-09-14 — OPERATOR (home node): `bash tools/install_skills.sh --list` then `bash tools/install_skills.sh` ✅ core set vendored — ponytail 6 · agent-skills 25 · superpowers 14 · impeccable 2 → **85 skills**. Then a re-run after the dedupe fix reported **130** — my installer deleted its provenance markers at the end of each run, so the second run namespaced every existing folder as a stranger's and installed a duplicate beside it. Fixed (`.vendored-from`, never deleted); `tools/clean_duplicate_skills.sh` written to remove the ~45 extras.
- 2026-09-14 — OPERATOR (home node): `bash tools/clean_duplicate_skills.sh` ❌ **died on line 15: `declare: -A: invalid option`** — macOS ships bash 3.2, no associative arrays. Rewritten with the detection in inline python3 (the pattern install_skills.sh already uses); dedupe logic verified on a synthetic tree. Not yet re-run by the operator.
- 2026-09-14 — OPERATOR (home node → VPS): first poller cycle with the crypto series ✅ **KXBTC15M/KXETH15M/KXSOL15M are recording** — `markets=246 book_rows=4952` (up from ~5 economic series). But `resolutions=0` and one `resolution poll failed: HTTP Error 400` per series: D-151's `status=finalized` is not a Kalshi status and the merge loop threw away the valid `settled` results with it (D-167). Also `trade_rows=1` with `count_fp` values 0.16/0.26/0.19/0.01 dropped below the 1-contract floor — D-072's question answered by accident: the venue returns fractional counts on these markets.
- 2026-09-14 — OPERATOR (home node): `bash tools/clean_duplicate_skills.sh` ❌ second death, `line 53: unexpected EOF while looking for matching backquote` — bash 3.2 mis-parses a heredoc inside `$(...)`; my `bash -n` runs under bash 5 and could not catch it. Rewritten with the detector in a temp file. Then ✅ **46 duplicate folders removed, 130 → 84 skills.**
- 2026-09-14 — OPERATOR (home node → VPS): second poller cycle, run against `main` which did NOT yet carry the D-167 fix (my error: the block needed a merge I had not made) — `markets=249 book_rows=5763 trade_rows=32249 dropped_unparseable=3389 failures=8`. 400s persist as expected; **new: `KXSOL15M: HTTP Error 429: Too Many Requests`** — the poller had no rate limiting at all (D-168). The crypto series produce ~3 orders of magnitude more trades than the economic ones; storage growth on the 50 GB droplet is now a question to watch.
- 2026-09-15 — OPERATOR (home node): skills commit block ✅ — `claude/vendor-skills-core` pushed (`4edb3e5`, 45 SKILL.md folders, 138 files, all under `.claude/skills/`). Opened as PR #146; CI green on all four checks.
- 2026-09-16 — OPERATOR (home node → VPS): **Block A (T-0002 preflight)** started 01:27Z; the droplet snapshot printed one DeprecationWarning per hour-chunk plus one arcticdb line per write (~thousands of lines) and the operator stopped it as unreadable — it was NOT hung. Root cause: `pd.Timedelta(nanoseconds=1)` builds a generic-unit NumPy timedelta (NumPy 2 deprecation) inside the per-chunk loop, and 1-hour chunking issued ~2,900 queries for three feeds that fit in memory whole. Fixed same day: explicit units, single read for feeds ≤ 2M rows, arcticdb logger quieted, block re-issued with nohup + a log tail. Whether the rsync/preflight half ran is unknown (paste stopped before it).
- 2026-09-16 — OPERATOR (home node): **CRSP universe pull** ✅ `wrote data/d2/universe.csv.gz` — 78,716 listing intervals · 26,010 distinct tickers · 74,912 ended, 3,804 open at end of data · 1945-10-31 → 2024-12-31. **CRSP bars pull** launched with nohup; the shell later reported `[1] + done` — exit status and `data/d2-bars.log` tail not yet pasted.
- 2026-09-16 — OPERATOR (home node): **Kalshi backfill** ❌ `nohup python -m cornucopia.kalshi.backfill --days 30` returned `[2] + exit 1` within seconds — too fast for a 30-day fetch, so an exception rather than failed markets. `data/kalshi-backfill.log` tail not yet pasted; diagnosis waits on it.
- 2026-09-16 — OPERATOR (home node → VPS): **standing units** ✅ bench, reconcile and volsurface timers created and enabled; `systemctl list-timers` shows 7 commonwealth timers (capitol-export, recorder-health, reconcile, qc, warden, bench, volsurface) with next fire times. Bench and reconcile are expected to log a failed run until their inputs exist (D-176).
- 2026-09-16 — OPERATOR decisions: T-0007 grid → **27 cells** (#154 merged); **droplet runner approved** (D-180); **RULES Amendment 7 approved** (D-179).
- 2026-09-16 — OPERATOR (home node): **CRSP bars pull** ✅ `wrote data/d2/bars.csv.gz` — 1,341,434 bars · 500 symbols · 2004-01-02 → 2024-06-28 · 5,157 sessions. T-0007's panel exists.
- 2026-09-16 — OPERATOR (home node): **Kalshi backfill** ❌ root cause found: `No module named cornucopia.kalshi.backfill` — the home node has sat on `claude/vendor-skills-core` since the 2026-09-15 skills commit block (`git checkout -b` there, never switched back), so every `git pull --ff-only` since answered "Already up to date" against a branch with nothing new, and #147–#157's code never reached the laptop. Every home-node block now begins `git checkout main && git pull --ff-only`; Block B commits the registration on main and pushes it as a branch (`git push origin HEAD:refs/heads/t-0002-registered`) so the laptop never leaves main again.
- 2026-09-16 — OPERATOR (home node): **Kalshi backfill, second attempt** (on main this time) ❌ but usefully: `ArcticException: Cannot interpret 'Int64Dtype()' as a data type` on the resolutions write. Real defect (D-181), mine, and latent in the LIVE poller too — the nullable `Int64` of D-165 validates but ArcticDB cannot store it, and no resolution had ever been written successfully (D-167) so nothing exercised it. Fixed to float64 + a lookahead guard over both registries. Re-run after the fix deploys.
- 2026-09-16 — OPERATOR (home node → VPS): **droplet runner setup** ✅ key `~/.ssh/commonwealth-actions` generated and installed as a forced command; host key pasted back and committed as `ops/droplet.known_hosts`. Block was run twice (the second overwrote the key), so `/root/.ssh/authorized_keys` carries one dead entry whose private half no longer exists — harmless, worth pruning on the next droplet visit. `DROPLET_SSH_KEY` secret: pending confirmation.
- 2026-09-16 — INTEGRATOR (first droplet-runner dispatch, `deploy-kalshi`): ❌ `Load key "/home/runner/.ssh/droplet": error in libcrypto` → `Permission denied (publickey)`. The **host key verified** (so `ops/droplet.known_hosts` and the forced-command install are right); the private key did not load, which is what an empty or truncated `DROPLET_SSH_KEY` secret looks like from inside ssh. Workflow now checks the secret before connecting — empty / not-a-key-file / unparseable each say so by name, printing only a line count.
- 2026-09-16→22 — INTEGRATOR (droplet runner, 33 `status` dispatches, runs #2–#33): ❌ every one stopped at the install step's own diagnostic, `DROPLET_SSH_KEY is empty or unset` (exit 65) — the secret was never added. Probe cadence stretched 3 h → 6 h on 2026-09-17; nothing else changed on `main` (`9fa9d19`) in the interval.
- 2026-09-22 — INTEGRATOR (container, not the home node): **Kalshi backfill end to end over a real ArcticDB** ✅ `pip install arcticdb` in the session container, then `cornucopia.kalshi.backfill.main()` with the test suite's fake venue and a real `ArcticWriter` on `lmdb://…/arctic-backfill`: `backfill KXBTC15M: markets=2 resolutions=2 trades=2 candles=3 FAILED_markets=1` (the fake's deliberate 500 on M2), `PITLoader` reads both channels back as `float64` (D-181 holds on the storage path, not only in pandera), and `tools/kalshi_15m_calibration.py --source candles` runs over the store. The operator's third attempt should print `FAILED_markets=0`; no `--force` — attempt two threw before writing anything, so the ledger is empty.
- 2026-09-22 — OPERATOR (home node): **secret** ✅ `DROPLET_SSH_KEY` shows "Last updated: now" in Repository secrets. **Kalshi backfill, third attempt** launched (`[1] 38782`) after the laptop fast-forwarded `ff0130c → 9fa9d19` (12 files, D-181 included); log tail empty at launch, not yet re-read. **Block A** ❌ the droplet half died at `git pull`: `fatal: unable to write loose object file: No space left on device` — **the droplet's disk is full again** (10 days after the resize left 25 GB free), so no poller restart and no fresh snapshot; the droplet preflight tail shows it stuck at `ff0130c` with the audit vars absent (expected there). The home half ran: MLflow OK (global N = 0), `LLMCLIENTS_LIVE_ENABLED` now set, **step-1 audit credentials 2 of 2 present**, tree clean at `9fa9d19`; the Capitol export could not fetch the droplet's `recorder.json` (URLError over the tailnet), so the five blocking preflight lines are the laptop's own stale August view, not a reading of the droplet. Block B must not run. Next: runner `status` + `disk` now that the secret exists; then one cleanup block.
- 2026-09-22 — INTEGRATOR (droplet runner, first connections, runs #34–#39 `status disk recorder-log kalshi-log qc-latest preflight`): ✅ the runner works end to end. Findings: **`/dev/vda1 48G 48G 0 100%`, `data/arctic` = 45G**, everything else under 40 MB. **The disk filled at 2026-09-16 05:43Z** — the Kalshi poller's last complete cycle was 05:41 (`markets=249 book_rows=5640 trade_rows=3973`), the next poll died on `lmdb::runtime_error(mdb_txn_commit: No space left on device)`, and the poller has crash-looped ever since: **`restarts=9276`**, one `starting poller` + one ENOSPC (later `Input/output error`) every ~20 s, no cycle completed in six days, `resolutions=0` throughout. The books of the three 15-minute series at a 2-minute cadence (D-162) are what filled 25 GB in two days — D-168's storage question, answered. **The recorder restarted 2026-09-21 18:07:57Z (`restarts=5`)**, so the 72-hour clock is at best from then; its log shows arcticdb write lines at 06:00Z today, but whether the trades landed is unverifiable: no QC report since `2026-09-16` and no `data/capitol/recorder.json` on the droplet (both writers need disk). The droplet checkout is at `ff0130c` (D-181 not deployed; `git pull` needs space) with an untracked `.env.bak`. Consequence: Block B is off the table until a clean QC report exists; the poller stays OFF until it can record the 15-minute books at T−8 only (D-187, integrator); the quiet probe's `deploy-kalshi` step was cancelled.
