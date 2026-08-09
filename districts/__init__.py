"""Districts — asset-class plugins (SPEC §4).

Each district implements the ``District`` protocol in ``districts.protocol``:
``universe``, ``bars``, ``book``, ``costs``, ``execute``, ``calendar``. This
package currently holds ``districts.d2`` (US equities, paper). Districts D1
(crypto perps, live) and D3 (Kalshi event markets, live) are not implemented
here — this track owns D2 only (docs/parallel-tracks.md).
"""
