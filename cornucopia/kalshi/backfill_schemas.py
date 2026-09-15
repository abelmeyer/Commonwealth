"""The BACKFILL registry: Kalshi history channels, kept apart from the live feeds (D-174).

Three channels, two of them the live channels' twins:

* ``kalshi_trades_hist`` — the same contract as ``kalshi_trades``;
* ``kalshi_resolutions_hist`` — the same contract as ``kalshi_resolutions``;
* ``kalshi_candles`` — 1-minute top-of-book buckets, a channel the poller never
  records because the venue's orderbook endpoint has no past.

Why twins rather than the live channels themselves: on every backfilled row
``known_ts`` is the VENUE's clock (see ``normalize.normalize_candles``), not
our receipt. Writing such rows into the live channels would mix two clocks in
one library and make "how late did we learn this" unanswerable there. And why
a separate registry rather than three more entries in the recorder's:
``cornucopia.recorder.schemas.SCHEMAS`` is what storage, QC and the nightly
audit read as the list of feeds that stream continuously (D-161), and a
backfilled channel would be reported as permanently silent.

Readers pass this registry the way District 2 passes its own:
``PITLoader(store, schemas=BACKFILL_SCHEMAS)``.
"""
from __future__ import annotations

from ..recorder import schemas as S

CHANNEL_KALSHI_TRADES_HIST = "kalshi_trades_hist"
CHANNEL_KALSHI_RESOLUTIONS_HIST = "kalshi_resolutions_hist"
CHANNEL_KALSHI_CANDLES = "kalshi_candles"

BACKFILL_SCHEMAS = {
    CHANNEL_KALSHI_TRADES_HIST: S.KALSHI_TRADES_SCHEMA,
    CHANNEL_KALSHI_RESOLUTIONS_HIST: S.KALSHI_RESOLUTIONS_SCHEMA,
    CHANNEL_KALSHI_CANDLES: S.KALSHI_CANDLES_SCHEMA,
}
