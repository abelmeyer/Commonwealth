"""Taker fills that walk the recorded L2 book (SPEC §6, RULES §3 D1, D-122 defect 2).

The rule being complied with
----------------------------
SPEC §6: *"Taker fills: walk the recorded L2 book; realized slippage vs.
mid."* RULES §3 D1 is stronger and binding: *"slippage from recorded-L2 fill
simulation — never a flat assumption."*

Before this module the Arena took its slippage entirely from
``costs.aggregate.cost``, whose spread term is the constant
``spread_bps_median`` scaled by a time-of-day multiplier that is currently a
flat 1.0. Two taker fills of the same size in the same hour therefore cost
the same number of basis points no matter what the book looked like — the
flat assumption D1 names and forbids. ``costs.taker.simulate_taker_fill``
already implements the walk D1 requires, and ``execution/`` and ``bench/``
already use it; the Arena simply never did.

This module is the missing wire, and it is a wire rather than a
reimplementation: the walk executed here IS ``costs.taker.simulate_taker_fill``,
called on the ladder ``arena.book.BookTracker`` has reconstructed from the
same event stream the Engine is running. One walk implementation, shared by
the Arena, the live execution path and the shadow bench, exactly as
CLAUDE.md's one-shared-package rule requires.

A ratchet, not a replacement — and why that is the honest shape
---------------------------------------------------------------
The walk does not overwrite the parametric estimate. It is applied as

    bps_charged = bps_parametric + max(0, walk_slippage_bps - modelled_half_spread)

so a book that says crossing cost MORE than the flat assumption raises the
charge, and a book that says it cost less changes nothing. Three reasons,
none of them about how any strategy performs:

1. **RULES §3's ratchet.** Costs may be made more conservative at any time;
   less conservative requires a dated amendment justified independently of
   performance. A max() can only move one way, so this needs no amendment
   and cannot be argued into one by a P&L.
2. **RULES Amendment 5 (D-117) forbids the alternative outright.** The
   recorded ``book_l2`` stream is depth-capped with missing removals
   (D-114, and PR #122 established that no reader can repair the existing
   data), so long reconstructions accumulate stale levels and print too
   tight or frankly crossed. Amendment 5 rescinded BTC-USD's and ETH-USD's
   book-measured spreads for exactly that reason and requires a post-
   recorder-fix recalibration, scored VALIDATED by the AY harness, before
   any book-derived microstructure number may lower those costs again.
   Letting a walk of that same corrupt book set the fill price directly
   would re-adopt what the amendment rescinded, through the back door of a
   different module.
3. **The comparison is like-for-like.** ``simulate_taker_fill`` reports
   slippage of the fill VWAP against the book mid; the parametric spread
   term is a half-spread against the same mid. The excess is the amount by
   which the actual displayed ladder was worse than the constant.

The consequence is stated plainly rather than implied: on data whose book is
corrupt or absent, this is **not yet full D1 compliance**. It is a partial
compliance that can only tighten costs, plus an honest measurement of how
far from compliance the run actually is. :class:`BookWalkReport` carries that
measurement, and ``strict=True`` turns the shortfall into a refusal for the
day the recorder fix lands and a run is required to be fully D1-compliant.

What "no usable book" means here
--------------------------------
Statuses are counted, never swallowed. ``no_book`` (nothing two-sided
reconstructed at the fill's timestamp), ``crossed_book`` (best bid >= best
ask — the D-114 pathology, an incoherent reconstruction that must never
price a fill), ``no_depth`` (a one-sided or empty far side), ``no_params``
(no calibrated spread to compare against). Each one falls back to the
parametric estimate under ``strict=False`` and raises under ``strict=True``,
and either way lands in the report and on the Fill.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Protocol

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams
from costs.taker import simulate_taker_fill

from arena.book import ASK, BID, BookTracker
from arena.orders import Order, Side

#: The walk produced a usable slippage number from displayed liquidity.
STATUS_WALKED = "walked"
#: Displayed depth ran out before the order was full; the reported slippage
#: is a LOWER bound on the true cost (``costs.taker``'s own contract), so it
#: is still usable for a ratchet that only ever charges more.
STATUS_PARTIAL = "partial_depth"
#: No reconstructed book at all for this asset at this instant — the
#: recorder had not started, had stopped, or was dark.
STATUS_NO_BOOK = "no_book"
#: Levels on one side only. Distinguished from ``no_book`` on purpose: it is
#: the signature of a RECONSTRUCTION that is losing levels rather than of a
#: recording that never had them, and on ``fixtures/real/`` it is what
#: ``arena.book.BookTracker`` produces on every single fill (see that
#: module's "Known divergence" section). Keeping the two apart is the
#: difference between "fix the recorder" and "fix the reader".
STATUS_ONE_SIDED = "one_sided"
#: best_bid >= best_ask. The D-114 depth-cap pathology; never prices a fill.
STATUS_CROSSED = "crossed_book"
#: The side we would have to take is empty.
STATUS_NO_DEPTH = "no_depth"
#: No calibrated spread for this asset, so there is nothing to ratchet against.
STATUS_NO_PARAMS = "no_params"

#: Statuses whose slippage number may be used.
USABLE_STATUSES = (STATUS_WALKED, STATUS_PARTIAL)

_SECONDS_PER_DAY = 86_400.0

_WALK_FRAME_COLUMNS = [
    S.VENUE,
    S.SYMBOL,
    S.EVENT_TS,
    S.KNOWN_TS,
    S.EVENT_TS_IMPUTED,
    S.SIDE,
    S.PRICE,
    S.SIZE,
    S.IS_SNAPSHOT,
]


@dataclass(frozen=True)
class WalkResult:
    """One taker fill's book walk — including the ones that could not happen."""

    status: str
    slippage_bps: Optional[float] = None
    excess_bps: float = 0.0
    levels_walked: Optional[int] = None
    filled_size: Optional[float] = None
    unfilled_size: Optional[float] = None
    modelled_half_spread_bps: Optional[float] = None

    @property
    def usable(self) -> bool:
        return self.status in USABLE_STATUSES


