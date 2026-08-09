"""Pure QC logic: offline gap scan, schema audit, row counts (SPEC §5).

Everything here takes an injected *reader* and explicit clock/window arguments
so it is deterministic under test. The reader contract (duck-typed, implemented
for real by ``arctic_reader.ArcticReader``):

* ``list_feeds(channel) -> list[(venue, symbol)]`` — feeds with any stored data.
* ``read_window(channel, venue, symbol, start, end) -> DataFrame | None`` —
  rows whose ``known_ts`` falls in [start, end]; None if the feed is absent.
* ``last_known_ts(channel, venue, symbol) -> Timestamp | None`` — newest row.

D1 expectations come from the versioned universe file: every configured
(venue, channel, symbol) must have data — an expected feed with no rows in the
window is MISSING, the loudest failure. D3 (Kalshi) market tickers are
discovered dynamically by the poller, so kalshi channels are audited
observed-only: whatever was recorded must be schema-clean and gap-free at poll
cadence, but the absence of a specific market is not a finding.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional, Tuple

import numpy as np
import pandas as pd

from ..recorder import schemas as S
from ..recorder.feed import _CHANNEL_MAP

# universe channel key (cryptofeed naming) -> stored channel name. Reuses the
# recorder's own map so a channel added there is immediately QC-covered.
_UNIVERSE_CHANNELS = {key: value[0] for key, value in _CHANNEL_MAP.items()}

# Channels whose feed population is dynamic (no per-symbol expectations).
_OBSERVED_ONLY_CHANNELS = (S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES)

FeedId = Tuple[str, str, str]  # (venue, channel, symbol)

log = logging.getLogger("qc")


@dataclass(frozen=True)
class Gap:
    start: pd.Timestamp
    end: pd.Timestamp
    # Where the silence sits relative to the audit window (D-103). "interior"
    # is a real dropout by construction. "leading"/"trailing" touch the window
    # edge, where the honest question is not "was there silence" but "did the
    # feed exist on the other side of it" — a window opening before a feed's
    # first-ever row is an artifact of the window, not of the feed, and two
    # restart-straddling audits (D-099, D-101) failed on exactly that.
    kind: str = "interior"

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass
class FeedQC:
    venue: str
    channel: str
    symbol: str
    rows: int
    gaps: List[Gap] = field(default_factory=list)
    schema_ok: bool = True
    schema_error: Optional[str] = None
    # Verdict inputs for edge gaps (D-103). ``expected`` mirrors the audit's
    # own split: expected feeds (the D1 universe) must be alive, so a trailing
    # silence is an alarm; observed-only feeds (D3 contracts) legitimately end
    # at resolution, so theirs is a note. ``existed_before_window`` is None when
    # the reader cannot say — and None counts as a finding, because an audit
    # that excuses what it cannot verify is not fail-closed.
    expected: bool = True
    existed_before_window: Optional[bool] = None

    def _counts(self, gap: Gap) -> bool:
        if gap.kind == "interior":
            return True
        if gap.kind == "leading":
            return self.existed_before_window is not False
        return self.expected  # trailing

    @property
    def findings(self) -> List[Gap]:
        return [g for g in self.gaps if self._counts(g)]

    @property
    def edge_notes(self) -> List[Gap]:
        return [g for g in self.gaps if not self._counts(g)]

    @property
    def ok(self) -> bool:
        return self.schema_ok and not self.findings


@dataclass
class QCReport:
    window_start: pd.Timestamp
    window_end: pd.Timestamp
    feeds: List[FeedQC] = field(default_factory=list)
    missing: List[FeedId] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and all(f.ok for f in self.feeds)

    def summary(self) -> str:
        bad = [f for f in self.feeds if not f.ok]
        status = "OK" if self.ok else "FAIL"
        return (
            f"QC {status}: {len(self.feeds)} feeds audited, "
            f"{len(self.missing)} missing, {len(bad)} with findings "
            f"({self.window_start:%Y-%m-%d %H:%M} → {self.window_end:%Y-%m-%d %H:%M} UTC)"
        )

    def to_markdown(self) -> str:
        lines = [
            f"# QC report — {self.window_end:%Y-%m-%d}",
            "",
            f"Window: {self.window_start} → {self.window_end}",
            f"Result: **{'OK' if self.ok else 'FAIL'}**",
            "",
        ]
        if self.missing:
            lines.append("## MISSING expected feeds (no rows in window)")
            for venue, channel, symbol in self.missing:
                lines.append(f"- {venue} {channel} {symbol}")
            lines.append("")
        lines.append("## Feeds")
        lines.append("")
        lines.append("| venue | channel | symbol | rows | gaps | schema |")
        lines.append("|---|---|---|---:|---:|---|")
        for f in self.feeds:
            schema = "ok" if f.schema_ok else "BREACH"
            lines.append(
                f"| {f.venue} | {f.channel} | {f.symbol} | {f.rows} | {len(f.findings)} | {schema} |"
            )
        gapped = [f for f in self.feeds if f.findings]
        if gapped:
            lines.append("")
            lines.append("## Gap detail")
            for f in gapped:
                for g in f.findings:
                    lines.append(f"- {f.venue} {f.channel} {f.symbol}: {g.start} → {g.end} ({g.seconds:.0f}s, {g.kind})")
        noted = [f for f in self.feeds if f.edge_notes]
        if noted:
            lines.append("")
            lines.append("## Edge notes (informational, not findings — D-103)")
            lines.append("Window edges where the feed verifiably did not exist yet")
            lines.append("(leading) or legitimately ended (trailing, observed-only feeds).")
            for f in noted:
                for g in f.edge_notes:
                    lines.append(f"- {f.venue} {f.channel} {f.symbol}: {g.start} → {g.end} ({g.seconds:.0f}s, {g.kind})")
        breached = [f for f in self.feeds if not f.schema_ok]
        if breached:
            lines.append("")
            lines.append("## Schema breaches")
            for f in breached:
                lines.append(f"- {f.venue} {f.channel} {f.symbol}: {f.schema_error}")
        lines.append("")
        return "\n".join(lines)


def expected_d1_feeds(universe: Mapping[str, Any]) -> List[FeedId]:
    """Expand the versioned D1 universe into expected (venue, channel, symbol)."""
    expected: List[FeedId] = []
    for venue, cfg in universe["venues"].items():
        channel_keys = cfg.get("channels", list(_UNIVERSE_CHANNELS))
        for key in channel_keys:
            channel = _UNIVERSE_CHANNELS.get(key)
            if channel is None:
                raise ValueError(f"unknown channel key {key!r} for venue {venue!r} in universe file")
            for symbol in cfg["symbols"]:
                expected.append((venue, channel, symbol))
    return expected


def find_gaps(
    known_ts: pd.Series,
    tolerance_seconds: float,
    window_start: pd.Timestamp,
    window_end: pd.Timestamp,
) -> List[Gap]:
    """Silences longer than tolerance, including the window's leading and
    trailing edges — a feed that stopped an hour before window_end is a gap
    even though its consecutive rows are dense."""
    tolerance = pd.Timedelta(seconds=tolerance_seconds)
    if known_ts.empty:
        return [Gap(window_start, window_end, kind="leading")]
    ts = known_ts.sort_values().reset_index(drop=True)
    gaps: List[Gap] = []
    if ts.iloc[0] - window_start > tolerance:
        gaps.append(Gap(window_start, ts.iloc[0], kind="leading"))
    gaps.extend(_interior_gaps(ts, tolerance))
    if window_end - ts.iloc[len(ts) - 1] > tolerance:
        gaps.append(Gap(ts.iloc[len(ts) - 1], window_end, kind="trailing"))
    return gaps


def _interior_gaps(ts: pd.Series, tolerance: pd.Timedelta) -> List[Gap]:
    """Silences between consecutive rows, found without a per-row Python loop.

    This scans EVERY recorded timestamp in the window — 24h of depth-10 L2 is
    millions of rows — so the work per row has to be numpy, not interpreter.
    The original `for i in range(1, len(ts))` was fine against test fixtures
    and would have made the audit take longer than the recording on a 1-vCPU
    droplet. Cost is now O(rows) vectorized + O(gaps) in Python, and gaps are
    rare by construction.
    """
    if len(ts) < 2:
        return []
    # int64 nanoseconds: a tz-aware Series' .to_numpy() yields an OBJECT array
    # of Timestamps, which would put the comparison back in the interpreter —
    # the same pattern cornucopia/loaders/features.py uses for the same reason.
    values = ts.to_numpy(dtype="datetime64[ns]").astype("int64")
    breaks = np.flatnonzero(np.diff(values) > tolerance.value)
    return [Gap(ts.iloc[i], ts.iloc[i + 1]) for i in breaks]


class GapScanner:
    """Streaming equivalent of :func:`find_gaps` (D-071).

    ``find_gaps`` needs the window's timestamps all at once; this consumes them
    slice by slice and holds only the previous slice's LAST timestamp, so peak
    memory is one slice rather than one window. Feeding every timestamp through
    this in order produces exactly the list ``find_gaps`` would have returned
    over their concatenation — pinned by an equivalence test over randomized
    chunk boundaries, because a gap detector that changes its answer with the
    chunk size would silently rewrite the 72h acceptance evidence.
    """

    def __init__(self, tolerance_seconds: float, window_start: pd.Timestamp,
                 window_end: pd.Timestamp) -> None:
        self.tolerance = pd.Timedelta(seconds=tolerance_seconds)
        self.window_start = window_start
        self.window_end = window_end
        self.gaps: List[Gap] = []
        self._last: Optional[pd.Timestamp] = None

    def feed(self, known_ts: pd.Series) -> None:
        if known_ts is None or known_ts.empty:
            return
        ts = known_ts.sort_values().reset_index(drop=True)
        # Leading edge for the first slice; otherwise bridge from the previous
        # slice's last row, which is the boundary a per-slice find_gaps misses.
        first = ts.iloc[0]
        prior = self.window_start if self._last is None else self._last
        if first - prior > self.tolerance:
            kind = "leading" if self._last is None else "interior"
            self.gaps.append(Gap(prior, first, kind=kind))
        self.gaps.extend(_interior_gaps(ts, self.tolerance))
        self._last = ts.iloc[len(ts) - 1]

    @property
    def saw_rows(self) -> bool:
        return self._last is not None

    def finish(self) -> List[Gap]:
        if self._last is None:
            return [Gap(self.window_start, self.window_end, kind="leading")]
        if self.window_end - self._last > self.tolerance:
            self.gaps.append(Gap(self._last, self.window_end, kind="trailing"))
        return self.gaps


def _slices(start: pd.Timestamp, end: pd.Timestamp, chunk: pd.Timedelta):
    """Consecutive half-open-ish slices covering [start, end].

    Bounds overlap by design at the edges (ArcticDB's ``date_range`` is
    inclusive on both ends), so a row landing exactly on a boundary can appear
    in two slices. That is harmless for gap detection and row counting is
    corrected by de-duplicating on the boundary timestamp below.
    """
    cursor = start
    while cursor < end:
        stop = min(cursor + chunk, end)
        yield cursor, stop
        cursor = stop


def _audit_feed(
    reader: Any,
    venue: str,
    channel: str,
    symbol: str,
    tolerance_seconds: float,
    window_start: pd.Timestamp,
    window_end: pd.Timestamp,
    chunk: Optional[pd.Timedelta] = None,
    chunk_threshold_rows: int = 250_000,
    expected: bool = True,
) -> Optional[FeedQC]:
    """Audit one feed, slicing the window only when the feed is large enough to need it.

    Reading the whole window at once OOM-killed the first real VPS run
    (D-071); peak memory here is one slice, so the audit runs on the same
    small node that does the recording.
    """
    chunk = chunk or pd.Timedelta(minutes=30)

    # Slice only feeds big enough to need it (D-075). Chunking exists to bound
    # MEMORY; applied to a small feed it only multiplies I/O. The D3 store holds
    # ~700 Kalshi markets of a few hundred rows each, so slicing everything
    # turned one audit into ~100k windowed reads and the run never finished.
    rows_total = None
    counter = getattr(reader, "row_count", None)
    if callable(counter):
        try:
            rows_total = counter(channel, venue, symbol)
        except Exception:  # noqa: BLE001 - unknown size means "assume large"
            rows_total = None
    if rows_total is not None and rows_total <= chunk_threshold_rows:
        chunk = window_end - window_start + pd.Timedelta(seconds=1)  # one slice

    scanner = GapScanner(tolerance_seconds, window_start, window_end)
    feed = FeedQC(venue=venue, channel=channel, symbol=symbol, rows=0,
                  expected=expected)
    # D-103: a leading-edge silence is only a finding if the feed existed
    # before the window. One head-row read settles it; an unreadable answer
    # stays None and the verdict treats None as a finding (fail-closed).
    first_ts_fn = getattr(reader, "first_known_ts", None)
    if callable(first_ts_fn):
        try:
            first_ever = first_ts_fn(channel, venue, symbol)
        except Exception:  # noqa: BLE001 - unknown stays unknown, which fails closed
            first_ever = None
        if first_ever is not None:
            feed.existed_before_window = bool(first_ever < window_start)
    seen_any = False
    boundary_last: Optional[pd.Timestamp] = None

    for slice_start, slice_end in _slices(window_start, window_end, chunk):
        df = reader.read_window(channel, venue, symbol, slice_start, slice_end)
        if df is None or df.empty:
            continue
        # Drop rows already counted from the previous slice's inclusive end.
        if boundary_last is not None:
            df = df[df[S.KNOWN_TS] > boundary_last]
            if df.empty:
                continue
        seen_any = True
        feed.rows += len(df)
        if feed.schema_ok:
            try:
                S.validate(channel, df.reset_index(drop=True))
            except Exception as exc:  # noqa: BLE001 - pandera SchemaErrors carry the detail
                feed.schema_ok = False
                failure_cases = getattr(exc, "failure_cases", None)
                if failure_cases is not None and len(failure_cases):
                    checks = ", ".join(sorted(set(failure_cases["check"].astype(str))))
                    feed.schema_error = f"{len(failure_cases)} failing rows/checks: {checks}"
                else:
                    feed.schema_error = str(exc).splitlines()[0] or type(exc).__name__
        known = df[S.KNOWN_TS]
        scanner.feed(known)
        boundary_last = known.max()
        del df

    if not seen_any:
        return None
    feed.gaps = scanner.finish()
    return feed


def qc_report(
    reader: Any,
    expected: List[FeedId],
    tolerances: Mapping[str, float],
    window_start: pd.Timestamp,
    window_end: pd.Timestamp,
    chunk: Optional[pd.Timedelta] = None,
) -> QCReport:
    """Audit every expected feed plus everything else found on disk.

    ``chunk`` bounds peak memory: the window is read in slices of this length
    rather than all at once (D-071). It changes memory use only, never the
    report.
    """
    report = QCReport(window_start=window_start, window_end=window_end)

    # Venue case is not identity (D-076): the universe says `kraken`, the venue
    # reports `KRAKEN`. The reader resolves that when reading, so this set must
    # too — otherwise a feed audited as EXPECTED is audited a second time as
    # observed-only, and the report lists the same data twice.
    audited = set()
    for venue, channel, symbol in expected:
        log.info("auditing expected feed %s %s %s", venue, channel, symbol)
        feed = _audit_feed(reader, venue, channel, symbol, tolerances[channel],
                           window_start, window_end, chunk)
        audited.add((venue.lower(), channel, symbol.lower()))
        if feed is None:
            report.missing.append((venue, channel, symbol))
        else:
            report.feeds.append(feed)

    # Observed-only channels (D3) and any unexpected-but-present feeds: audit
    # what exists, expect nothing.
    for channel in S.SCHEMAS:
        observed = [f for f in reader.list_feeds(channel)
                    if (f[0].lower(), channel, f[1].lower()) not in audited]
        if observed:
            # D3 discovers ~700 Kalshi markets dynamically. A run that prints
            # nothing for minutes is indistinguishable from a hang — which is
            # exactly how the 2026-08-06 run was read (D-075).
            log.info("auditing %d observed-only %s feeds", len(observed), channel)
        for i, (venue, symbol) in enumerate(observed, start=1):
            feed = _audit_feed(
                reader, venue, channel, symbol, tolerances[channel],
                window_start, window_end, chunk, expected=False,
            )
            if feed is not None:
                report.feeds.append(feed)
            if i % 50 == 0:
                log.info("  %s: %d/%d feeds audited", channel, i, len(observed))
    log.info("audit complete: %s", report.summary())
    return report


@dataclass
class StaleFeed:
    venue: str
    channel: str
    symbol: str
    age_seconds: Optional[float]  # None = no data has EVER been recorded
    tolerance_seconds: float


def recorder_health(
    reader: Any,
    expected: List[FeedId],
    tolerances: Mapping[str, float],
    now: pd.Timestamp,
) -> List[StaleFeed]:
    """Out-of-process liveness check: is the recorder still writing?

    The recorder's own GapDetector cannot report the recorder being dead —
    this can, because it reads the store, not the process.
    """
    stale: List[StaleFeed] = []
    for venue, channel, symbol in expected:
        tolerance = tolerances[channel]
        last = reader.last_known_ts(channel, venue, symbol)
        if last is None:
            stale.append(StaleFeed(venue, channel, symbol, None, tolerance))
            continue
        age = (now - last).total_seconds()
        if age > tolerance:
            stale.append(StaleFeed(venue, channel, symbol, age, tolerance))
    return stale
