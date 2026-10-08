#!/usr/bin/env python3
"""Run the QC + recorder-health loops (SPEC §5 nightly QC; §16 loops 1–2).

Usage:
    python run_qc.py           # serve both loops under Prefect (blocks)
    python run_qc.py --once    # one QC pass now: report + exit code, no Prefect

--once is the self-test (same role as run_kalshi_poller.py --once): run it on
the home node after the recorder has been up for a while to see the gap/schema/
row-count audit over the last 24h. Exit code 0 iff the audit found nothing.
The nightly report lands in data/qc/YYYY-MM-DD.md either way.

Serving needs ``pip install -r requirements-services.txt``; --once runs with
the recording node's existing deps (it reads ArcticDB, so requirements.txt).
"""
from __future__ import annotations

import logging
import sys

from cornucopia.qc.config import QCConfig
from cornucopia.qc.flows import run_once, serve_flows
from cornucopia.tape.select import describe


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = QCConfig()
    logging.getLogger("qc").info(
        "qc node store=%s window=%sh report_dir=%s",
        describe(config.arctic_uri), config.window_hours, config.report_dir,
    )

    if "--once" in sys.argv[1:]:
        report = run_once(config)
        print(f"\n--once result: {report.summary()}")
        for venue, channel, symbol in report.missing:
            print(f"  MISSING {venue} {channel} {symbol}")
        for feed in report.feeds:
            if not feed.ok:
                problems = []
                if feed.gaps:
                    problems.append(f"{len(feed.gaps)} gap(s)")
                if not feed.schema_ok:
                    problems.append(f"schema: {feed.schema_error}")
                print(f"  FINDING {feed.venue} {feed.channel} {feed.symbol}: {', '.join(problems)}")
        return 0 if report.ok else 1

    serve_flows(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
