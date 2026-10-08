"""Options Lab research data (D-195, Round 20).

The single import surface for the data this track wires in: Deribit's
options-trade history and its DVOL implied-vol index
(:mod:`options_lab.data.deribit_history`). OptionMetrics IvyDB US lives in
:mod:`districts.d2.optionmetrics` instead — it shares District 2's WRDS
account, licence and holdout boundary (D-142), and ``docs/wrds.md`` already
documents it as Options Lab's US-listed-options research source; nothing
about its wiring changes by living one package over.

Usage pattern for research code (e.g. a notebook or a script sitting beside
``flows/vol_surface_flow.py``, never that module itself — the live daily
refit's behaviour is unchanged by this track):

    from options_lab.data import DeribitHistorySource

    source = DeribitHistorySource.build()  # real transport, sane pacing
    dvol = source.dvol_history("BTC", start, end)          # implied vol level
    trades = source.option_trades("BTC", start, end)        # realized-vol input
    # SPEC §14's "variance risk premium after fees at our size": compare
    # dvol's level against a realized vol computed from `trades["index_price"]`
    # or `districts.d2.optionmetrics`'s underlying_prices, whichever window
    # the study needs — this module supplies the two raw series, not the
    # study itself.
"""
from .deribit_history import (
    CACHE_CAP_BYTES,
    CHANNEL_DVOL,
    CHANNEL_HISTORICAL_VOLATILITY,
    CHANNEL_OPTION_TRADES,
    DEFAULT_CACHE_DIR,
    TRADE_LATENCY,
    CacheCapExceeded,
    DeribitHistoryClient,
    DeribitHistorySource,
    cache_usage_bytes,
    validate,
)

__all__ = [
    "CACHE_CAP_BYTES",
    "CHANNEL_DVOL",
    "CHANNEL_HISTORICAL_VOLATILITY",
    "CHANNEL_OPTION_TRADES",
    "DEFAULT_CACHE_DIR",
    "TRADE_LATENCY",
    "CacheCapExceeded",
    "DeribitHistoryClient",
    "DeribitHistorySource",
    "cache_usage_bytes",
    "validate",
]
