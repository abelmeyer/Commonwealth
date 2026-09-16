"""Census of the recorded 15-minute Kalshi crypto tape: how many entries, what
they cost, and where a stop actually fills. Never the win rate.

Written before any of this tape existed, alongside T-0008, so the boundary
between "measurement" and "result" was drawn in advance rather than after a
number came back.

**What this measures (RULES §3: cost inputs "measured from our own recording"):**

1. *Entry count* — per series per day, how many settled markets had a
   favourite priced in the pre-registered band at T−8 minutes. This feeds
   T-0008's ``settled_positions_below`` floor: below it there is no sample
   worth spending a trial on.
2. *Real entry cost* — the favourite's bid, ask and spread at T−8, from our own
   book snapshot. The published bot enters at ``1 − noBid`` (the YES ask) plus
   2¢; this says what that 2¢ actually buys.
3. *Stop-fill reality* — among markets where the favourite's **best bid**
   crossed below 40¢ after T−8 — an outcome-agnostic path property — the bid
   at the first crossing and the lowest bid before settlement. That is the
   price a "stop at 40" would have filled at. The published bot's entire edge
   sits on this number and its paper mode cannot measure it (it books every
   stop at a clean 40¢).
4. *The fee table* — pure arithmetic, no data: hold-to-settlement break-even
   at each entry price under Kalshi's ``ceil(0.07·C·P·(1−P))``.

**What this deliberately does not measure:** how often the favourite won. That
is the hypothesis T-0008 registers (H8's longshot-bias limb on these series),
and RULES Amendment 6 records that an exploratory read is a read — computing
the answer here, outside the funnel and before registration, would spend the
trial without counting it. The funnel computes it, once, and the counter moves.
This tool refuses to.

Run on the machine with the tape (the droplet; or the home node against a
copied store)::

    python tools/kalshi_15m_calibration.py                      # last 7 days, our own book
    python tools/kalshi_15m_calibration.py --days 14 --band 85 93
    python tools/kalshi_15m_calibration.py --source candles     # Kalshi's own backfilled history (D-174)
    python tools/kalshi_15m_calibration.py --arctic lmdb:///opt/commonwealth/data/arctic

**Quote source (RULES Amendment 7; D-174, D-179).** ``--source book`` (default)
reads our own recorded order book — two days deep. ``--source candles`` reads
Kalshi's backfilled history instead (``kalshi_candles`` +
``kalshi_resolutions_hist``), which can measure months instead of days but is
NOT the same measurement:

* a candle is that minute's CLOSE, so a stop crossing that happened and
  recovered inside one minute is invisible to it — the candle source
  therefore UNDERSTATES stop crossings, and that direction matters because
  the published bot's whole edge sits on where a stop fills;
* a backfilled row carries no polling latency (D-174), so a candle-sourced
  quote at T−8 is the venue's state at T−8, not what a live poller would
  have seen — a live run sees it up to one poll cadence later.

The rendered report always names which source produced its numbers.

Nothing here trades, registers, or writes to the store.
"""
from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cornucopia.kalshi.backfill_schemas import (  # noqa: E402
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
)
from cornucopia.loaders.pit import PITLoader  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from costs.fees import kalshi_trade_fee_usd  # noqa: E402

VENUE = "KALSHI"
DEFAULT_SERIES = ("KXBTC15M", "KXETH15M", "KXSOL15M")
#: The two quote channels this census knows how to read (RULES Amendment 7).
QUOTE_SOURCES = ("book", "candles")
#: The published bot's activation window: it acts only in the last 8 minutes.
DEFAULT_LEAD_MINUTES = 8
#: The published bot's live entry range, in favourite-price cents.
DEFAULT_BAND = (85, 93)
#: The published bot's stop, in the entered side's cents.
DEFAULT_STOP = 40
#: A 15-minute market's whole life, used to bound the book read.
MARKET_MINUTES = 15
BEGINNING = pd.Timestamp("1970-01-01", tz="UTC")


