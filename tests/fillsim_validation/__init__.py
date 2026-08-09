"""Track AY — validation of the taker fill simulator against recorded trades.

This package MEASURES ``costs.taker.simulate_taker_fill`` (fed by
``costs.book.book_state``) against held-out real fills in ``fixtures/real/``.
It owns nothing outside itself and edits nothing it validates: a validator that
can tune its subject proves nothing.
"""