class TakerModel(Protocol):
    """What ``arena.fills.build_market_fill`` asks of a taker model."""

    def walk(
        self, order: Order, size: float, ref_price: float, ts: pd.Timestamp
    ) -> WalkResult:
        """Price ``size`` of ``order`` against the book knowable at ``ts``."""
        ...

    def report(self) -> "BookWalkReport":
        """Everything this model did over a run, for the RunResult."""
        ...


@dataclass(frozen=True)
class BookWalkReport:
    """How much of a run's taker slippage actually came from a book walk.

    ``d1_compliant`` is the headline: True only when every taker fill in the
    run was priced against a walked ladder. Anything less and the run is
    still leaning on the flat assumption RULES §3 D1 forbids, for the share
    of fills ``coverage`` names — which is a fact about the DATA, not about
    this code, and is reported as such.
    """

    attempted: int = 0
    by_status: Mapping[str, int] = None  # type: ignore[assignment]
    ratcheted_fills: int = 0
    excess_bps_total: float = 0.0
    walk_cheaper_than_model: int = 0
    strict: bool = False

    def __post_init__(self) -> None:
        if self.by_status is None:
            object.__setattr__(self, "by_status", {})

    @property
    def walked(self) -> int:
        return sum(self.by_status.get(s, 0) for s in USABLE_STATUSES)

    @property
    def coverage(self) -> float:
        """Share of taker fills priced against a real walk; 1.0 if none tried."""
        if not self.attempted:
            return 1.0
        return self.walked / self.attempted

    @property
    def d1_compliant(self) -> bool:
        return self.attempted == 0 or self.walked == self.attempted

    @property
    def mean_excess_bps(self) -> float:
        if not self.attempted:
            return 0.0
        return self.excess_bps_total / self.attempted

    def summary(self) -> str:
        if not self.attempted:
            return "book walk: no taker fills"
        parts = ", ".join(
            f"{status}={count}" for status, count in sorted(self.by_status.items())
        )
        verdict = "D1-COMPLIANT" if self.d1_compliant else "NOT D1-compliant"
        return (
            f"book walk: {self.walked}/{self.attempted} taker fills walked "
            f"({self.coverage * 100:.1f}%) — {verdict}; {parts}; "
            f"{self.ratcheted_fills} fills charged extra, "
            f"mean +{self.mean_excess_bps:.4f} bps over all taker fills"
        )


class UnwalkableBookError(RuntimeError):
    """Raised in strict mode when a taker fill cannot be priced from the book."""