# ---------------------------------------------------------------------------
# Reading one book snapshot
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    """The favourite side's executable prices at one instant, in cents.

    The recorder stores each side's resting bids raw, in that side's own
    cents. So the YES ask is ``100 − best NO bid`` and the NO ask is
    ``100 − best YES bid`` — which is exactly the transform the published bot
    performs (``up := 1 − noBid``). ``mid`` is the YES mid.
    """

    known_ts: pd.Timestamp
    yes_bid: Optional[int]
    no_bid: Optional[int]

    @property
    def yes_ask(self) -> Optional[int]:
        return None if self.no_bid is None else 100 - self.no_bid

    @property
    def no_ask(self) -> Optional[int]:
        return None if self.yes_bid is None else 100 - self.yes_bid

    @property
    def mid(self) -> Optional[float]:
        if self.yes_bid is None or self.yes_ask is None:
            return None
        return (self.yes_bid + self.yes_ask) / 2.0

    @property
    def favourite(self) -> Optional[str]:
        m = self.mid
        if m is None:
            return None
        return "yes" if m >= 50 else "no"

    def favourite_bid(self) -> Optional[int]:
        return self.yes_bid if self.favourite == "yes" else self.no_bid

    def favourite_ask(self) -> Optional[int]:
        return self.yes_ask if self.favourite == "yes" else self.no_ask

    def side_bid(self, side: str) -> Optional[int]:
        return self.yes_bid if side == "yes" else self.no_bid


def quotes_from_book(book: pd.DataFrame) -> List[Quote]:
    """One :class:`Quote` per recorded snapshot instant, in ``known_ts`` order."""
    if book is None or book.empty:
        return []
    out: List[Quote] = []
    for known_ts, snap in book.groupby(S.KNOWN_TS, sort=True):
        yes = snap.loc[snap[S.SIDE] == "yes", S.PRICE]
        no = snap.loc[snap[S.SIDE] == "no", S.PRICE]
        out.append(
            Quote(
                known_ts=pd.Timestamp(known_ts),
                yes_bid=int(yes.max()) if not yes.empty else None,
                no_bid=int(no.max()) if not no.empty else None,
            )
        )
    return out


def quotes_from_candles(candles: pd.DataFrame) -> List[Quote]:
    """One :class:`Quote` per backfilled 1-minute bucket, in ``known_ts`` order.

    Unlike the book channel, a candle already carries the YES side's own
    bid *and* ask close — there is no opposite side to derive the ask from.
    ``Quote.yes_ask`` is a property computed as ``100 − no_bid``, so the
    ask close is routed through ``no_bid`` (``no_bid := 100 − yes_ask_close``)
    purely to reuse that arithmetic unchanged; ``no_bid`` itself is never a
    quantity anyone reads back off a candle-built ``Quote``.

    A NaN close means no quote traded on that side of that bucket — it is
    NOT a quote of zero — and is routed to the same ``None`` a one-sided
    book snapshot already leaves on ``yes_bid``/``no_bid``, so every
    downstream favourite/spread/stop computation treats it identically to a
    missing book side.
    """
    if candles is None or candles.empty:
        return []
    out: List[Quote] = []
    for _, row in candles.sort_values(S.KNOWN_TS).iterrows():
        yes_bid_close = row[S.YES_BID_CLOSE]
        yes_ask_close = row[S.YES_ASK_CLOSE]
        yes_bid = None if pd.isna(yes_bid_close) else int(round(yes_bid_close))
        no_bid = None if pd.isna(yes_ask_close) else 100 - int(round(yes_ask_close))
        out.append(Quote(known_ts=pd.Timestamp(row[S.KNOWN_TS]), yes_bid=yes_bid, no_bid=no_bid))
    return out


def last_quote_at_or_before(quotes: Sequence[Quote], asof: pd.Timestamp) -> Optional[Quote]:
    chosen = None
    for q in quotes:
        if q.known_ts <= asof:
            chosen = q
        else:
            break
    return chosen


# ---------------------------------------------------------------------------
# The census over settled markets
# ---------------------------------------------------------------------------


@dataclass
class MarketObservation:
    symbol: str
    series: str
    settle_ts: pd.Timestamp
    asof: pd.Timestamp
    result: str
    quote: Optional[Quote]
    #: Set only when the favourite was in the band at ``asof``.
    in_band: bool = False
    favourite: Optional[str] = None
    fav_bid: Optional[int] = None
    fav_ask: Optional[int] = None
    #: Stop-fill path (outcome-agnostic): filled only when the favourite's
    #: best bid crossed below the stop after ``asof``.
    crossed_stop: bool = False
    bid_at_first_cross: Optional[int] = None
    min_bid_after_asof: Optional[int] = None


