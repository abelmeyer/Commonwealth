"""Reading recorded data for one tribute — through the holdout, never past it.

This is the only place the funnel touches a data store, and it touches it
through exactly one object: ``cornucopia.loaders.pit.PITLoader.for_tribute``.
That constructor reads the tribute's crystallized ``holdout_snapshot`` out of
its manifest frontmatter and clamps every subsequent read to it (D-120), so a
sweep assembled here **physically cannot** be handed a frame containing
holdout-dated rows. There is no other loader constructor in this module, no
``holdout=None`` path, and no branch that falls back to an unclamped
``PITLoader(store)`` — an unregistered manifest is a refusal, not a
degradation (RULES §1).

Two consequences worth stating in advance, because both look like bugs the
first time an operator meets them:

* **A manifest with no snapshot cannot be run at all.** ``boundary_from_manifest``
  raises ``holdout.HoldoutReachError`` and this module lets it out unchanged.
  Register the tribute first; registration is what crystallizes the dates.
* **An explicit ``--data-end`` past the boundary is refused, not clamped.** A
  silent clamp would teach an operator that asking for holdout data is fine.
  The *default* end IS the boundary, which is a different thing: asking for
  "everything readable" is not asking for the holdout.

On leaks. The loader's two-timestamp guard is set to ``warn`` here rather
than ``raise``, and that is deliberate: :mod:`funnel.integrity` is the
funnel's data door and the thing that maps a confirmed ``known_ts <
event_ts`` violation onto a SPEC §9 destination with a filed record. A loader
that raised would replace that recorded verdict with a stack trace. The
holdout check is *not* softened — it is unconditional and it raises.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.loaders.pit import PITLoader
from cornucopia.recorder import schemas as S
from holdout import HoldoutBoundary, boundary_from_manifest

#: Lower bound for "read everything we have". Matches
#: ``cornucopia.loaders.universe``'s own wide-open bound; ``pd.Timestamp.min``
#: overflows ArcticDB's date-range arithmetic.
BEGINNING_OF_TIME = pd.Timestamp("1970-01-01", tz="UTC")

#: The largest share of the sample a single label may span before purged CV
#: stops being meaningful. Not a tuning knob: at 10% a five-fold purged CV is
#: already purging roughly a fold's worth around every boundary, and past that
#: the "test" rows are whatever survived, which is not the pre-registered test.
MAX_LABEL_SHARE = 0.10

#: How ``horizon:`` values in a SPEC §7 manifest are spelled.
_HORIZON_UNITS = {
    "s": "s",
    "m": "min",
    "h": "h",
    "d": "D",
    "w": "W",
}


class DataUnavailable(RuntimeError):
    """The declared data for this tribute is not in the store.

    A missing feed is not an empty backtest — it is a universe the run cannot
    honestly claim to have traded, so it stops here rather than quietly
    judging a strategy on two of its three declared symbols.
    """


def parse_horizon(horizon: str) -> pd.Timedelta:
    """``"5m"`` -> 5 minutes. The SPEC §7 ``horizon`` field, as a duration."""
    text = str(horizon).strip().lower()
    if not text or not text[-1].isalpha() or text[-1] not in _HORIZON_UNITS:
        raise ValueError(
            f"horizon {horizon!r} is not a duration this funnel can read; expected "
            f"a number followed by one of {sorted(_HORIZON_UNITS)} (e.g. '5m', '8h')"
        )
    return pd.Timedelta(f"{text[:-1]}{_HORIZON_UNITS[text[-1]]}")


@dataclass(frozen=True)
class ReadWindow:
    """The ``known_ts`` interval this run may read, and why it ends there."""

    start: pd.Timestamp
    end: pd.Timestamp
    boundary: HoldoutBoundary
    end_source: str  # "holdout boundary" | "operator (--data-end)"

    def describe(self) -> List[str]:
        lines = [
            f"window start      : {self.start}",
            f"window end        : {self.end}   [{self.end_source}]",
            f"holdout district  : {self.boundary.district}",
            f"registered at     : {self.boundary.registered_at}",
        ]
        if self.boundary.forward_boundary is not None:
            lines.append(
                "forward holdout   : everything recorded after "
                f"{self.boundary.forward_boundary} is locked and unreadable"
            )
        for locked_start, locked_end in self.boundary.locked_intervals:
            lines.append(f"locked window     : {locked_start} .. {locked_end}")
        return lines


def readable_window(
    frontmatter: Mapping[str, Any],
    *,
    start: Optional[Any] = None,
    end: Optional[Any] = None,
) -> ReadWindow:
    """The window this tribute may read, clamped by its crystallized holdout.

    Raises ``holdout.HoldoutReachError`` when the manifest carries no
    snapshot (register first) and when an explicitly requested window would
    touch locked data.
    """
    boundary = boundary_from_manifest(frontmatter)

    resolved_start = BEGINNING_OF_TIME if start is None else _utc("--data-start", start)
    if end is not None:
        resolved_end = _utc("--data-end", end)
        end_source = "operator (--data-end)"
    elif boundary.forward_boundary is not None:
        resolved_end = boundary.forward_boundary
        end_source = "holdout boundary (everything readable)"
    else:
        raise ValueError(
            f"tribute {frontmatter.get('id')} is district {boundary.district}, whose "
            "holdout is a locked interval rather than a forward boundary, so there is "
            "no 'everything readable' end date to default to. Pass --data-end "
            "explicitly; it will still be checked against the locked interval(s) "
            f"{[(str(a), str(b)) for a, b in boundary.locked_intervals]}."
        )

    # Checked here as well as inside the loader. The loader's check is the one
    # that matters (it guards every read); this one exists so the refusal
    # arrives while the operator is still reading the plan, naming the flag
    # they passed, instead of several seconds into a load.
    boundary.check(resolved_start, resolved_end)
    return ReadWindow(
        start=resolved_start, end=resolved_end, boundary=boundary, end_source=end_source
    )


def _utc(name: str, value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


@dataclass(frozen=True)
class LoadedData:
    """Frames for the sweep, plus everything the plan needs to describe them."""

    frames: Mapping[str, pd.DataFrame]
    window: ReadWindow
    loader: PITLoader
    #: (channel, venue, symbol) -> rows returned.
    rows: Mapping[Tuple[str, str, str], int]
    #: The merged ``known_ts`` sequence the Arena will replay, one entry per row.
    known_ts: pd.DatetimeIndex = field(repr=False)
    reference_prices: Mapping[str, float] = field(default_factory=dict)

    @property
    def n_events(self) -> int:
        return int(len(self.known_ts))

    def median_spacing(self) -> Optional[pd.Timedelta]:
        """Median gap between consecutive events on the shared clock."""
        if len(self.known_ts) < 2:
            return None
        deltas = pd.Series(self.known_ts).diff().dropna()
        deltas = deltas[deltas > pd.Timedelta(0)]
        if deltas.empty:
            return None
        return deltas.median()

    def busiest_window(self, span: pd.Timedelta) -> int:
        """The most rows any ``span``-long stretch of this tape contains."""
        if not len(self.known_ts):
            return 0
        # Sorted defensively: a rolling time window refuses a non-monotonic
        # index, and "the busiest window" is a property of the tape, not of
        # the order someone handed the timestamps over in.
        counts = pd.Series(1, index=self.known_ts.sort_values()).rolling(span).sum()
        return int(counts.max())

    def horizon_in_bars(self, horizon: str) -> Tuple[Optional[int], str]:
        """The SPEC §7 horizon expressed in event-clock bars, with its reasoning.

        SPEC §8 step 2's purge and embargo are measured in ROWS of the returns
        matrix, and that matrix sits on the Arena's event clock — which is
        wildly irregular, because a venue prints when it prints. So a
        wall-clock horizon has to be converted, and the conversion is a
        judgment with a direction of failure: **under-purging leaks and
        over-purging only costs data**, so this uses the number of rows in the
        BUSIEST window of the label's length rather than a typical one. On our
        recorded Kraken trade tape that is roughly four times the median-gap
        answer, which is the margin the purge is supposed to have.

        A horizon that swallows a large share of the sample cannot be purged
        against at all — five folds of anything would be purged away — so
        rather than quietly shortening the purge, the horizon comes back
        ``None``, SPEC §8 step 2 reports NOT_RUN, and the verdict keeps it on
        the graduation-blocker list where an operator will see it.
        """
        if len(self.known_ts) < 2:
            return None, (
                "fewer than two events on the shared clock, so no label horizon can "
                "be expressed in bars; purged CV will report NOT_RUN"
            )
        span = parse_horizon(horizon)
        bars = max(1, self.busiest_window(span))
        share = bars / float(len(self.known_ts))
        if share >= MAX_LABEL_SHARE:
            return None, (
                f"{horizon} ({span}) covers up to {bars:,} of this run's "
                f"{len(self.known_ts):,} rows — {share:.0%} of the whole sample. "
                "Purging that much around every test fold would leave nothing to "
                "test on, so SPEC §8 step 2 is reported NOT_RUN rather than run with "
                "a purge too short to be honest. This is a real limit of the tape, "
                "not a setting: either the window is too short for a "
                f"{horizon} label, or the event clock carries channels the signal "
                "does not read (full-depth L2 outnumbers trade prints by ~100x)."
            )
        return bars, (
            f"{horizon} = {span} of wall clock. The busiest {horizon} stretch of this "
            f"tape holds {bars:,} rows, so the label is purged and embargoed by that "
            f"many bars — {share:.1%} of the sample, and deliberately the conservative "
            "end of the estimate, because a purge that is too short leaks and a purge "
            "that is too long only costs data."
        )


def resolve_feeds(
    store: Any,
    channel: str,
    symbols: Sequence[str],
    *,
    venue: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """The ``(venue, symbol)`` feeds in ``store`` for the declared symbols.

    The venue string is taken from the store rather than from configuration:
    the recorder writes what the venue calls itself (``KRAKEN``), the universe
    YAML writes what the operator calls it (``kraken``), and hard-coding
    either here would produce an empty read that looks like a quiet market.

    Every declared symbol must be present. A universe declared as three
    symbols and traded as two is a survivorship claim nobody made.
    """
    available = {(v, s) for v, s in store.list_feeds(channel)}
    if venue is not None:
        available = {(v, s) for v, s in available if v.lower() == venue.lower()}
    feeds: List[Tuple[str, str]] = []
    missing: List[str] = []
    for symbol in symbols:
        matches = sorted(pair for pair in available if pair[1] == symbol)
        if not matches:
            missing.append(symbol)
            continue
        feeds.extend(matches)
    if missing:
        # Lists are capped: a District 2 universe is hundreds of names, and an
        # error that prints all of them three times over is not a message.
        raise DataUnavailable(
            f"channel {channel!r} has no recorded data for {_preview(missing)} — the "
            f"manifest declares the universe {_preview(list(symbols))} and this run "
            f"would have traded only {_preview([s for _, s in feeds])}. Feeds present: "
            f"{_preview(sorted(available)) if available else 'none'}."
        )
    return feeds


def _preview(items: Sequence[Any], limit: int = 10) -> str:
    if len(items) <= limit:
        return str(list(items))
    return f"{list(items[:limit])} (+{len(items) - limit:,} more; {len(items):,} in all)"


def load_for_tribute(
    store: Any,
    frontmatter: Mapping[str, Any],
    *,
    channels: Sequence[str],
    symbols: Sequence[str],
    window: ReadWindow,
    venue: Optional[str] = None,
    signal_channels: Sequence[str] = (),
    schemas: Optional[Mapping[str, Any]] = None,
) -> LoadedData:
    """Load every declared feed through a holdout-clamped point-in-time loader.

    The loader is built with :meth:`PITLoader.for_tribute`, which is the only
    constructor in ``cornucopia`` that knows about a tribute's holdout. Every
    ``load`` below therefore checks the requested window against the
    crystallized boundary *before* the store is touched.

    ``schemas`` is the registry the loader validates channels against:
    ``None`` is the recorder's, which every streamed channel lives in. District
    2's daily bars deliberately do not (D-161 — registering a once-pulled
    panel as a recorder channel would make the nightly audit report it as a
    feed gone permanently silent), so a D2 binding names its own registry and
    it is threaded through here. Nothing else about the load changes: the
    column names are shared, so the holdout clamp and the two-timestamp guard
    are the same code over either registry.
    """
    loader = PITLoader.for_tribute(store, frontmatter, on_leak="warn", schemas=schemas)
    if loader.holdout is None:  # pragma: no cover - for_tribute cannot return this
        raise RuntimeError(
            "PITLoader.for_tribute returned an unclamped loader; refusing to read "
            "anything for a tribute without an enforced holdout boundary (RULES §1)"
        )

    frames: Dict[str, pd.DataFrame] = {}
    rows: Dict[Tuple[str, str, str], int] = {}
    reference_prices: Dict[str, float] = {}

    for channel in channels:
        per_feed: List[pd.DataFrame] = []
        for feed_venue, symbol in resolve_feeds(store, channel, symbols, venue=venue):
            df = loader.load(channel, feed_venue, symbol, window.start, window.end)
            rows[(channel, feed_venue, symbol)] = int(len(df))
            if len(df):
                per_feed.append(df)
                if channel == S.CHANNEL_TRADES:
                    reference_prices[symbol] = float(df[S.PRICE].median())
                elif S.PRICE not in df.columns and "close" in df.columns:
                    # A bar channel (District 2 daily bars, districts.d2.schemas.CLOSE)
                    # has no prints; the median close is what the cost model
                    # sizes impact against (RULES §3 D2).
                    reference_prices[symbol] = float(df["close"].median())
                elif S.PRICE_CLOSE in df.columns:
                    # District 3's backfilled candles (kalshi_candles, D-174) have
                    # no prints either; the median last-trade close is descriptive
                    # only here (Amendment 7's fill model prices entries from the
                    # bid/ask closes directly, not this median).
                    prices = df[S.PRICE_CLOSE].dropna()
                    if len(prices):
                        reference_prices[symbol] = float(prices.median())
        if per_feed:
            frames[channel] = pd.concat(per_feed, ignore_index=True)

    for channel in signal_channels:
        if int(sum(n for (c, _, _), n in rows.items() if c == channel)) == 0:
            raise DataUnavailable(
                f"no rows of {channel!r} — the channel this tribute's signal is "
                f"computed from — exist in {window.start} .. {window.end}. There is "
                "nothing to judge. Check the recorder covered this window before the "
                "tribute's holdout boundary closed it."
            )

    stamps = [df[S.KNOWN_TS] for df in frames.values() if len(df)]
    known = (
        pd.DatetimeIndex(pd.concat(stamps).sort_values().to_numpy())
        if stamps
        else pd.DatetimeIndex([], tz="UTC")
    )
    return LoadedData(
        frames=frames,
        window=window,
        loader=loader,
        rows=rows,
        known_ts=known,
        reference_prices=reference_prices,
    )


__all__ = [
    "BEGINNING_OF_TIME",
    "MAX_LABEL_SHARE",
    "DataUnavailable",
    "LoadedData",
    "ReadWindow",
    "load_for_tribute",
    "parse_horizon",
    "readable_window",
    "resolve_feeds",
]
