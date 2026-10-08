"""Building the real dependencies :class:`funnel.runner.TributeFunnel` demands.

``TributeFunnel`` takes an ``audit_client``, a ``sweep_runner``, a ``registry``
and a ``config`` and asks no questions about where they came from. This module
answers that question once, for a real tribute on real recorded data, and it is
where every honest refusal in the run lives.

The order of resolution is the design, not an implementation detail. Each step
is placed so that the cheapest, most irreversible-if-wrong thing fails first:

1. **The manifest**, through ``intake.manifest.load_and_validate`` — the same
   linter intake uses. No mechanism, no entry.
2. **The binding** (:mod:`funnel.bindings`) — which code the document names,
   and the ±50% surface its registered parameters imply.
3. **The holdout boundary and the readable window** (:mod:`funnel.data`) — a
   manifest with no crystallized snapshot stops here. RULES §1.
4. **The trial counter**, read before anything else touches data. CLAUDE.md is
   unconditional: if MLflow is down, do not run experiments. A run that
   discovered this after the sweep would have produced results the counter
   never saw, which is the one failure that quietly invalidates every DSR the
   project will ever report.
5. **The step-1 audit client** — a *human* decision (which model, whose
   credentials) that ``llmclients.build_client`` refuses to make on its own.
   Resolved before the funnel is constructed, so the refusal lands before any
   trial is spent.
6. **The data**, loaded through the clamped loader.

The registry is constructed inside :func:`plan`, never at import and never in
a dataclass default — D-112: a definition that needs live infrastructure to be
*described* breaks every machine that only wants to describe it.

Nothing here substitutes a fake for anything. If a dependency cannot be built,
the exception it raised is the answer.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from costs.aggregate import DEFAULT_ASSET_PARAMS
from cornucopia.recorder import schemas as S
from cornucopia.trials import TrialRegistry
from intake.manifest import ValidatedManifest, load_and_validate
from prosecutor.dossier import CostReport
from sweep.adapter import arena_cost_model
from sweep.grid import ParameterGrid

from funnel.bindings import UNIVERSE_PREVIEW, TributeBinding, binding_for
from funnel.data import DataUnavailable, LoadedData, load_for_tribute, readable_window
from funnel.errors import TrialCounterUnavailable
from funnel.runner import FunnelConfig, TributeFunnel
from funnel.sweeps import ArenaSweepRunner, SweepRunner

#: What the Arena actually charges and how it actually fills, named for the
#: record. RULES §3 fixes the admissible cost basis per district and requires
#: it documented per run — this string is that documentation, and it is
#: deliberately specific about the fill model, because ``sweep.SweepHarness``
#: constructs its Engine without one and therefore takes the Arena's default:
#: ``ImmediateFillModel``, which fills every order unconditionally. That is the
#: optimistic bound (``arena.spread`` reports the disagreement), it is NOT the
#: recorded-L2 fill simulation RULES §3 names for D1, and a run must say so
#: rather than let "recorded L2" be inferred from the cost side alone.
#: District 1's cost basis: parameters measured from our own recorded tape.
D1_COST_BASIS = "costs.aggregate (fees + measured spread + sqrt-impact, recorded-L2-calibrated)"
#: True of every district: the Arena fills at the touch, which is the optimistic bound.
FILL_MODEL_CAVEAT = (
    "arena ImmediateFillModel — fills are the optimistic bound, not L2 queue "
    "simulation (RULES §3 caveat, D-114)"
)
# The District 1 sentence, unchanged for T-0002; a binding with its own
# ``cost_basis`` (District 2) gets its own sentence from ``RunPlan.slippage_model``,
# because recording "recorded-L2-calibrated" against a CRSP panel would be false.
SLIPPAGE_MODEL = f"{D1_COST_BASIS} with {FILL_MODEL_CAVEAT}"

DEFAULT_STARTING_CASH = 1_000_000.0


# ---------------------------------------------------------------------------
# The one decision code must not make
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuditGate:
    """Whether SPEC §8 step 1 can run, and what is missing if it cannot.

    This object never holds a client. It reports; :func:`build_audit_client`
    is the only thing that constructs, and it constructs only the real one.
    """

    ready: bool
    tier: str
    model: str
    refusal: Optional[str] = None

    def describe(self) -> List[str]:
        if self.ready:
            return [
                f"step-1 audit      : LIVE — {self.tier} tier, model {self.model}",
                "                    (one completion call; cost lands in ledger/)",
            ]
        return [
            f"step-1 audit      : NOT CONFIGURED — {self.tier} tier would use {self.model}",
            f"                    {self.refusal}",
        ]


def audit_gate(config: Optional[Any] = None) -> AuditGate:
    """Report whether a live step-1 audit client can be built. Builds nothing."""
    from llmclients import AnthropicClientConfig, ModelTier, is_live_enabled

    resolved = config or AnthropicClientConfig()
    tier = ModelTier.CHEAP  # SPEC §17: the cheap tier serves the audits checklist.
    model = resolved.model_for(tier)
    if is_live_enabled(resolved):
        return AuditGate(ready=True, tier=tier.value, model=model)
    return AuditGate(
        ready=False,
        tier=tier.value,
        model=model,
        refusal=(
            "live Anthropic calls are OFF (LLMCLIENTS_LIVE_ENABLED is not true). "
            "Which model audits a tribute, and on whose credentials, is a human "
            "decision this code will not make for you."
        ),
    )


def build_audit_client(config: Optional[Any] = None) -> Any:
    """The real SPEC §8 step-1 client, or the loud refusal ``llmclients`` raises.

    Deliberately a one-line pass-through to ``llmclients.build_client``: the
    live-call flag is enforced in exactly one place in this repository, and
    adding a second decision point here — a default model, a fallback, a
    "skip the audit" branch — is the single worst change anyone could make to
    the gauntlet. A run that silently skipped its own first gate would report
    a verdict that no model ever looked at.
    """
    from llmclients import ModelTier, build_client

    return build_client(ModelTier.CHEAP, config=config)


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GitState:
    """The commit a trial is tagged with, and whether it describes the run."""

    sha: str
    dirty_paths: Tuple[str, ...] = ()

    @property
    def dirty(self) -> bool:
        return bool(self.dirty_paths)


def git_state(repo: Optional[Path] = None) -> GitState:
    """The short HEAD sha plus any uncommitted tracked changes.

    ``git_sha`` is a mandatory trial tag ("a trial must be reproducible from a
    commit" — ``cornucopia.trials``), so a repository that cannot answer is a
    refusal. A *dirty* tree is reported rather than refused: the sha is still
    the honest best answer, and the run says out loud that it does not fully
    describe what ran.
    """
    root = Path(repo) if repo is not None else Path(__file__).resolve().parents[1]
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=str(root), text=True
        ).strip()
        status = subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=str(root),
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            f"could not read the git commit for {root}: {exc}. Every trial is tagged "
            "with the sha it ran at (cornucopia.trials), so a run that cannot name "
            "its commit is a result nobody can reproduce."
        ) from exc
    dirty = tuple(line[3:] for line in status.splitlines() if line.strip())
    return GitState(sha=sha, dirty_paths=dirty)


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunPlan:
    """Everything a real gauntlet run would be made of, resolved and inspectable.

    Producing one of these spends nothing: it reads the manifest, reads the
    trial counter, reads recorded data inside the holdout boundary, and builds
    no MLflow run. :meth:`build_funnel` is the step that crosses into
    irreversible territory, and it is a separate call for exactly that reason.
    """

    validated: ValidatedManifest
    binding: TributeBinding
    data: LoadedData
    grid: ParameterGrid
    registry: TrialRegistry
    trials_before: int
    audit: AuditGate
    git: GitState
    label_horizon_bars: Optional[int]
    horizon_note: str
    reference_prices: Mapping[str, float]
    with_book: bool = False
    starting_cash: float = DEFAULT_STARTING_CASH

    # -- reading -----------------------------------------------------------

    @property
    def frontmatter(self) -> Mapping[str, Any]:
        return self.validated.frontmatter

    @property
    def tribute_id(self) -> str:
        return self.validated.tribute_id

    @property
    def family(self) -> str:
        return str(self.frontmatter["family"])

    @property
    def district(self) -> str:
        return str(self.frontmatter["district"])

    @property
    def planned_cells(self) -> int:
        return len(self.grid)

    @property
    def ready(self) -> bool:
        return self.audit.ready

    def blockers(self) -> List[str]:
        """What still stands between this plan and a real run."""
        items: List[str] = []
        if not self.audit.ready:
            items.append(
                "the SPEC §8 step-1 audit has no model: set ANTHROPIC_API_KEY and "
                "LLMCLIENTS_LIVE_ENABLED=true in .env (a human decision — see "
                "docs/first-trial-runbook.md step 5)"
            )
        return items

    # -- construction ------------------------------------------------------

    def cost_model(self) -> Any:
        """The REAL cost stack, wired to this window's reference prices.

        ``sweep.adapter.arena_cost_model`` needs a USD reference price per
        asset to turn an order's size in units into the notional
        ``costs.aggregate`` prices impact and fee tiers against. The median
        traded price over the readable window is used. It is an approximation
        and the adapter says so: fees and spread are size-independent bps, so
        the only terms it moves are the sqrt-impact and the fee-tier lookup.
        """
        symbols = [s for s in self.binding.symbols]
        if self.binding.cost_params is not None:
            # The binding names its cost basis (District 2, RULES §3 D2); the
            # refusal below still fires for any resolved name it left out.
            params = dict(self.binding.cost_params(symbols))
        else:
            params = {s: DEFAULT_ASSET_PARAMS[s] for s in symbols if s in DEFAULT_ASSET_PARAMS}
        missing = [s for s in symbols if s not in params]
        if missing:
            raise KeyError(
                f"costs.aggregate has no calibrated parameters for {missing}; refusing "
                "to price fills for an asset whose costs were never measured or "
                "guessed (RULES §3)"
            )
        no_price = [s for s in symbols if s not in self.reference_prices]
        if no_price:
            raise KeyError(
                f"no reference price for {no_price} in the readable window — the cost "
                "model cannot convert order size into notional without one"
            )
        return arena_cost_model(
            {symbol: params[symbol] for symbol in symbols},
            {symbol: self.reference_prices[symbol] for symbol in symbols},
        )

    def slippage_model(self) -> str:
        """The cost sentence this run records — the binding's own when it has one."""
        if self.binding.cost_basis:
            return f"{self.binding.cost_basis} with {FILL_MODEL_CAVEAT}"
        return SLIPPAGE_MODEL

    def cost_basis_lines(self) -> List[str]:
        """RULES §3 D2 "documented per run": the parameter sets actually used, rendered."""
        if self.binding.cost_params is None:
            return []
        symbols = list(self.binding.symbols)
        params = self.binding.cost_params(symbols)
        counted: Dict[str, Tuple[Any, int]] = {}
        for symbol in symbols:
            prm = params.get(symbol)
            if prm is None:
                continue
            key = repr(prm)
            counted[key] = (prm, counted.get(key, (prm, 0))[1] + 1)
        lines = []
        for prm, n in counted.values():
            g = lambda name: getattr(prm, name, float("nan"))  # noqa: E731
            lines.append(
                f"  params ({n:,} name{'s' if n != 1 else ''}): venue={getattr(prm, 'venue', '?')} "
                f"spread {g('spread_bps_median')}±{g('spread_bps_std')} bps, "
                f"sigma_daily {g('sigma_daily')}, adv {g('adv_usd'):,.0f} USD, "
                f"fees maker {g('maker_fee_bps')} / taker {g('taker_fee_bps')} bps"
            )
        return lines

    def sweep_runner(self) -> SweepRunner:
        """The real sweep: the declared grid, through the Arena, on this data.

        Every cell is registered with the trial counter before the first one
        executes — that ordering is ``sweep.SweepHarness``'s, not re-implemented
        here, and it is why this object is only ever built for a real run.
        A hold-to-settlement District 3 binding (``sweep_kind ==
        "d3_settlement"``) runs through ``funnel.d3_sweep`` instead, which keeps
        the same ordering and never builds the Arena cost model (D-203).
        """
        if self.binding.sweep_kind == "d3_settlement":
            from funnel.d3_sweep import D3SettlementSweepRunner

            return D3SettlementSweepRunner(
                grid=self.grid,
                strategy_factory=self.binding.strategy_factory,
                symbols=list(self.binding.symbols),
                frames=self.data.frames,
                registry=self.registry,
                tribute_id=self.tribute_id,
                family=self.family,
                district=self.district,
                git_sha=self.git.sha,
                regime_labels=None,  # see describe(): the Observatory has no labels here
            )
        if self.binding.sweep_kind != "arena":
            raise ValueError(f"unknown sweep_kind {self.binding.sweep_kind!r} on the binding")
        return ArenaSweepRunner(
            grid=self.grid,
            strategy_factory=lambda params: self.binding.strategy_factory(
                params, list(self.binding.symbols)
            ),
            frames=self.data.frames,
            cost_model=self.cost_model(),
            registry=self.registry,
            tribute_id=self.tribute_id,
            family=self.family,
            district=self.district,
            git_sha=self.git.sha,
            label_horizon_bars=self.label_horizon_bars,
            embargo_bars=self.label_horizon_bars,
            regime_labels=None,  # see describe(): the Observatory has no labels here
            starting_cash=self.starting_cash,
        )

    def funnel_config(self, **overrides: Any) -> FunnelConfig:
        """The run's cost basis and benchmark, reported honestly or not at all.

        ``gross_edge_bps``/``cost_bps``/``capacity_estimate_usd`` and the
        benchmark are left unset because this run does not measure them, and
        ``prosecutor.charges`` treats each absence as the specific charge it
        is. Filling in a plausible number here would disarm the prosecution
        for free, which is the one thing the dossier translation exists to
        prevent.
        """
        params: Dict[str, Any] = {
            "git_sha": self.git.sha,
            "costs": CostReport(net_of_costs=True, slippage_model=self.slippage_model()),
            "extra_audit_context": {
                "data_window": f"{self.data.window.start} .. {self.data.window.end}",
                "n_events": self.data.n_events,
                "planned_sweep_cells": self.planned_cells,
                "trials_in_scope_before_run": self.trials_before,
                "fill_model": self.slippage_model(),
            },
        }
        params.update(overrides)
        return FunnelConfig(**params)

    def build_funnel(self, audit_client: Any, **config_overrides: Any) -> TributeFunnel:
        """Assemble the funnel itself. Nothing is registered until ``.run()``."""
        return TributeFunnel(
            self.validated.manifest_path,
            audit_client=audit_client,
            sweep_runner=self.sweep_runner(),
            registry=self.registry,
            config=self.funnel_config(**config_overrides),
        )

    # -- the operator's read ----------------------------------------------

    def describe(self) -> str:
        """The plain-language account of what a real run would do."""
        fm = self.frontmatter
        lines: List[str] = [
            f"tribute           : {self.tribute_id}  ({fm.get('name')})",
            f"manifest          : {self.validated.manifest_path}",
            f"district / family : {self.district} / {self.family}"
            "    (the DSR pools trials by this pair — RULES §2)",
            f"status at entry   : {fm.get('status')}",
            f"implementation    : {self.binding.implementation}",
            f"sizing            : {self.binding.sizing}",
            "",
            "THE DATA IT WOULD READ",
        ]
        lines.extend("  " + line for line in self.data.window.describe())
        # A resolved universe is hundreds to thousands of names; the count and
        # a preview are what an operator can read, and the per-feed rows below
        # are summarised the same way past the same limit.
        lines.append(f"  universe          : {self.binding.describe_universe()}")
        feeds = sorted(self.data.rows.items())
        for (channel, venue, symbol), n in feeds[:UNIVERSE_PREVIEW]:
            role = "signal" if channel in self.binding.signal_channels else "pricing"
            lines.append(f"  {channel:<10} {venue}.{symbol:<9} {n:>9,} rows   [{role}]")
        if len(feeds) > UNIVERSE_PREVIEW:
            rest = feeds[UNIVERSE_PREVIEW:]
            lines.append(
                f"  ... and {len(rest):,} more feed(s) holding "
                f"{sum(n for _, n in rest):,} rows between them"
            )
        lines.append(f"  events on the shared clock : {self.data.n_events:,}")
        lines.append(f"  median gap between events  : {self.data.median_spacing()}")
        if self.with_book:
            lines.append(
                "  --with-book: the L2 book is in the replayed clock. Positions are "
                "marked at an L2 mid rather than the last trade, at the cost that "
                "book rows outnumber trade prints by ~100x, so most rows of the "
                "returns matrix come from wherever the book was busiest."
            )
        else:
            lines.append(
                "  clock: the signal's own channels only. One row per event the "
                "strategy could have acted on; positions marked at the last trade. "
                "(--with-book adds L2 depth and changes what a bar means.)"
            )
        lines.append("")
        lines.append("THE SWEEP IT WOULD RUN")
        lines.append(
            f"  {self.planned_cells} cell(s) — the SPEC §8 step-6 sensitivity surface: "
            f"±50% on every registered parameter"
        )
        for name, value in sorted(self.binding.registered_params.items()):
            axis = sorted({cell[name] for cell in self.grid})
            lines.append(f"    {name:<12} registered {value}  ->  swept over {axis}")
        lines.append(
            f"  EVERY cell is a trial. This run would add {self.planned_cells} to the "
            f"{self.family}/{self.district} counter, permanently."
        )
        lines.append(
            f"  trials in scope now        : {self.trials_before}  "
            f"-> {self.trials_before + self.planned_cells} after the run"
        )
        lines.append(
            "  (that number is the DSR denominator: the more strategies we have ever "
            "tried, the higher the bar this one must clear)"
        )
        lines.append("")
        lines.append("PURGED CV / LABEL HORIZON (SPEC §8 step 2)")
        lines.append(f"  {self.horizon_note}")
        lines.append("")
        lines.append("WHAT WOULD NOT BE MEASURED")
        if self.label_horizon_bars is None:
            lines.append(
                "  purged CV (step 2): NOT RUN — see the label-horizon note above. The "
                "gate reports NOT_RUN, steps 3-4 then judge the in-sample series, and "
                "the verdict says so in as many words."
            )
        lines.append(
            "  regime splits (step 5): NOT RUN — the Observatory publishes no regime "
            "label for this window, and inventing one would be a judgment nobody made. "
            "The gate reports NOT_RUN and stays a graduation blocker."
        )
        lines.append(
            "  benchmark / beta: NOT REPORTED — no benchmark series is wired, so the "
            "Prosecutor will charge the absence rather than be handed a number."
        )
        lines.append(
            "  gross edge and cost in bps: NOT REPORTED — this run does not decompose "
            "them, and the Prosecutor charges that too."
        )
        lines.append("")
        lines.append("COST BASIS (RULES §3)")
        lines.append(f"  {self.slippage_model()}")
        lines.extend(self.cost_basis_lines())
        # Trades give a median print; a bar channel (District 2) gives a median close.
        reference_label = (
            "median trade in window"
            if S.CHANNEL_TRADES in (*self.binding.signal_channels, *self.binding.pricing_channels)
            else "median close in window"
        )
        priced = [s for s in self.binding.symbols if s in self.reference_prices]
        unpriced = [s for s in self.binding.symbols if s not in self.reference_prices]
        for symbol in priced[:UNIVERSE_PREVIEW]:
            lines.append(
                f"  {symbol:<9} reference price {self.reference_prices[symbol]:,.2f} "
                f"USD/unit ({reference_label}; sizes impact and the fee tier only)"
            )
        if len(priced) > UNIVERSE_PREVIEW:
            lines.append(f"  ... and {len(priced) - UNIVERSE_PREVIEW:,} more with a reference price")
        if unpriced:
            preview = ", ".join(unpriced[:UNIVERSE_PREVIEW])
            more = f", ... (+{len(unpriced) - UNIVERSE_PREVIEW:,} more)" if len(unpriced) > UNIVERSE_PREVIEW else ""
            lines.append(
                f"  {len(unpriced):,} symbol(s) with reference price UNKNOWN — no trade "
                f"prints in the window to take a median of: {preview}{more}"
            )
        lines.append("")
        lines.append("PROVENANCE")
        lines.append(f"  git sha           : {self.git.sha}")
        if self.git.dirty:
            lines.append(
                "  ⚠️  the working tree has uncommitted changes, so this sha does NOT "
                "fully describe what would run:"
            )
            lines.extend(f"      {path}" for path in self.git.dirty_paths[:10])
            if len(self.git.dirty_paths) > 10:
                lines.append(f"      ... and {len(self.git.dirty_paths) - 10} more")
        lines.append("")
        lines.extend(self.audit.describe())
        for note in self.binding.notes:
            lines.append(f"note              : {note}")
        return "\n".join(lines)


def plan(
    manifest_path: Any,
    *,
    store: Any = None,
    arctic_uri: Optional[str] = None,
    registry: Optional[TrialRegistry] = None,
    data_start: Optional[Any] = None,
    data_end: Optional[Any] = None,
    venue: Optional[str] = None,
    with_book: bool = False,
    llm_config: Optional[Any] = None,
    starting_cash: float = DEFAULT_STARTING_CASH,
    repo: Optional[Path] = None,
) -> RunPlan:
    """Resolve every dependency of a real run without spending anything.

    ``store`` is the data backend (the ``cornucopia.loaders.store`` contract).
    When it is not injected, the binding decides: a binding with its own
    ``store_factory`` (District 2's file-backed panel) supplies it, and every
    other tribute gets the recorder's store at ``arctic_uri`` — opened lazily,
    so it stays step 6 in the refusal order above. ``registry`` is constructed
    here when not injected — on first use, never at import (D-112).
    """
    validated = load_and_validate(manifest_path)
    frontmatter = validated.frontmatter
    binding = binding_for(frontmatter)
    window = readable_window(frontmatter, start=data_start, end=data_end)

    registry = registry if registry is not None else _build_registry()
    trials_before = _read_counter(registry, str(frontmatter["family"]), str(frontmatter["district"]))

    gate = audit_gate(llm_config)
    git = git_state(repo)

    # Step 6. The universe is pinned to the window's end and resolved here —
    # the first (and, cached, the only) read of a point-in-time membership
    # table — and the store is chosen; both are "no data on this machine"
    # refusals when they fail, and they are the last refusals, after every
    # cheaper one above has had its turn.
    binding = binding.at(window.end)
    symbols = _resolve_universe(binding)
    store = _store_for(binding, store, arctic_uri)

    # A settlement sweep must read its pricing channel (the resolutions it is
    # credited from) whatever --with-book says; without it every position
    # would be marked "unresolved" (D-203).
    settles = binding.sweep_kind == "d3_settlement"
    data = load_for_tribute(
        store,
        frontmatter,
        channels=binding.channels(with_book or settles),
        symbols=symbols,
        window=window,
        venue=venue,
        signal_channels=binding.signal_channels,
        schemas=binding.schemas,
    )
    if binding.sweep_kind == "d3_settlement":
        # D-203: that runner's matrix is one row per UTC day, not the event
        # clock, and a position lives inside one 15-minute market.
        from funnel.d3_sweep import D3_LABEL_HORIZON_ROWS

        bars, note = D3_LABEL_HORIZON_ROWS, (
            f"{frontmatter['horizon']}: one row of this district's returns matrix is "
            "one UTC day of settled P&L (funnel.d3_sweep); a position lives inside "
            "one 15-minute market, so its label spans at most one day boundary — "
            f"purged and embargoed by {D3_LABEL_HORIZON_ROWS} row."
        )
    else:
        bars, note = data.horizon_in_bars(str(frontmatter["horizon"]))

    return RunPlan(
        validated=validated,
        binding=binding,
        data=data,
        grid=binding.grid(),
        registry=registry,
        trials_before=trials_before,
        audit=gate,
        git=git,
        label_horizon_bars=bars,
        horizon_note=note,
        reference_prices=dict(data.reference_prices),
        with_book=with_book,
        starting_cash=starting_cash,
    )


def _resolve_universe(binding: TributeBinding) -> Tuple[str, ...]:
    """The names this run trades, or the refusal ``funnel.run`` knows how to print.

    A resolver reads a machine-local membership table (D-142); on a machine
    without one it raises ``FileNotFoundError`` naming the loader command.
    That is exactly a :class:`funnel.data.DataUnavailable` — there is no
    universe to read on this machine — and it is re-raised as one so the CLI
    reports NO DATA with the fix rather than a traceback.
    """
    try:
        return binding.symbols
    except FileNotFoundError as exc:
        raise DataUnavailable(
            f"{binding.tribute_id}'s universe could not be resolved on this machine: "
            f"{exc}. Nothing ran and no trial was spent."
        ) from exc


def _store_for(binding: TributeBinding, store: Any, arctic_uri: Optional[str]) -> Any:
    """The store this run reads: injected, the binding's own, or the recorder's."""
    if store is not None:
        return store
    if binding.store_factory is None:
        return build_store(arctic_uri)
    if arctic_uri is not None:
        raise DataUnavailable(
            f"{binding.tribute_id}'s binding supplies its own data store (its channels "
            f"{list(binding.signal_channels)} are not recorder channels), so --arctic-uri "
            f"{arctic_uri!r} does not apply to it. Drop the flag."
        )
    try:
        return binding.store_factory()
    except FileNotFoundError as exc:
        raise DataUnavailable(
            f"{binding.tribute_id}'s data is not on this machine: {exc}. Nothing ran and "
            "no trial was spent."
        ) from exc


def _build_registry() -> TrialRegistry:
    """Construct the trial counter, or refuse the run with the counter's reason.

    ``_read_counter`` below already turns an unreadable counter into a
    :class:`TrialCounterUnavailable`, but only once a registry EXISTS.
    Constructing one imports mlflow and resolves the tracking URI, and on a
    machine where mlflow is not installed — or where the configured URI cannot
    be resolved — that failed as a traceback out of ``cornucopia.trials``,
    several frames below anything ``funnel.run`` catches. The operator saw a
    stack trace where this module's contract promises a refusal, and "MLflow is
    down" is precisely the condition CLAUDE.md says must stop a run in words
    rather than in a crash.

    Same exception as an unreadable count on purpose: from the run's point of
    view "there is no counter" and "the counter would not answer" are one fact,
    and the funnel's response to both is identical — do not run experiments,
    fix MLflow first.
    """
    try:
        return TrialRegistry()
    except Exception as exc:  # noqa: BLE001 - any failure means there is no counter
        raise TrialCounterUnavailable(
            f"the MLflow trial counter could not be constructed: {type(exc).__name__}: "
            f"{exc}. CLAUDE.md: if MLflow is down, do not run experiments — fix MLflow "
            "first. The trial counter is sacred, and a sweep run while it is unreachable "
            "produces results N never saw, which lowers the bar for every tribute "
            "afterwards. Nothing ran and no trial was spent."
        ) from exc


def _read_counter(registry: TrialRegistry, family: str, district: str) -> int:
    """Read N, or refuse the run. Same contract as ``TributeFunnel._read_counter``.

    Read here as well as inside the funnel so that an unreachable MLflow stops
    the run at the plan stage — before any data is loaded and, more to the
    point, before an operator has watched a long load and concluded the run
    was under way.
    """
    try:
        return int(registry.trial_count(family=family, district=district))
    except Exception as exc:  # noqa: BLE001 - any failure means the counter is unreadable
        raise TrialCounterUnavailable(
            f"the MLflow trial counter could not be read for family={family!r} "
            f"district={district!r}: {type(exc).__name__}: {exc}. CLAUDE.md: if MLflow "
            "is down, do not run experiments — fix MLflow first. The trial counter is "
            "sacred, and a sweep run while it is unreachable produces results N never "
            "saw, which lowers the bar for every tribute afterwards."
        ) from exc


def _lmdb_path(uri: str) -> "Optional[Path]":
    """The directory an ``lmdb://`` URI points at, or ``None`` for any other."""
    return Path(uri[len("lmdb://"):]) if uri.startswith("lmdb://") else None


class LazyStore:
    """The recorded-data store, opened at FIRST USE rather than at build time.

    Two things depend on the lateness, and both are about telling the truth in
    the right order.

    **The refusal order this module documents is the one the operator sees.**
    ``funnel.run`` builds the store before it calls :func:`plan`, and an eager
    store put "this machine has no tape" in front of every refusal above it —
    an unregistered holdout, an unreadable trial counter, a manifest with no
    mechanism. Those are the answers the operator actually needs from a dry
    run, and they were unreachable on any machine that is not the recorder
    node. Opening at first use puts the store back where step 6 of the list
    above says it is: last.

    **A dry run must not create a store.** ``arcticdb.Arctic("lmdb://…")``
    CREATES the directory it is pointed at, so constructing one eagerly turned
    ``--dry-run`` — a command whose banner promises nothing is written — into
    the act of writing an empty ArcticDB store onto a laptop that should never
    have one. That is the same trap D-149 found in ``recorder.json``'s reader
    and fixed there the same way: check the directory BEFORE opening the
    library, because the alternative silently converts "we could not look" into
    "the recorder has never written".

    The surface is whatever :class:`cornucopia.loaders.store.ArcticStore`
    exposes; ``__getattr__`` forwards it rather than restating it, so a method
    added there needs no change here.
    """

    def __init__(self, uri: str) -> None:
        self._uri = uri
        self._store: Any = None

    @property
    def uri(self) -> str:
        return self._uri

    def open(self) -> Any:
        """The real store, opened once. Any failure to open is a refusal."""
        if self._store is None:
            self._store = _open_store(self._uri)
        return self._store

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):                      # never open for dunder/private probing
            raise AttributeError(name)
        return getattr(self.open(), name)

    def __repr__(self) -> str:                        # pragma: no cover - diagnostics
        state = "open" if self._store is not None else "not yet opened"
        return f"<LazyStore {self._uri!r} ({state})>"


