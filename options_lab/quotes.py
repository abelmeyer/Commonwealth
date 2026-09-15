"""Deribit payload -> ``options_lab.vol_surface.SliceQuotes`` (SPEC §14 Phase 8).

Design choices, stated once here rather than scattered across the code:

- **Implied vol source: ``mark_iv``, not a bid/ask mid.** The bulk
  ``get_book_summary_by_currency`` call (chosen in ``options_lab/deribit.py``
  precisely to keep a full refit at four requests total) carries bid/ask
  *price*, not bid/ask *IV* — those only exist on the per-instrument
  ``get_order_book`` call, which would mean one request per strike across a
  currency's whole chain. ``mark_iv`` is Deribit's own vol mark and is what a
  live Deribit vol-surface consumer actually reads.
- **Liquidity filter: drop a quote with no bid or no ask.** ``mark_iv`` can
  still be populated for an illiquid strike with no live two-sided market, and
  an IV with no market behind it is not evidence of where the smile actually
  sits. Every drop is counted and returned per slice (honest-empty doctrine):
  a thin expiry shows up as thin, never silently padded out.
- **Forward: Deribit's own ``underlying_price``.** Each row of the book
  summary carries the forward Deribit itself computed for that instrument's
  expiry (basis-adjusted from the perpetual/index), constant across strikes of
  the same expiry. Used directly — recomputing it from spot and a funding
  assumption would just fight Deribit's own number for no reason. The median
  across an expiry's usable strikes absorbs float jitter without one outlier
  row moving the whole slice's forward the way a mean would.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Optional, Sequence

import numpy as np

from .vol_surface import SliceQuotes

MS_PER_YEAR = 365.0 * 24.0 * 3600.0 * 1000.0

_OPTION_TYPES = ("call", "put")


@dataclass(frozen=True)
class SliceQuoteReport:
    """Per-expiry accounting for one currency's daily refit — the honest-empty
    record of what happened to every instrument Deribit listed, whether or not
    the expiry ended up with a usable ``SliceQuotes``.
    """

    expiry_ms: int
    maturity: float
    n_instruments: int  # instruments get_instruments listed for this expiry
    n_matched: int  # of those, present in the book-summary response too
    n_dropped_no_quote: int  # matched but missing/zero bid or ask
    n_dropped_bad_iv: int  # matched, has a market, but mark_iv/forward unusable
    n_usable: int  # what actually went into SliceQuotes
    forward: Optional[float]
    skipped_reason: Optional[str]  # None exactly when a SliceQuotes was produced


def build_slice_quotes(
    instruments: Sequence["dict[str, Any]"],
    book_summary: Sequence["dict[str, Any]"],
    *,
    now_ms: float,
    min_quotes: int = 5,
) -> "tuple[list[SliceQuotes], list[SliceQuoteReport]]":
    """Join ``get_instruments`` + ``get_book_summary_by_currency`` by
    ``instrument_name``, group by expiry, and build one ``SliceQuotes`` per
    expiry that clears ``min_quotes`` usable strikes.

    An expiry that does not clear the bar is reported, not silently dropped:
    the caller sees exactly why (too few instruments, no market, expired) via
    the returned ``SliceQuoteReport``. ``min_quotes`` defaults to 5 because
    raw SVI has five parameters and ``SliceQuotes`` itself refuses fewer.
    """
    book_by_name = {
        row["instrument_name"]: row
        for row in book_summary
        if isinstance(row, dict) and row.get("instrument_name")
    }

    by_expiry: "dict[int, list[dict[str, Any]]]" = defaultdict(list)
    for inst in instruments:
        if not isinstance(inst, dict):
            continue
        name = inst.get("instrument_name")
        expiry = inst.get("expiration_timestamp")
        strike = inst.get("strike")
        option_type = inst.get("option_type")
        if not name or expiry is None or strike is None or option_type not in _OPTION_TYPES:
            continue
        by_expiry[int(expiry)].append(inst)

    quotes_out: "list[SliceQuotes]" = []
    reports: "list[SliceQuoteReport]" = []

    for expiry_ms in sorted(by_expiry):
        insts = by_expiry[expiry_ms]
        maturity = (expiry_ms - now_ms) / MS_PER_YEAR

        n_matched = 0
        n_dropped_no_quote = 0
        n_dropped_bad_iv = 0
        strikes: "list[float]" = []
        vols: "list[float]" = []
        forwards: "list[float]" = []

        for inst in insts:
            row = book_by_name.get(inst["instrument_name"])
            if row is None:
                continue
            n_matched += 1

            bid = row.get("bid_price")
            ask = row.get("ask_price")
            if not bid or not ask or bid <= 0 or ask <= 0:
                n_dropped_no_quote += 1
                continue

            mark_iv = row.get("mark_iv")
            underlying = row.get("underlying_price")
            if mark_iv is None or mark_iv <= 0 or not underlying or underlying <= 0:
                n_dropped_bad_iv += 1
                continue

            strikes.append(float(inst["strike"]))
            vols.append(float(mark_iv) / 100.0)  # mark_iv is quoted as a percentage
            forwards.append(float(underlying))

        n_usable = len(strikes)

        if maturity <= 0.0:
            reports.append(SliceQuoteReport(
                expiry_ms=expiry_ms, maturity=maturity, n_instruments=len(insts),
                n_matched=n_matched, n_dropped_no_quote=n_dropped_no_quote,
                n_dropped_bad_iv=n_dropped_bad_iv, n_usable=n_usable, forward=None,
                skipped_reason=f"expiry {expiry_ms} is not in the future as of now_ms={now_ms}",
            ))
            continue

        if n_usable < min_quotes:
            reports.append(SliceQuoteReport(
                expiry_ms=expiry_ms, maturity=maturity, n_instruments=len(insts),
                n_matched=n_matched, n_dropped_no_quote=n_dropped_no_quote,
                n_dropped_bad_iv=n_dropped_bad_iv, n_usable=n_usable, forward=None,
                skipped_reason=f"only {n_usable} usable quotes, need >= {min_quotes}",
            ))
            continue

        forward = float(np.median(forwards))
        quotes_out.append(SliceQuotes(
            maturity=maturity, forward=forward,
            strikes=np.array(strikes, dtype=float),
            implied_vols=np.array(vols, dtype=float),
        ))
        reports.append(SliceQuoteReport(
            expiry_ms=expiry_ms, maturity=maturity, n_instruments=len(insts),
            n_matched=n_matched, n_dropped_no_quote=n_dropped_no_quote,
            n_dropped_bad_iv=n_dropped_bad_iv, n_usable=n_usable, forward=forward,
            skipped_reason=None,
        ))

    return quotes_out, reports