@dataclass
class Census:
    lead_minutes: int
    band: Tuple[int, int]
    stop: int
    #: Which channel pair produced these numbers — "book" or "candles"
    #: (RULES Amendment 7). Named in the header because the two are not the
    #: same measurement (see the module docstring).
    source: str = "book"
    observations: List[MarketObservation] = field(default_factory=list)
    voided: int = 0
    no_book_at_asof: int = 0
    resolution_rows_skipped: int = 0

    # -- aggregates ---------------------------------------------------------

    def in_band(self) -> List[MarketObservation]:
        return [o for o in self.observations if o.in_band]

    def entries_per_series_day(self) -> pd.DataFrame:
        rows = [
            {"series": o.series, "day": o.settle_ts.strftime("%Y-%m-%d")}
            for o in self.in_band()
        ]
        if not rows:
            return pd.DataFrame(columns=["series", "day", "entries"])
        return (
            pd.DataFrame(rows)
            .groupby(["series", "day"])
            .size()
            .rename("entries")
            .reset_index()
        )

    def spread_summary(self) -> Dict[str, Any]:
        spreads = [o.fav_ask - o.fav_bid for o in self.in_band() if o.fav_ask is not None and o.fav_bid is not None]
        if not spreads:
            return {"n": 0}
        s = pd.Series(spreads)
        return {
            "n": int(len(s)),
            "median_cents": float(s.median()),
            "p90_cents": float(s.quantile(0.9)),
            "max_cents": int(s.max()),
        }

    def stop_fill_summary(self) -> Dict[str, Any]:
        crossed = [o for o in self.in_band() if o.crossed_stop]
        if not crossed:
            return {"in_band": len(self.in_band()), "crossed": 0}
        first = pd.Series([o.bid_at_first_cross for o in crossed if o.bid_at_first_cross is not None])
        lows = pd.Series([o.min_bid_after_asof for o in crossed if o.min_bid_after_asof is not None])
        return {
            "in_band": len(self.in_band()),
            "crossed": len(crossed),
            "crossed_share": len(crossed) / max(1, len(self.in_band())),
            "bid_at_first_cross_median": float(first.median()) if not first.empty else None,
            "bid_at_first_cross_p10": float(first.quantile(0.1)) if not first.empty else None,
            "min_bid_median": float(lows.median()) if not lows.empty else None,
            "min_bid_p10": float(lows.quantile(0.1)) if not lows.empty else None,
        }


def _series_of(symbol: str) -> str:
    return symbol.split("-", 1)[0]


def run_census(
    store: Any,
    *,
    series: Sequence[str] = DEFAULT_SERIES,
    start: pd.Timestamp,
    end: pd.Timestamp,
    lead_minutes: int = DEFAULT_LEAD_MINUTES,
    band: Tuple[int, int] = DEFAULT_BAND,
    stop: int = DEFAULT_STOP,
    venue: str = VENUE,
    source: str = "book",
) -> Census:
    """Walk every settled market in the window and take the measurements.

    Reads go through :class:`PITLoader` on ``known_ts`` (unclamped: this is a
    census of settled markets that belong to no tribute, the sanctioned use
    of the unclamped constructor). The quote at ``asof`` is the last snapshot
    *recorded* at or before it — we never peek at a later poll.

    ``source`` selects which channel pair the resolutions and quotes come
    from (RULES Amendment 7): ``"book"`` (default) is today's behaviour —
    ``kalshi_resolutions`` + ``kalshi_book``, the recorder's own registry.
    ``"candles"`` reads ``kalshi_resolutions_hist`` + ``kalshi_candles``
    under :data:`BACKFILL_SCHEMAS` instead — the venue's own backfilled
    history, which measures months rather than days but is not the same
    measurement (module docstring). Every measurement below — entry count,
    spread, stop-fill path — is computed identically once the quote sequence
    exists; only how that sequence is built differs by source.
    """
    if source not in QUOTE_SOURCES:
        raise ValueError(f"source must be one of {QUOTE_SOURCES}, got {source!r}")
    if source == "book":
        schemas = S.SCHEMAS
        resolutions_channel = S.CHANNEL_KALSHI_RESOLUTIONS
    else:
        schemas = BACKFILL_SCHEMAS
        resolutions_channel = CHANNEL_KALSHI_RESOLUTIONS_HIST

    loader = PITLoader(store, on_leak="warn", schemas=schemas)
    census = Census(lead_minutes=lead_minutes, band=band, stop=stop, source=source)
    lead = pd.Timedelta(minutes=lead_minutes)
    life = pd.Timedelta(minutes=MARKET_MINUTES)
    lo, hi = band

    for _venue, symbol in store.list_feeds(resolutions_channel):
        if _venue != venue or _series_of(symbol) not in series:
            continue
        res = loader.load(resolutions_channel, venue, symbol, start, end)
        if res.empty:
            continue
        settled = res[res[S.RESULT].isin(["yes", "no"])]
        census.voided += int((res[S.RESULT] == "void").sum())
        if settled.empty:
            continue
        if len(settled) > 1:
            census.resolution_rows_skipped += len(settled) - 1
        row = settled.iloc[0]
        settle_ts = pd.Timestamp(row[S.EVENT_TS])
        asof = settle_ts - lead

        if source == "book":
            quote_frame = loader.load_kalshi_book(venue, symbol, settle_ts - life, settle_ts)
            quotes = quotes_from_book(quote_frame)
        else:
            quote_frame = loader.load(CHANNEL_KALSHI_CANDLES, venue, symbol, settle_ts - life, settle_ts)
            quotes = quotes_from_candles(quote_frame)
        quote = last_quote_at_or_before(quotes, asof)
        obs = MarketObservation(
            symbol=symbol, series=_series_of(symbol), settle_ts=settle_ts,
            asof=asof, result=str(row[S.RESULT]), quote=quote,
        )
        if quote is None or quote.favourite is None:
            census.no_book_at_asof += 1
            census.observations.append(obs)
            continue

        fav_ask = quote.favourite_ask()
        obs.favourite = quote.favourite
        obs.fav_bid = quote.favourite_bid()
        obs.fav_ask = fav_ask
        obs.in_band = fav_ask is not None and lo <= fav_ask <= hi
        if obs.in_band:
            after = [q for q in quotes if q.known_ts > asof]
            bids = [q.side_bid(obs.favourite) for q in after]
            bids = [b for b in bids if b is not None]
            if bids:
                obs.min_bid_after_asof = min(bids)
                for b in bids:
                    if b < stop:
                        obs.crossed_stop = True
                        obs.bid_at_first_cross = b
                        break
        census.observations.append(obs)
    return census


