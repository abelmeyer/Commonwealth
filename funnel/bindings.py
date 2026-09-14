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

Tributes with no binding are named here with the reason, because "we have not
wired it" and "it cannot be run" are different facts and the operator needs
the second one.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

from cornucopia.recorder import schemas as S
from gamemaker.plateau import SPAN, perturbation_grid
from sweep.grid import ParameterGrid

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
    symbols: Tuple[str, ...]
    signal_channels: Tuple[str, ...]
    pricing_channels: Tuple[str, ...]
    registered_params: Mapping[str, float]
    integer_params: Tuple[str, ...]
    implementation: str
    #: ``(params, symbols) -> arena Strategy``. Called once per sweep cell.
    strategy_factory: Callable[[Mapping[str, Any], Sequence[str]], Any] = field(repr=False)
    #: What the manifest's ``sizing`` field names, restated so the record says
    #: what was actually run rather than only what was declared.
    sizing: str = ""
    notes: Tuple[str, ...] = ()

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
                f"({', '.join(self.symbols)}). A universe change is a "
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
        symbols=("BTC-USD", "ETH-USD", "SOL-USD"),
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


#: Tribute id -> binding. One entry, deliberately: D-111 fixed H2/T-0002 as the
#: first tribute to be judged, and a binding is a methodological commitment (it
#: fixes the grid, and the grid is trials) best made one tribute at a time,
#: when that tribute is the one about to run.
BINDINGS: Dict[str, TributeBinding] = {"T-0002": _t0002()}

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
    "T-0008": (
        "H8's longshot-fade limb on the 15-minute crypto series needs TAPE that does "
        "not exist yet: KXBTC15M/KXETH15M/KXSOL15M joined the recording universe in "
        "D-162 (2026-09-14), and the manifest's settled_positions_below floor is 500 "
        "in-band settlements — days of recording, not hours. Bind it when the census "
        "(tools/kalshi_15m_calibration.py) shows the floor is reachable."
    ),
    "T-0007": (
        "H7 short-term reversal is implemented and its data exists — CRSP daily bars, "
        "pulled by districts/d2/bars_loader.py — but a binding cannot yet express its "
        "universe. TributeBinding.symbols is a frozen tuple, and funnel/assembly.py "
        "iterates and prints it; District 2's universe is point-in-time and thousands "
        "of names deep, so freezing a name list into the pre-registration would both "
        "misstate the tribute and defeat districts/d2/universe_loader.py's whole "
        "purpose (the name set must be resolved at each decision date, delisted names "
        "included). Binding it needs symbols resolved from a PITUniverse at run time. "
        "That is a deliberate design step, and it spends trials the moment it lands, "
        "so it waits until H7 is the tribute about to run."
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
    "TributeBinding",
    "UNBOUND",
    "binding_for",
    "per_symbol",
]