class BookWalkTaker:
    """Walks ``BookTracker``'s ladder through ``costs.taker.simulate_taker_fill``.

    Holds the SAME ``BookTracker`` instance the Engine feeds, so the ladder
    walked is the one the event stream has actually delivered — never a
    second reconstruction that could drift, and never a dataframe the Engine
    could index into by a future timestamp. Everything it can see was
    written by an already-delivered event.

    ``strict`` decides what happens when the book cannot support a walk:
    False (default) charges the parametric estimate and counts the miss;
    True raises :class:`UnwalkableBookError`. The default is False because on
    today's recorded data it would refuse essentially every fill (the
    committed ``book_l2`` fixtures start ~1.2 days after their ``trades``
    fixtures and cover ~1.7 h of the ~19 h of tape), which would leave the
    Arena unable to run at all — and a run that reports its own
    non-compliance loudly is more useful than no run. The choice of default
    is about what the DATA can support today, not about any result.
    """

    def __init__(
        self,
        book: BookTracker,
        params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
        *,
        strict: bool = False,
    ) -> None:
        self._book = book
        self._params = params
        self._strict = bool(strict)
        self._counts: Dict[str, int] = {}
        self._attempted = 0
        self._ratcheted = 0
        self._excess_total = 0.0
        self._cheaper = 0

    # -- TakerModel --------------------------------------------------------

    def walk(
        self, order: Order, size: float, ref_price: float, ts: pd.Timestamp
    ) -> WalkResult:
        result = self._walk(order, size, ts)
        self._attempted += 1
        self._counts[result.status] = self._counts.get(result.status, 0) + 1
        self._excess_total += result.excess_bps
        if result.excess_bps > 0:
            self._ratcheted += 1
        if (
            result.usable
            and result.modelled_half_spread_bps is not None
            and result.slippage_bps is not None
            and result.slippage_bps < result.modelled_half_spread_bps
        ):
            self._cheaper += 1
        if self._strict and not result.usable:
            raise UnwalkableBookError(
                f"taker fill for {order.asset!r} at {ts} could not be priced from "
                f"the recorded L2 book ({result.status}) — RULES §3 D1 requires "
                "slippage from recorded-L2 fill simulation, never a flat "
                "assumption. Run with strict=False to charge the parametric "
                "estimate and have the shortfall reported instead."
            )
        return result

    def report(self) -> BookWalkReport:
        return BookWalkReport(
            attempted=self._attempted,
            by_status=dict(self._counts),
            ratcheted_fills=self._ratcheted,
            excess_bps_total=self._excess_total,
            walk_cheaper_than_model=self._cheaper,
            strict=self._strict,
        )

    # -- the walk ----------------------------------------------------------

    def _walk(self, order: Order, size: float, ts: pd.Timestamp) -> WalkResult:
        asset = order.asset
        params = self._params.get(asset)
        if params is None:
            return WalkResult(status=STATUS_NO_PARAMS)

        bids = self._book.levels(asset, BID)
        asks = self._book.levels(asset, ASK)
        if not bids and not asks:
            return WalkResult(status=STATUS_NO_BOOK)
        if not bids or not asks:
            return WalkResult(status=STATUS_ONE_SIDED)
        best_bid, best_ask = max(bids), min(asks)
        if best_bid >= best_ask:
            # An incoherent reconstruction (D-114). Its mid is meaningless and
            # its ladder would price a fill better than any real one, so it
            # must not be allowed anywhere near a fill price.
            return WalkResult(status=STATUS_CROSSED)

        far_side = asks if order.side is Side.BUY else bids
        if not far_side:
            return WalkResult(status=STATUS_NO_DEPTH)

        fill = simulate_taker_fill(
            self._walk_frame(asset, bids, asks, ts),
            side=order.side.value,
            size=size,
            decision_ts=ts,
            validate=False,
        )
        if fill.slippage_bps is None or fill.filled_size <= 0:
            return WalkResult(status=STATUS_NO_DEPTH)

        half_spread = self._modelled_half_spread(params, ts)
        excess = max(0.0, fill.slippage_bps - half_spread)
        return WalkResult(
            status=STATUS_PARTIAL if fill.unfilled_size > 0 else STATUS_WALKED,
            slippage_bps=fill.slippage_bps,
            excess_bps=excess,
            levels_walked=fill.levels_walked,
            filled_size=fill.filled_size,
            unfilled_size=fill.unfilled_size,
            modelled_half_spread_bps=half_spread,
        )

    @staticmethod
    def _modelled_half_spread(params: AssetCostParams, ts: pd.Timestamp) -> float:
        """The flat term the walk is being compared against.

        Read straight off the committed ``AssetCostParams`` — the same field
        and the same time-of-day multiplier ``costs.aggregate.cost`` uses to
        build its spread term, so the excess below is exactly "how much worse
        the real ladder was than the constant", with no second cost model
        assembled here.
        """
        hour = min(23, max(0, int(ts.hour)))
        return params.spread_bps_median * params.tod_spread_mult[hour] / 2.0

    @staticmethod
    def _walk_frame(
        asset: str,
        bids: Mapping[float, float],
        asks: Mapping[float, float],
        ts: pd.Timestamp,
    ) -> pd.DataFrame:
        """The committed ladder as a one-instant BOOK_SCHEMA frame.

        ``simulate_taker_fill`` takes recorded rows, so the live ladder is
        handed to it as the snapshot it logically is: one ``known_ts``, every
        level flagged ``is_snapshot`` so ``costs.book.book_state`` rebuilds
        exactly this ladder and nothing older. Building a frame per fill is
        the price of not writing a second walk — and the alternative,
        re-deriving the walk here against the tracker's dicts, is precisely
        the duplication CLAUDE.md's one-shared-package rule exists to stop.
        """
        prices = [p for p in bids] + [p for p in asks]
        sizes = [bids[p] for p in bids] + [asks[p] for p in asks]
        sides = [BID] * len(bids) + [ASK] * len(asks)
        n = len(prices)
        return pd.DataFrame(
            {
                S.VENUE: ["arena"] * n,
                S.SYMBOL: [asset] * n,
                S.EVENT_TS: [ts] * n,
                S.KNOWN_TS: [ts] * n,
                S.EVENT_TS_IMPUTED: [False] * n,
                S.SIDE: sides,
                S.PRICE: prices,
                S.SIZE: sizes,
                S.IS_SNAPSHOT: [True] * n,
            },
            columns=_WALK_FRAME_COLUMNS,
        )
