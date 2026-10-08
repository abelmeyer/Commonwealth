#!/usr/bin/env python3
"""Entrypoint for the D1 crypto-perp recorder (home node).

Usage:
    python run_recorder.py

Configuration is read from the environment / ``.env`` (see ``.env.example``) and
the versioned symbol universe in ``config/d1_universe.yaml``. This process runs
continuously and blocks; run it under a supervisor (systemd / Prefect) on the
home node and, once provisioned, the VPS node. Every day it is not running is
unrecoverable L2 data (SPEC §5, D-011).
"""
from __future__ import annotations

import logging

from cornucopia.recorder.config import RecorderConfig
from cornucopia.recorder.feed import RecorderEngine
from cornucopia.tape.select import describe


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = RecorderConfig()
    logging.getLogger("recorder").info(
        "starting recorder node=%s store=%s universe=%s",
        config.node_id,
        describe(config.arctic_uri),
        config.universe_path,
    )
    RecorderEngine(config).run()


if __name__ == "__main__":
    main()
