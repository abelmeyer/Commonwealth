"""One-shot: the 72h QC audit over the completed Phase 0 clock window (D-101).

Anchored at the clock end so the window is exactly 2026-08-09 04:54:47 ->
2026-08-12 04:54:47 UTC. Run with `python -u` under nohup so it survives the
SSH session and streams its log. Prints AUDIT-COMPLETE as its last line.
"""
import pandas as pd
from cornucopia.qc.config import QCConfig
from cornucopia.qc.flows import run_once

config = QCConfig(window_hours=72.0)
anchor = pd.Timestamp("2026-08-12T04:54:47Z")
print("starting: window", anchor - pd.Timedelta(hours=72), "->", anchor, flush=True)
report = run_once(config, now=anchor)
print()
print("SUMMARY:", report.summary())
for venue, channel, symbol in report.missing:
    print("  MISSING", venue, channel, symbol)
for feed in report.feeds:
    status = "OK" if feed.ok else "FINDING"
    print(f"  {status} {feed.venue} {feed.channel} {feed.symbol}: rows={feed.row_count} gaps={len(feed.gaps)} schema_ok={feed.schema_ok}")
    for g in feed.gaps[:5]:
        print("      gap:", g)
print("AUDIT-COMPLETE")