def _open_store(uri: str) -> Any:
    """Open the recorded-data store, or refuse with a reason and a machine.

    Every failure here is a :class:`funnel.data.DataUnavailable`, because from
    the funnel's point of view they are all one fact — there is no tape to read
    on this machine — and a traceback out of a native library is not an answer
    an operator can act on.
    """
    from funnel.data import DataUnavailable

    if uri.startswith("tape://"):
        root = Path(uri[len("tape://"):])
        if not root.is_dir():
            raise DataUnavailable(
                f"there is no recorded tape at {root} on this machine, so there is no tape to "
                "run a gauntlet over. The recorder writes on the droplet (D-193); run this "
                "where the tape is. Nothing was created."
            )
        from cornucopia.loaders.store import TapeStore

        return TapeStore(root)
    path = _lmdb_path(uri)
    if path is not None and not path.is_dir():
        raise DataUnavailable(
            f"there is no recorded-data store at {path} on this machine, so there is no "
            "tape to run a gauntlet over. This is not an error to route around: the "
            "recorder writes on the droplet (D-053, D-144), and this command is truthful "
            "only where the store is.\n"
            "  * on the droplet: run it there, or point --arctic-uri at the store\n"
            "  * on the home node or CI: expected — nothing was created. Opening an "
            "lmdb URI CREATES the directory, so it was checked first rather than opened "
            "(the same trap D-149 fixed in recorder.json's reader)."
        )
    try:
        from cornucopia.loaders.store import ArcticStore
    except ImportError as exc:
        raise DataUnavailable(
            f"the recorded-data store could not be imported ({type(exc).__name__}: {exc})"
        ) from exc
    try:
        return ArcticStore(uri)
    except ImportError as exc:
        raise DataUnavailable(
            "arcticdb is not installed on this machine, so the recorded-data store could "
            f"not be opened ({exc}). That is the recorder node's dependency, not this "
            "command's: install requirements.txt on the node that holds the tape, or run "
            "the gauntlet where the tape is. Nothing was created."
        ) from exc
    except Exception as exc:  # noqa: BLE001 - a native store; any failure is "no tape here"
        raise DataUnavailable(
            f"the recorded-data store at {uri} could not be opened "
            f"({type(exc).__name__}: {exc}). Nothing was created."
        ) from exc


def build_store(arctic_uri: Optional[str] = None) -> "LazyStore":
    """The recorded-data store the recorder writes to, opened on first use.

    ``arcticdb`` is imported lazily inside ``ArcticStore`` (D-031), so nothing
    in this module forces a native dependency on a machine that only wants to
    read the code — and nothing here opens, creates or touches the store until
    something actually reads from it.
    """
    from cornucopia.recorder.config import RecorderConfig

    config = RecorderConfig()
    if arctic_uri is None and config.store_backend == "tape":
        # The recorder's store since D-193; --arctic-uri still selects ArcticDB.
        return LazyStore(f"tape://{config.tape_root}")
    return LazyStore(arctic_uri or config.arctic_uri)


__all__ = [
    "AuditGate",
    "DEFAULT_STARTING_CASH",
    "GitState",
    "LazyStore",
    "RunPlan",
    "SLIPPAGE_MODEL",
    "audit_gate",
    "build_audit_client",
    "build_store",
    "git_state",
    "plan",
]
