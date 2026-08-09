---
paper_section: 9
title: Capacity
status: written-now
---

# 9 · Capacity

## 9.1 Method

A strategy that is real at $10,000 and gone at $1,000,000 is a different finding from
one that scales, and the difference is a cost-model question, not a backtest question.
Capacity here is estimated from the Arena cost surface
`cost(asset, size, urgency, tod) → (bps_expected, bps_std)` (SPEC §6): expected net
edge is recomputed along a size curve, and capacity is the size at which pre-registered
net edge crosses zero under the same cost model every verdict used — the "positive
expected net edge at intended size" condition of RULES §2, extended along the size
axis. Each tribute's manifest carries `capacity_estimate_usd`, filled by the Arena,
never by hand (SPEC §7).

## 9.2 Numbers

Per-tribute capacity estimates appear on the per-tribute pages (appendix) as tributes
are judged, sourced from the same records as every other number in this paper. At
skeleton time there are none, and this section makes no capacity claim. Two standing
caveats will apply to every number that lands here: impact parameters remain
literature-anchored until recalibrated from our own live fills (RULES §3; §8.2), and
live verification exists only at the small scale the capital rules permit (§8.7) — so
capacity figures are model extrapolations, labeled as such.