# ---------------------------------------------------------------------------
# The fee table — arithmetic, no data
# ---------------------------------------------------------------------------


def hold_to_settlement_break_even(entry_cents: int, contracts: int = 100) -> Dict[str, float]:
    """Break-even win rate for buying the favourite at ``entry_cents`` and
    holding to settlement (settlement is free on Kalshi)."""
    fee = kalshi_trade_fee_usd(contracts=contracts, yes_price_cents=entry_cents) / contracts
    paid = entry_cents / 100.0 + fee
    return {
        "entry_cents": entry_cents,
        "fee_cents": round(fee * 100, 2),
        "paid_cents": round(paid * 100, 2),
        "break_even_win_rate": round(paid, 4),
        "market_implied": entry_cents / 100.0,
        "cushion_pp": round((entry_cents / 100.0 - paid) * 100, 2),
    }


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


_SOURCE_LABEL = {
    "book": "book — our own recorded order book (kalshi_resolutions + kalshi_book)",
    "candles": "candles — Kalshi's own backfilled 1-minute top-of-book history "
    "(kalshi_resolutions_hist + kalshi_candles, D-174)",
}


def render(census: Census, start: pd.Timestamp, end: pd.Timestamp) -> str:
    lo, hi = census.band
    lines = [
        "# Kalshi 15-minute crypto tape — census (costs and counts, never the win rate)",
        "",
        f"source: {_SOURCE_LABEL[census.source]}",
        f"window {start.date()} → {end.date()} · T−{census.lead_minutes}m · band [{lo}, {hi}]¢ · stop {census.stop}¢",
        f"settled markets seen: {len(census.observations)} · void: {census.voided} · "
        f"no book at T−{census.lead_minutes}m: {census.no_book_at_asof}",
        "",
        "## 1. Entries — favourite in band at T−8 (feeds T-0008's settled_positions_below floor)",
    ]
    e = census.entries_per_series_day()
    if e.empty:
        lines.append("  none")
    else:
        for series, grp in e.groupby("series"):
            lines.append(f"  {series}: {int(grp['entries'].sum())} over {len(grp)} day(s), "
                         f"median {grp['entries'].median():.0f}/day")
    lines += ["", "## 2. Real entry cost — favourite's spread at T−8 (the published bot pays ask + 2¢)"]
    sp = census.spread_summary()
    if sp["n"] == 0:
        lines.append("  no in-band entries with a two-sided book")
    else:
        lines.append(f"  n={sp['n']} · median spread {sp['median_cents']:.1f}¢ · p90 {sp['p90_cents']:.1f}¢ · max {sp['max_cents']}¢")
    lines += ["", f"## 3. Where a stop at {census.stop}¢ actually fills (favourite's best bid, path only)"]
    sf = census.stop_fill_summary()
    if sf.get("crossed", 0) == 0:
        lines.append(f"  of {sf.get('in_band', 0)} in-band entries, 0 crossed below {census.stop}¢ after T−8")
    else:
        lines.append(
            f"  of {sf['in_band']} in-band entries, {sf['crossed']} ({sf['crossed_share']:.0%}) crossed below {census.stop}¢"
        )
        lines.append(
            f"  bid at first crossing: median {sf['bid_at_first_cross_median']:.0f}¢, p10 {sf['bid_at_first_cross_p10']:.0f}¢"
        )
        lines.append(
            f"  lowest bid before settlement: median {sf['min_bid_median']:.0f}¢, p10 {sf['min_bid_p10']:.0f}¢"
        )
        lines.append("  (the published paper mode books every stop at exactly 40¢; this is what it would have got)")
    if census.source == "candles":
        lines += [
            "",
            "## Source caveat — candles are not the book",
            "  candle buckets are 1-minute CLOSES: a stop crossing that happened and recovered",
            "  inside one minute is invisible here, so the candle source UNDERSTATES stop",
            "  crossings — and that direction matters, because the published bot's whole edge",
            "  sits on where a stop fills.",
            "  backfilled rows carry no polling latency (D-174): a candle-sourced quote at T−8",
            "  is the venue's state at T−8, not what a live poller would have seen — a live run",
            "  sees it up to one poll cadence later.",
        ]
    lines += ["", "## 4. Fee table — hold to settlement, 100 contracts (arithmetic, no data)", "",
              "  entry  fee   paid   break-even  implied  cushion"]
    for c in (80, 85, 88, 90, 93, 95):
        r = hold_to_settlement_break_even(c)
        lines.append(f"  {c:>4}¢ {r['fee_cents']:>4.2f}¢ {r['paid_cents']:>6.2f}¢ {r['break_even_win_rate']*100:>9.1f}%  "
                     f"{r['market_implied']*100:>5.0f}%  {r['cushion_pp']:>+5.2f}pp")
    lines += [
        "",
        "Not reported here, on purpose: how often the favourite won. That is T-0008's",
        "registered question; the funnel answers it once and the trial counter moves.",
    ]
    return "\n".join(lines)


