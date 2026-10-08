"""Which code a manifest actually names, and the sweep its registration implies.

A SPEC §7 manifest is a *document*. It says "OFI = sum of signed taker sizes /
gross volume, in [-1, +1]; BUY when OFI > threshold (0.6) ... window (20)" and
it names the file that implements it. What it does not carry — deliberately,
because it is a pre-registration meant to be read by a human — is a
machine-readable strategy factory, a channel list, or a parameter grid. This
module is that last inch of translation, and it is the only place in the
funnel where a tribute id maps onto Python.

Three properties make this wiring rather than authorship:

**The parameter point is quoted, not chosen.** :attr:`TributeBinding.registered_params`
is the configuration the manifest's ``entry_rules`` states in words, copied.
``tests/funnel/test_bindings.py`` re-reads the manifest and fails if those
numbers stop appearing in it, so an edit to the pre-registration cannot drift
away from the code silently.

**The grid is derived by rule, not designed.** SPEC §8 step 6 pre-registers a
±50% sensitivity surface on every parameter, and ``gamemaker.plateau``
already implements that surface (:func:`gamemaker.plateau.perturbation_grid`,
``SPAN = 0.50``). The sweep IS that surface — imported from the Gamemakers,
never restated here — at the smallest odd step count that reaches both
endpoints (``n_steps=3``). That minimum is not frugality for its own sake:
every cell is a trial, every trial raises the DSR bar for this family and
district forever (RULES §2), so a grid larger than the pre-registered test
requires would spend the tournament's scarcest resource on nothing.

**The universe is applied, not reinterpreted.** A slate strategy is written
for one asset (it ignores every event whose ``symbol`` is not its own), while
the manifest declares a multi-symbol universe. :func:`per_symbol` runs one
instance of the tribute's own, unmodified strategy per declared symbol. That
is the registered rule applied across the registered universe — not a new
portfolio hypothesis, and not an edit to ``tributes/``.

**A universe can be resolved rather than declared.** District 1's universe is
three names typed into a manifest. District 2's is every common share CRSP
lists on a date, delisted names included — thousands deep, point-in-time,
and machine-local by licence (D-142). Freezing a name list into a binding
would misstate that tribute and defeat the survivorship-safe loader, so a
binding may carry a ``symbol_resolver`` instead of ``declared_symbols``: the
set is read from the membership table at RUN time, as of the run's data end,
never at import. ``BINDINGS`` must import on a machine that has never seen
the table (CI, the home node); only resolving it may fail, and when it does
the error names the loader command.

Tributes with no binding are named here with the reason, because "we have not
wired it" and "it cannot be run" are different facts and the operator needs
the second one.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S
from gamemaker.plateau import SPAN, perturbation_grid
from sweep.grid import ParameterGrid

#: ``(asof) -> symbols``. ``asof`` is the run's data-end date (a tz-aware
#: timestamp) or ``None`` for the loader's own default. Called at run time,
#: never at import, and free to raise ``FileNotFoundError`` naming the loader
#: that writes the table it needs.
SymbolResolver = Callable[[Optional[pd.Timestamp]], Sequence[str]]

#: How many names a run-time universe is spelled out to in printed output. A
#: point-in-time universe is hundreds to thousands of names; a plan that
#: printed them all would bury every other line the operator needs to read.
UNIVERSE_PREVIEW = 6

#: Steps per axis in the SPEC §8 step-6 surface. 3 is the smallest odd count
#: (``perturbation_grid`` requires odd, so the registered point is itself a
#: grid point) that evaluates both ±50% endpoints. See the module docstring on
#: why the minimum is the right default: cells are trials, and trials are
#: permanent.
GRID_STEPS = 3


class NoBindingError(LookupError):
    """This tribute has no runnable binding, with the reason why.

    Not a bare ``KeyError``: "nothing is wired for T-0007" and "T-0001 needs a
    funding feed nobody records yet" are both this exception, and the caller's
    job is to print the sentence rather than to guess between them.
    """


# ---------------------------------------------------------------------------
# Running one per-asset strategy across a declared universe
# ---------------------------------------------------------------------------


def per_symbol(factory: Callable[[str], Any], symbols: Sequence[str]) -> Any:
    """One instance of ``factory(symbol)`` per declared symbol, dispatched by symbol.

    Every slate strategy filters on ``event.symbol != self.asset`` as its
    first act, so dispatching each event to the instance that owns its symbol
    is exactly equivalent to offering the event to all of them — and is O(1)
    rather than O(universe) per event, which matters at a few hundred thousand
    recorded events times a few hundred thousand more.

    The equivalence rests on that filter. A future strategy that wanted to see
    another symbol's events would need a different composition, and would say
    so by not having the filter; this function is not the place to guess.
    """
    instances = {symbol: factory(symbol) for symbol in symbols}

    def strategy(ctx: Any) -> Any:
        instance = instances.get(ctx.event.symbol)
        if instance is None:
            return None
        return instance(ctx)

    return strategy


# ---------------------------------------------------------------------------
# The binding
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TributeBinding:
    """Everything needed to turn one registered manifest into a sweep.

    ``signal_channels`` are the channels the strategy actually reads, and they
    are the ones replayed by default. ``pricing_channels`` are channels that
    would sharpen the Arena's reference price (an L2 mid instead of a last
    trade) and are **opt-in**, because adding them changes the meaning of a
    bar.

    That last point is not a preference; it is arithmetic. Full-depth L2 emits
    one row per level per tick, so on our recorded Kraken tape the book
    outnumbers trade prints by roughly a hundred to one and is bursty on top
    of that. Replaying both puts the great majority of the returns matrix's
    rows inside a small slice of wall-clock time, which distorts every
    per-period statistic the Gamemakers compute and makes a wall-clock label
    horizon unconvertible (see ``funnel.data.LoadedData.horizon_in_bars``).
    The default is therefore the signal's own clock: one row per event the
    strategy could actually have acted on.
    """

    tribute_id: str
    universe_key: str
    signal_channels: Tuple[str, ...]
    pricing_channels: Tuple[str, ...]
    registered_params: Mapping[str, float]
    integer_params: Tuple[str, ...]
    implementation: str
    #: ``(params, symbols) -> arena Strategy``. Called once per sweep cell.
    strategy_factory: Callable[[Mapping[str, Any], Sequence[str]], Any] = field(repr=False)
    #: The universe, spelled out — the manifest's own short list (D1). Exactly
    #: one of this and ``symbol_resolver`` is set.
    declared_symbols: Tuple[str, ...] = ()
    #: The universe, resolved at run time from a point-in-time membership
    #: table (D2). See the module docstring; :attr:`symbols` calls it once.
    symbol_resolver: Optional[SymbolResolver] = field(default=None, repr=False)
    #: The date a resolver is asked for — the run's data end, set by
    #: :meth:`at`. ``None`` means the resolver's own default.
    universe_asof: Optional[pd.Timestamp] = None
    #: The schema registry the loader validates this tribute's channels
    #: against. ``None`` is the recorder's (``cornucopia.recorder.schemas``);
    #: a district whose channels deliberately live outside that registry
    #: (D-160: District 2's daily bars) names its own here.
    schemas: Optional[Mapping[str, Any]] = field(default=None, repr=False)
    #: ``() -> store``, for a tribute whose data is not in the recorder's
    #: store at all. Called at run time only, by ``funnel.assembly.plan`` when
    #: the caller supplied no store; free to raise ``FileNotFoundError``.
    store_factory: Optional[Callable[[], Any]] = field(default=None, repr=False)
    # RULES §3 cost basis. ``cost_params`` maps the RESOLVED symbols to the
    # per-asset parameters the Arena prices fills with; ``None`` means
    # ``costs.aggregate.DEFAULT_ASSET_PARAMS`` (District 1, measured from our
    # own tape). District 2 has no tape to measure from, so its binding names
    # the modelled parameters here, and ``cost_basis`` is the one sentence the
    # plan prints and the record keeps — §3 D2: "documented per run".
    cost_params: Optional[Callable[[Sequence[str]], Mapping[str, Any]]] = field(
        default=None, repr=False
    )
    cost_basis: str = ""
    #: What the manifest's ``sizing`` field names, restated so the record says
    #: what was actually run rather than only what was declared.
    sizing: str = ""
    notes: Tuple[str, ...] = ()
    #: Which sweep runner prices this tribute: ``"arena"`` (the Arena's
    #: continuous cost stack, ``funnel.sweeps.ArenaSweepRunner``) or
    #: ``"d3_settlement"`` (one entry held to a venue settlement, RULES
    #: Amendment 7 — ``funnel.d3_sweep.D3SettlementSweepRunner``, D-203).
    sweep_kind: str = "arena"

    def __post_init__(self) -> None:
        if bool(self.declared_symbols) == (self.symbol_resolver is not None):
            raise ValueError(
                f"{self.tribute_id}: a binding declares its symbols OR resolves them at "
                "run time, never both and never neither"
            )
        if self.universe_asof is not None and self.universe_asof.tzinfo is None:
            raise ValueError(f"{self.tribute_id}: universe_asof must be tz-aware (UTC)")

    # -- the universe ------------------------------------------------------

    @cached_property
    def symbols(self) -> Tuple[str, ...]:
        """The names this run trades, resolved at most once per binding.

        A declared universe is returned as written. A resolved one calls the
        resolver with :attr:`universe_asof` — so the first access is the
        moment the membership table is read, and a machine without it fails
        here, with the loader's own message, and nowhere earlier.
        ``cached_property`` writes to the instance ``__dict__`` directly, which
        a frozen dataclass permits; :meth:`at` returns a fresh instance, so a
        different date never sees a stale cache.
        """
        if self.symbol_resolver is None:
            return tuple(self.declared_symbols)
        resolved = tuple(str(s) for s in self.symbol_resolver(self.universe_asof))
        if not resolved:
            raise ValueError(
                f"{self.tribute_id}: the universe resolved to no names as of "
                f"{self.universe_asof or 'the loader default'}; a run over an empty "
                "universe would be a number about nothing"
            )
        return resolved

    @property
    def resolves_at_runtime(self) -> bool:
        return self.symbol_resolver is not None

    def at(self, asof: Any) -> "TributeBinding":
        """This binding with its universe pinned to ``asof`` (the run's data end).

        A no-op for a declared universe. For a resolved one it returns a new
        instance — the frozen dataclass is never mutated and the symbol cache
        starts empty — so the names a run trades are the names listed at the
        date the run actually reads to, not at whatever date the binding was
        first looked at.
        """
        if self.symbol_resolver is None:
            return self
        ts = pd.Timestamp(asof)
        if ts.tzinfo is None:
            raise ValueError("asof must be tz-aware (UTC)")
        return dataclasses.replace(self, universe_asof=ts.tz_convert("UTC"))

    def describe_universe(self, limit: int = UNIVERSE_PREVIEW) -> str:
        """The universe as one printable line: every name when short, a count
        and a preview when not. Resolves a run-time universe."""
        names = self.symbols
        if len(names) <= limit:
            listed = ", ".join(names)
        else:
            listed = f"{', '.join(names[:limit])}, ... (+{len(names) - limit:,} more)"
        if not self.resolves_at_runtime:
            return listed
        asof = self.universe_asof.date() if self.universe_asof is not None else "the loader default"
        return f"{len(names):,} names, point-in-time as of {asof} — {listed}"

    def _universe_words(self) -> str:
        """How the universe was specified, WITHOUT resolving it — for messages
        that may be raised on a machine that has no membership table."""
        if self.resolves_at_runtime:
            return "symbols resolved at run time from the point-in-time universe"
        return ", ".join(self.declared_symbols)

    # -- what gets replayed -----------------------------------------------

    def channels(self, with_pricing: bool = False) -> Tuple[str, ...]:
        """The channels to load and replay. Signal only unless asked otherwise."""
        if not with_pricing:
            return tuple(self.signal_channels)
        extra = tuple(c for c in self.pricing_channels if c not in self.signal_channels)
        return tuple(self.signal_channels) + extra

    # -- the pre-registered surface ---------------------------------------

    def cells(self, steps: int = GRID_STEPS) -> List[Dict[str, Any]]:
        """The SPEC §8 step-6 ±50% cells, with integer axes coerced to ints.

        Coercion happens here, not inside the strategy factory, so that the
        parameters registered with the trial counter are the parameters that
        ran. A coercion that collapsed two distinct cells into one would
        shrink the pre-registered surface, so it raises instead.
        """
        raw = perturbation_grid(dict(self.registered_params), n_steps=steps, span=SPAN)
        cells: List[Dict[str, Any]] = [
            {name: self._coerce(name, value) for name, value in cell.items()} for cell in raw
        ]
        seen = set()
        for cell in cells:
            key = tuple(sorted(cell.items()))
            if key in seen:
                raise ValueError(
                    f"the ±{SPAN:.0%} surface for {self.tribute_id} collapses to fewer "
                    f"than {len(cells)} distinct cells once {list(self.integer_params)} "
                    "are rounded to integers. SPEC §8 step 6 asks for a real "
                    "neighbourhood; a collapsed one is not it. Re-express the "
                    "parameter so its ±50% neighbours are distinct integers."
                )
            seen.add(key)
        return cells

    def grid(self, steps: int = GRID_STEPS) -> ParameterGrid:
        """:meth:`cells` as the immutable, declared-once ``sweep.ParameterGrid``."""
        return ParameterGrid(self.cells(steps))

    def _coerce(self, name: str, value: float) -> Any:
        if name in self.integer_params:
            coerced = int(round(float(value)))
            if coerced < 1:
                raise ValueError(
                    f"{self.tribute_id}: the ±{SPAN:.0%} surface puts {name} at "
                    f"{coerced}, which is not a usable value. The registered point "
                    f"({self.registered_params[name]}) is too small to perturb."
                )
            return coerced
        return round(float(value), 10)

    # -- consistency with the document ------------------------------------

    def check_manifest(self, frontmatter: Mapping[str, Any]) -> None:
        """Refuse a binding that no longer matches the manifest it was written for.

        Only the facts this module actually relies on are checked — the id and
        the declared universe. Everything else (family, district, horizon) is
        read from the manifest at run time rather than restated here, so it
        cannot disagree in the first place.
        """
        manifest_id = str(frontmatter.get("id", ""))
        if manifest_id != self.tribute_id:
            raise NoBindingError(
                f"binding is for {self.tribute_id} but the manifest says {manifest_id!r}"
            )
        universe = str(frontmatter.get("universe", ""))
        if universe != self.universe_key:
            raise NoBindingError(
                f"{self.tribute_id}: the manifest now declares universe {universe!r}, "
                f"but this binding was written for {self.universe_key!r} "
                f"({self._universe_words()}). A universe change is a "
                "pre-registration change; it must be reflected here deliberately, "
                "not absorbed silently."
            )


# ---------------------------------------------------------------------------
# The slate, as far as it is runnable today
# ---------------------------------------------------------------------------


def _t0002() -> TributeBinding:
    """H2 — order-flow imbalance (D-111: the first tribute to be judged).

    ``window (20)`` and ``threshold (0.6)`` are the numbers
    ``tributes/microstructure/T-0002-order-flow-imbalance.md`` states in its
    ``entry_rules``; ``size``/``urgency`` stay at the implementation's own
    defaults and are NOT swept — the manifest declares ``fixed_units_draft_v1``
    sizing, so a sweep axis on size would be a hypothesis the slate never
    registered (and would triple the trials spent).
    """

    def factory(params: Mapping[str, Any], symbols: Sequence[str]) -> Any:
        from tributes.microstructure.order_flow_imbalance import (
            OrderFlowImbalanceStrategy,
        )

        return per_symbol(
            lambda symbol: OrderFlowImbalanceStrategy(
                symbol,
                window=int(params["window"]),
                threshold=float(params["threshold"]),
            ),
            symbols,
        )

    return TributeBinding(
        tribute_id="T-0002",
        universe_key="kraken_spot_btc_eth_sol",
        declared_symbols=("BTC-USD", "ETH-USD", "SOL-USD"),
        signal_channels=(S.CHANNEL_TRADES,),
        pricing_channels=(S.CHANNEL_BOOK,),
        registered_params={"window": 20.0, "threshold": 0.6},
        integer_params=("window",),
        implementation=(
            "tributes.microstructure.order_flow_imbalance.OrderFlowImbalanceStrategy"
        ),
        strategy_factory=factory,
        sizing="fixed_units_draft_v1 — 1.0 unit per signal, the implementation's own default",
        notes=(
            "The strategy reads trade prints only, so the replayed clock is trade "
            "prints only. Positions are marked at the last trade rather than at an "
            "L2 mid; --with-book adds the book back and the plan says what that "
            "costs (see the class docstring on why it is not the default).",
            "OFI is computed from signed taker prints, not from Cont-Kukanov-Stoikov "
            "best-quote deltas — the manifest says why, and swapping it would be "
            "improving a registered hypothesis.",
        ),
    )


def d2_universe_symbols(
    asof: Optional[Any] = None, path: Optional[Path] = None
) -> Tuple[str, ...]:
    """Every CRSP common share listed at ``asof``, from the machine-local table.

    The District 2 resolver. Reads ``data/d2/universe.csv.gz`` (or ``path``)
    through ``districts.d2.universe_loader.read_table`` — which raises
    ``FileNotFoundError`` naming the loader command when the table is absent
    — and hands it to ``districts.d2.bars_loader.select_symbols`` with NO cap,
    so the set is the loader's own "listed at this date" rule and nothing
    invented here. ``asof`` defaults to the bar loader's ``RESEARCH_END``, the
    last session before D2's locked holdout: the same default the pull used,
    so a run that names no ``--data-end`` reads the names the panel holds.

    Names delisted before ``asof`` are not in the set. That is not a
    survivorship screen: a name that had stopped trading before the run's
    data end has no bars the run could read, and survivorship is handled per
    decision date by ``D2Universe`` (D-160). A name listed at ``asof`` but
    absent from the panel is refused by ``funnel.data.resolve_feeds`` — the
    universe is applied as declared, or the run does not happen.

    Imports are local on purpose: this is what keeps ``BINDINGS`` importable
    on a machine that will never hold a CRSP row.
    """
    from districts.d2.bars_loader import RESEARCH_END, select_symbols
    from districts.d2.universe_loader import DEFAULT_TABLE_PATH, read_table

    table = read_table(DEFAULT_TABLE_PATH if path is None else Path(path))
    when = RESEARCH_END if asof is None else pd.Timestamp(asof)
    return tuple(select_symbols(table, when, max_symbols=None))


#: T-0007's volume baseline, in sessions. A denominator, not a signal: it is
#: the window mean volume is compared against, fixed by the manifest at 60 and
#: deliberately NOT a swept axis (operator decision, 2026-09-15: 3 axes → 27
#: cells rather than 5 → 243).
T0007_BASELINE_WINDOW = 60


def _t0007() -> TributeBinding:
    """H7 — short-term reversal, volume-conditioned (District 2, CRSP daily bars).

    Every number is the one ``tributes/reversal/T-0007-short-term-reversal.md``
    states in its ``entry_rules``/``exit_rules``: ``lookback (5)``,
    ``move_threshold (0.05)``, ``volume_ratio_max (1.0)``. Three registered
    axes at three steps each is 27 cells — 27 trials against the
    ``reversal``/``D2`` counter. The 60-session volume baseline is a fixed
    denominator (:data:`T0007_BASELINE_WINDOW`) and the hold equals the
    formation horizon, both stated in the manifest — the operator's
    pre-registration choice over the 243-cell five-axis grid W2 recorded
    (D-170). ``size``/``urgency`` stay at the implementation's
    defaults (``fixed_units_draft_v1``), as for T-0002.

    **The universe is resolved, not declared** (this is why T-0007 sat in
    ``UNBOUND`` through D-160). ``universe: crsp_common_shares`` is thousands
    of point-in-time names in a table that exists only on the machine that
    pulled it (D-142). ``symbol_resolver`` reads that table when a run asks,
    as of the run's data end; nothing here touches ``data/`` at import. The
    channel is ``d2_daily_bars``, which lives in District 2's own registry and
    not the recorder's (D-160 says why), so the binding names that registry
    and the file-backed store the loader serves it from.
    """

    def factory(params: Mapping[str, Any], symbols: Sequence[str]) -> Any:
        from tributes.reversal.short_term_reversal import ShortTermReversalStrategy

        return per_symbol(
            lambda symbol: ShortTermReversalStrategy(
                symbol,
                lookback=int(params["lookback"]),
                baseline_window=T0007_BASELINE_WINDOW,
                move_threshold=float(params["move_threshold"]),
                volume_ratio_max=float(params["volume_ratio_max"]),
                # The hold is the formation horizon: a move that took `lookback`
                # sessions to form is faded over the same number (D-17x).
                hold=int(params["lookback"]),
            ),
            symbols,
        )

    def store() -> Any:
        from districts.d2.bars_loader import D2BarStore

        return D2BarStore.from_file()

    def cost_params(symbols: Sequence[str]) -> Mapping[str, Any]:
        from districts.d2.costs import DEFAULT_D2_PARAMS

        return {symbol: DEFAULT_D2_PARAMS for symbol in symbols}

    from districts.d2 import schemas as D2S

    return TributeBinding(
        tribute_id="T-0007",
        universe_key="crsp_common_shares",
        symbol_resolver=d2_universe_symbols,
        signal_channels=(D2S.CHANNEL_D2_BARS,),
        pricing_channels=(),
        registered_params={
            "lookback": 5.0,
            "move_threshold": 0.05,
            "volume_ratio_max": 1.0,
        },
        integer_params=("lookback",),
        implementation="tributes.reversal.short_term_reversal.ShortTermReversalStrategy",
        strategy_factory=factory,
        schemas=D2S.SCHEMAS,
        store_factory=store,
        cost_params=cost_params,
        cost_basis=(
            "District 2 modelled half-spread + sqrt-impact (RULES §3 D2) from "
            "districts.d2.costs.DEFAULT_D2_PARAMS — labelled guesses, one set for every "
            "name, never measured; revised only by a dated literature review, never by "
            "a result"
        ),
        sizing="fixed_units_draft_v1 — 1.0 unit per signal, the implementation's own default",
        notes=(
            "The universe is not a list in this file: it is every CRSP common share "
            "listed at the run's data end, read from data/d2/universe.csv.gz when the "
            "run is planned (never at import — the table is machine-local, D-142). "
            "Freezing names here would misstate the tribute and defeat the "
            "survivorship-safe loader, which is why T-0007 waited in UNBOUND.",
            "One row per name per session, on known_ts = close + publication lag. "
            "The hold is counted in the asset's own sessions, never wall clock.",
            "D2's holdout is a locked interval, not a forward boundary, so a run must "
            "name --data-end explicitly (RULES §1); the universe is then resolved as "
            "of that same date.",
        ),
    )


#: The three 15-minute crypto series T-0008 trades (manifest ``universe:
#: kalshi_15m_crypto_series``), and the default backfill store path
#: (RULES Amendment 7 / D-174) a real run resolves them from.
T0008_SERIES: Tuple[str, ...] = ("KXBTC15M", "KXETH15M", "KXSOL15M")
DEFAULT_D3_BACKFILL_ARCTIC_DIR = "arctic-backfill"


def resolve_t0008_markets(store: Any, series: Sequence[str] = T0008_SERIES) -> Tuple[str, ...]:
    """Every market ticker ``store`` holds resolutions for, under the tracked series.

    Split out from :func:`t0008_symbols` so a test can hand this a
    ``MemoryStore`` directly, with no store-opening side effect at all — the
    same seam ``districts.d3.universe.D3Universe`` uses for the live channels,
    applied here to the backfill registry. Not filtered to any particular
    time window: ``kalshi_resolutions_hist`` only ever holds what a backfill
    run actually fetched (D-174), so "every ticker the store has" and "every
    ticker inside the backfilled window" are the same set in practice. A run
    whose declared ``--data-end`` is narrower than the store's full backfill
    would see a few extra, since-resolved names in its printed universe count
    that it never actually reads a row for — harmless (``funnel.data.
    resolve_feeds`` only complains about a DECLARED symbol with no feed, never
    about one with no rows inside the window) and flagged for the integrator
    (D-183) rather than solved here, because doing better requires
    :class:`TributeBinding`'s resolver to see the run's start as well as its
    end, which no binding needs today.
    """
    from cornucopia.kalshi.backfill_schemas import CHANNEL_KALSHI_RESOLUTIONS_HIST
    from districts.d3.universe import series_of

    seen: Dict[str, None] = {}
    for venue, symbol in store.list_feeds(CHANNEL_KALSHI_RESOLUTIONS_HIST):
        if series_of(symbol) in series:
            seen.setdefault(symbol, None)
    return tuple(sorted(seen))


def t0008_symbols(asof: Optional[pd.Timestamp] = None) -> Tuple[str, ...]:
    """The :data:`SymbolResolver` a real run calls: opens the backfill store itself.

    ``asof`` is accepted (the :class:`TributeBinding` contract requires it)
    but not used to filter: see :func:`resolve_t0008_markets` on why the
    store's own contents already are the window. Imports are local so
    ``BINDINGS`` stays importable on a machine with no ``arctic-backfill``
    library on disk (CI, this track's own container) — only calling this
    resolver requires it, exactly the ``d2_universe_symbols`` pattern.
    """
    from cornucopia.loaders.store import ArcticStore

    repo_root = Path(__file__).resolve().parents[1]
    store = ArcticStore(f"lmdb://{repo_root / 'data' / DEFAULT_D3_BACKFILL_ARCTIC_DIR}")
    return resolve_t0008_markets(store)


def _t0008() -> TributeBinding:
    """H8's longshot-fade limb on the 15-minute crypto series (District 3).

    ``lead_minutes (8)``, ``band_lo (85)``, ``band_hi (93)`` are the numbers
    ``tributes/calibration/T-0008-kalshi-15m-favourite.md`` states in its
    ``entry_rules``, copied. Sizing is fixed at 1 contract (RULES Amendment 7
    clause 2's cap, not a swept axis — the manifest declares
    ``fixed_contracts_draft_v1``).

    **The fill and settlement model is Amendment 7's, not the Arena's
    continuous cost stack** — ``costs.d3_settlement.settle_order``, applied by
    the funnel's D3 run path rather than ``arena.engine.Engine``'s injected
    ``CostModel``. So this binding, unlike T-0002/T-0007, carries no
    ``cost_params``: there is no ``AssetCostParams``-shaped object to hand
    ``sweep.adapter.arena_cost_model`` that would not misrepresent Amendment
    7's flat surcharge-and-cap fill as a spread/impact curve. ``cost_basis``
    below is the one sentence RULES §3 requires recorded per run; the sweep
    itself runs through ``funnel.d3_sweep.D3SettlementSweepRunner`` (D-203),
    selected by ``sweep_kind="d3_settlement"``.

    **The universe is resolved, not declared** (this is why T-0008 sat in
    ``UNBOUND``): unlike D1's three named symbols, the tradeable set is every
    market ticker the backfill actually recorded settlements for under the
    tracked series (:func:`t0008_symbols`), read from the store the way
    D2's CRSP membership is (``symbol_resolver``), not frozen into this file.
    """

    def factory(params: Mapping[str, Any], symbols: Sequence[str]) -> Any:
        from tributes.calibration.kalshi_15m_favourite import KalshiFavouriteStrategy

        return per_symbol(
            lambda symbol: KalshiFavouriteStrategy(
                symbol,
                lead_minutes=int(params["lead_minutes"]),
                band_lo=int(params["band_lo"]),
                band_hi=int(params["band_hi"]),
            ),
            symbols,
        )

    def store() -> Any:
        from cornucopia.loaders.store import ArcticStore

        repo_root = Path(__file__).resolve().parents[1]
        return ArcticStore(f"lmdb://{repo_root / 'data' / DEFAULT_D3_BACKFILL_ARCTIC_DIR}")

    from cornucopia.kalshi.backfill_schemas import (
        BACKFILL_SCHEMAS,
        CHANNEL_KALSHI_CANDLES,
        CHANNEL_KALSHI_RESOLUTIONS_HIST,
    )

    return TributeBinding(
        tribute_id="T-0008",
        universe_key="kalshi_15m_crypto_series",
        symbol_resolver=t0008_symbols,
        signal_channels=(CHANNEL_KALSHI_CANDLES,),
        pricing_channels=(CHANNEL_KALSHI_RESOLUTIONS_HIST,),
        registered_params={"lead_minutes": 8.0, "band_lo": 85.0, "band_hi": 93.0},
        integer_params=("lead_minutes", "band_lo", "band_hi"),
        implementation="tributes.calibration.kalshi_15m_favourite.KalshiFavouriteStrategy",
        strategy_factory=factory,
        schemas=BACKFILL_SCHEMAS,
        store_factory=store,
        cost_basis=(
            "RULES Amendment 7 (D-179): entry at the favourite's YES/NO ask close "
            "(kalshi_candles) plus "
            "1 cent, at most 1 contract per market, from costs.d3_settlement — never "
            "arena.costs.AggregateCostModel's spread/impact curve. Settlement credited "
            "from kalshi_resolutions_hist at the venue's own known_ts; fee from "
            "costs.fees.kalshi_trade_fee_usd at the price actually paid."
        ),
        sizing="fixed_contracts_draft_v1 — 1 contract per entry (Amendment 7's cap), never swept",
        notes=(
            "Reads kalshi_candles (BACKFILL_SCHEMAS), Kalshi's own backfilled "
            "1-minute top-of-book history (D-174) — never the live kalshi_book/"
            "kalshi_trades channels a poller writes.",
            "The universe is every market ticker kalshi_resolutions_hist holds under "
            "KXBTC15M/KXETH15M/KXSOL15M (T0008_SERIES), resolved at run time from the "
            "store (t0008_symbols) — never frozen into this file.",
            "The sweep runs through funnel.d3_sweep.D3SettlementSweepRunner (D-203), "
            "not the Arena engine: the strategy replays kalshi_candles only, each "
            "order is priced by costs.d3_settlement.settle_order, and one row of the "
            "returns matrix is one UTC day of settled P&L over capital at risk.",
        ),
        sweep_kind="d3_settlement",
    )


#: Tribute id -> binding. Two entries: D-111 fixed H2/T-0002 as the first
#: tribute to be judged, and D-159/D-160 made H7/T-0007 the first that needs
#: no recorder. Round 19 (D-183) added H8/T-0008 as the first District 3
#: tribute, runnable through feed resolution under RULES Amendment 7 (D-179);
#: see its docstring on what "runnable" does and does not mean yet. A binding
#: is a methodological commitment (it fixes the grid, and the grid is
#: trials), so it is made one tribute at a time, when that tribute is the one
#: about to run.
BINDINGS: Dict[str, TributeBinding] = {"T-0002": _t0002(), "T-0007": _t0007(), "T-0008": _t0008()}

#: Why the rest of the implemented slate has no binding. These are data facts,
#: not TODOs: each names the feed that does not exist yet. Sourced from
#: ``tributes/__init__.py``'s own slate-accounting table.
UNBOUND: Dict[str, str] = {
    "T-0001": (
        "H1 cross-sectional funding carry needs a FUNDING feed. Kraken spot has no "
        "funding; the perp connector is ~Phase 4 (D-036). D-111 also settled that H1 "
        "cannot be the first tribute."
    ),
    "T-0004": (
        "H3 liquidation-cascade reversal is implemented and reads only trade prints, "
        "so it is technically runnable on the recorded tape — but no binding is "
        "written, because writing one fixes its sweep grid and therefore spends "
        "trials. Add it here when that tribute is the one about to run."
    ),
    "T-0006": (
        "H8's longshot-fade limb needs SETTLEMENT OUTCOMES. The Kalshi poller records "
        "books and trades; kalshi_resolutions is a young channel and the archive holds "
        "no settled series long enough to measure calibration against. A calibration "
        "edge is a claim about how often longshots actually resolve YES, and that "
        "number cannot be computed from prices alone."
    ),
    "T-0005": (
        "H4 cross-venue lead-lag needs a SECOND venue's feed. We record Kraken only "
        "(D-036); H4 was registered expecting a null after fees, and measuring that "
        "null needs the Binance signal tap that does not exist yet."
    ),
}


def binding_for(frontmatter: Mapping[str, Any]) -> TributeBinding:
    """The binding for a validated manifest, or a specific refusal.

    Raises :class:`NoBindingError` naming what is missing — never returns a
    partial or improvised binding. A gauntlet run over a strategy nobody
    deliberately wired is a number about nothing.
    """
    tribute_id = str(frontmatter.get("id", ""))
    binding = BINDINGS.get(tribute_id)
    if binding is None:
        reason = UNBOUND.get(tribute_id)
        if reason is None:
            reason = (
                "no binding is written for it. A binding names the strategy class, the "
                "channels it reads, and the registered parameter point whose ±50% "
                "surface becomes the sweep — see funnel/bindings.py."
            )
        raise NoBindingError(
            f"{tribute_id or '<no id>'} cannot be run by this funnel: {reason}\n"
            f"Bound today: {sorted(BINDINGS)}."
        )
    binding.check_manifest(frontmatter)
    return binding


__all__ = [
    "BINDINGS",
    "GRID_STEPS",
    "NoBindingError",
    "SymbolResolver",
    "T0008_SERIES",
    "TributeBinding",
    "UNBOUND",
    "UNIVERSE_PREVIEW",
    "binding_for",
    "d2_universe_symbols",
    "per_symbol",
    "resolve_t0008_markets",
    "t0008_symbols",
]
