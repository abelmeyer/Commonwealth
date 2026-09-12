"""District 3 — Kalshi event markets (SPEC §4). The Arena's door into D3.

D3 is the **primary live district** (D-143), and until this package existed
nothing could read its recorded tape: the poller wrote `kalshi_book`,
`kalshi_trades` and (D-151) `kalshi_resolutions` into the store, and no
district exposed them. A hypothesis on the slate — H8 event-market
calibration edges, H12 binary-market making — could be registered but not
run.

What is here, and deliberately what is not:

* ``D3Universe`` — the tracked series from ``config/d3_universe.yaml`` and the
  markets actually recorded under them. Membership is **observed**, not
  declared: unlike D2's equities, nobody publishes a point-in-time list of
  Kalshi markets, so the universe at ``asof`` is "the markets we had seen a
  row for by then", read from the store through the PIT loader. That is the
  honest construction — it can never contain a market we had not yet
  discovered, which is exactly the survivorship trap in a venue that mints
  and retires contracts continuously.
* ``D3District`` — the SPEC §4 protocol over those three channels.
* **No execution.** `PaperExecutionAdapter` refuses, like D2's. D3 being the
  first district to go live does not change what an agent may do: the live
  flag, the key and the risk limits are human acts (CLAUDE.md).
"""
from .district import D3District
from .universe import D3Universe

__all__ = ["D3District", "D3Universe"]