def _open_store(arctic_uri: str) -> Any:
    from cornucopia.loaders.store import ArcticStore

    return ArcticStore(arctic_uri)


def main(argv: Optional[Sequence[str]] = None, store: Any = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "--source", choices=list(QUOTE_SOURCES), default="book",
        help="quote source: 'book' (default; our own recorded order book, two days deep) "
        "or 'candles' (Kalshi's backfilled 1-minute top-of-book history, D-174 — "
        "not the same measurement, see the module docstring)",
    )
    p.add_argument(
        "--arctic", default=None,
        help="defaults to data/arctic for --source book, data/arctic-backfill for --source candles",
    )
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--series", nargs="+", default=list(DEFAULT_SERIES))
    p.add_argument("--lead-minutes", type=int, default=DEFAULT_LEAD_MINUTES)
    p.add_argument("--band", nargs=2, type=int, default=list(DEFAULT_BAND), metavar=("LO", "HI"))
    p.add_argument("--stop", type=int, default=DEFAULT_STOP)
    args = p.parse_args(argv)

    end = pd.Timestamp(datetime.now(timezone.utc))
    start = end - pd.Timedelta(days=args.days)
    arctic_uri = args.arctic
    if arctic_uri is None:
        default_dir = "arctic" if args.source == "book" else "arctic-backfill"
        arctic_uri = f"lmdb://{REPO_ROOT / 'data' / default_dir}"
    if store is None:
        try:
            store = _open_store(arctic_uri)
        except Exception as exc:  # noqa: BLE001 - report, do not trace
            print(f"could not open the store at {arctic_uri}: {exc}", file=sys.stderr)
            return 2
    census = run_census(
        store, series=tuple(args.series), start=start, end=end,
        lead_minutes=args.lead_minutes, band=(args.band[0], args.band[1]), stop=args.stop,
        source=args.source,
    )
    print(render(census, start, end))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
