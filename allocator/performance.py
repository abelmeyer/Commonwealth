"""Live evidence: the only thing this allocator will size capital on (SPEC §11).

SPEC §11 says the allocator "scales with **live** (never backtest)
risk-adjusted performance". Track AB's deliverable (4) sharpens that from a
rule into a type: *the API must not even accept a backtest Sharpe as input —
make the wrong call unrepresentable, not merely discouraged.*

Three structural properties get us there, in increasing order of strength.

1. **No performance statistic is an input anywhere in this package.** There is
   no parameter, on any public callable, that takes a Sharpe ratio, an
   information ratio, a return, or a P&L figure. You cannot pass a backtest
   Sharpe because you cannot pass *any* Sharpe. The allocator computes its own
   risk-adjusted numbers from settled observations. ``tests/allocator/
   test_live_only_api.py`` enforces this by introspecting every exported
   signature, so a future parameter named ``sharpe`` fails the suite.

2. **The carrier of return data is factory-only and non-subclassable.**
   :class:`LiveTrackRecord` and :class:`LiveScenarioSet` refuse direct
   construction (a private token guards ``__init__``), refuse subclassing
   (``__init_subclass__`` raises), and are immutable after construction. The
   boundary check in :mod:`allocator.allocate` is ``type(obj) is
   LiveTrackRecord`` — an identity test, not ``isinstance`` — so a duck-typed
   wrapper around an Arena equity curve is rejected rather than adapted.

3. **Every observation must carry an exchange reconciliation stamp.** SPEC §12
   mandates an hourly internal-position vs exchange-position reconciliation.
   :class:`LiveReturnObservation` requires that stamp's id, non-empty. A
   backtest has no exchange to reconcile against, so producing one means
   fabricating an identifier — which is fraud, not an API mistake. This is the
   honest limit of what code can enforce, and it is documented rather than
   overclaimed: property 3 raises the cost of the wrong call, properties 1 and
   2 make it structurally impossible.

**Cadence.** Observations are daily marks (``known_ts`` is a ``date``), which
matches the drawdown ladder's daily cadence in :mod:`allocator.ladder`.
Intraday allocation is a policy change, not a parameter tweak, and is out of
scope here.

**Two-timestamp rule** (CLAUDE.md): observations are stamped with ``known_ts``
— when the settled return became *knowable* — never with an event time. A
return that settles late is ordered by when we could have acted on it.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Dict, Iterable, Sequence, Tuple

import numpy as np

from allocator.errors import (
    InsufficientLiveTrackError,
    NotLiveEvidenceError,
    UndefinedStatisticError,
)

# Guards construction of the two carrier types. Module-private and never
# exported: `allocator.performance._FACTORY_TOKEN` is reachable by a determined
# caller, but not by accident, and not by any code path that merely *has* a
# backtest result lying around.
_FACTORY_TOKEN = object()

DEFAULT_PERIODS_PER_YEAR = 252


def _reject_subclassing(cls: type) -> None:
    raise NotLiveEvidenceError(
        f"{cls.__name__} may not be subclassed: a subclass could relax the live-evidence "
        "invariants that make backtest performance unrepresentable (SPEC §11, Track AB "
        "deliverable 4)."
    )


class _Immutable:
    """Mixin: attributes are set once, by the factory, via ``object.__setattr__``."""

    __slots__ = ()

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name: str) -> None:  # pragma: no cover - guard
        raise AttributeError(f"{type(self).__name__} is immutable")


class LiveReturnObservation(_Immutable):
    """One settled, reconciled, net live return for one pod on one day.

    ``net_return`` is net of fees, slippage and funding — the realized number
    from the SPEC §12 attribution table's Net row, not gross alpha. Sizing on
    gross would be sizing on a number nobody was ever paid.
    """

    __slots__ = ("known_ts", "net_return", "reconciliation_id")

    known_ts: _dt.date
    net_return: float
    reconciliation_id: str

    def __init_subclass__(cls, **kwargs: object) -> None:
        _reject_subclassing(cls)

    def __init__(self, known_ts: _dt.date, net_return: float, reconciliation_id: str) -> None:
        if not isinstance(known_ts, _dt.date) or isinstance(known_ts, _dt.datetime):
            raise NotLiveEvidenceError(
                "known_ts must be a datetime.date (daily mark), got "
                f"{type(known_ts).__name__}"
            )
        try:
            net = float(net_return)
        except (TypeError, ValueError) as exc:
            raise NotLiveEvidenceError(f"net_return must be a real number: {net_return!r}") from exc
        if not math.isfinite(net):
            raise NotLiveEvidenceError(f"net_return must be finite, got {net_return!r}")
        if net <= -1.0:
            raise NotLiveEvidenceError(
                f"net_return {net!r} wipes out or inverts the pod's capital in one period; "
                "a return of -100% or worse is a reconciliation failure, not an input"
            )
        if not isinstance(reconciliation_id, str) or not reconciliation_id.strip():
            raise NotLiveEvidenceError(
                "reconciliation_id must be a non-empty string identifying the SPEC §12 "
                "internal-vs-exchange position reconciliation that settled this return. "
                "A backtest has no exchange to reconcile against."
            )
        object.__setattr__(self, "known_ts", known_ts)
        object.__setattr__(self, "net_return", net)
        object.__setattr__(self, "reconciliation_id", reconciliation_id.strip())

    def __repr__(self) -> str:
        return (
            f"LiveReturnObservation(known_ts={self.known_ts!r}, "
            f"net_return={self.net_return!r}, reconciliation_id={self.reconciliation_id!r})"
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not LiveReturnObservation:
            return NotImplemented
        return (
            self.known_ts == other.known_ts
            and self.net_return == other.net_return
            and self.reconciliation_id == other.reconciliation_id
        )

    def __hash__(self) -> int:
        return hash((self.known_ts, self.net_return, self.reconciliation_id))


class LiveTrackRecord(_Immutable):
    """A pod's settled live return history. Build with :func:`live_track_record`.

    This type is the allocator's *only* accepted description of how a pod has
    performed. It cannot be constructed directly, cannot be subclassed, and
    holds no pre-computed statistic — every number the allocator uses is
    derived here, from observations, at call time.
    """

    __slots__ = ("pod_id", "observations", "periods_per_year")

    pod_id: str
    observations: "Tuple[LiveReturnObservation, ...]"
    periods_per_year: int

    def __init_subclass__(cls, **kwargs: object) -> None:
        _reject_subclassing(cls)

    def __init__(
        self,
        _token: object,
        pod_id: str,
        observations: "Tuple[LiveReturnObservation, ...]",
        periods_per_year: int,
    ) -> None:
        if _token is not _FACTORY_TOKEN:
            raise NotLiveEvidenceError(
                "LiveTrackRecord cannot be constructed directly — use "
                "allocator.live_track_record(...), which requires settled, reconciled "
                "live observations. This is deliberate: it is the reason a backtest "
                "equity curve cannot be dressed up as live performance (SPEC §11)."
            )
        object.__setattr__(self, "pod_id", pod_id)
        object.__setattr__(self, "observations", observations)
        object.__setattr__(self, "periods_per_year", periods_per_year)

    # ----- derived statistics (computed, never accepted) -------------------

    def __len__(self) -> int:
        return len(self.observations)

    def net_returns(self) -> np.ndarray:
        """The settled net returns, ordered by ``known_ts`` ascending."""
        return np.array([o.net_return for o in self.observations], dtype=float)

    def known_timestamps(self) -> "Tuple[_dt.date, ...]":
        return tuple(o.known_ts for o in self.observations)

    def equity_curve(self) -> np.ndarray:
        """Compounded equity, one point per observation, from a base of 1.0.

        The base itself is NOT a point in this series — element 0 is equity
        after the first observation's return. For drawdown the base *is* a
        point, and :meth:`drawdown_series` prepends it; see the note there.
        """
        return np.cumprod(1.0 + self.net_returns())

    def drawdown_series(self) -> np.ndarray:
        """Drawdown from the running high-water mark, one point per observation.

        The high-water mark starts at the committed capital (1.0), *before* the
        first return. Measuring from the equity curve alone would take the first
        observation's already-moved value as the initial peak, so a pod that
        lost money from day one would report a drawdown measured from its own
        depressed starting point — understating it, and under-triggering the
        drawdown ladder. That is the one direction a risk control must never err
        in, so the base is included explicitly.
        """
        equity = np.concatenate(([1.0], self.equity_curve()))
        peaks = np.maximum.accumulate(equity)
        return np.asarray(equity[1:] / peaks[1:] - 1.0, dtype=float)

    def live_sharpe(self) -> float:
        """Annualised Sharpe of the settled live returns.

        Computed here and nowhere else. Raises rather than returning a
        placeholder when the statistic is undefined, so a caller can never
        mistake "no information" for "zero skill".
        """
        r = self.net_returns()
        if r.size < 2:
            raise InsufficientLiveTrackError(
                f"pod {self.pod_id!r}: a Sharpe ratio needs at least 2 observations, got {r.size}"
            )
        sd = float(np.std(r, ddof=1))
        # Degeneracy is tested RELATIVE to the size of the returns, not against
        # exact zero. A pod whose marks are all identical has a floating-point
        # standard deviation around 1e-19 rather than 0.0, and dividing by that
        # yields a Sharpe of ~1e16 — which sails through every bound and pins the
        # pod at the MAXIMUM allocation. A pod that has been flat (dark, or
        # accruing only funding) is the most likely one to hit this, so the
        # failure mode is handing the largest allocation to the pod doing
        # nothing. 1e-12 sits four orders of magnitude above float noise and far
        # below any real dispersion in returns.
        scale = float(np.max(np.abs(r)))
        if sd <= 1e-12 * scale:
            raise UndefinedStatisticError(
                f"pod {self.pod_id!r}: live returns are constant to within floating-point "
                f"precision (standard deviation {sd:.3e} against a return scale of "
                f"{scale:.3e}); Sharpe is undefined"
            )
        return float(np.mean(r) / sd * math.sqrt(self.periods_per_year))

    def current_drawdown(self) -> float:
        """Drawdown from the running high-water mark, as of the last observation.

        Non-positive by construction: ``0.0`` at a new equity high. This is the
        quantity the SPEC §11 ladder consumes — "how far is this pod below its
        high-water mark *right now*" — not the worst it has ever been.
        """
        series = self.drawdown_series()
        if series.size == 0:
            raise InsufficientLiveTrackError(
                f"pod {self.pod_id!r}: no observations, drawdown undefined"
            )
        return float(series[-1])

    def max_drawdown(self) -> float:
        """Worst peak-to-trough drawdown over the whole live track (reporting only).

        The ladder does not read this: a pod benched on its worst-ever day would
        never return, which is a capital *policy* choice and not one this
        package makes on the operator's behalf.
        """
        series = self.drawdown_series()
        if series.size == 0:
            raise InsufficientLiveTrackError(
                f"pod {self.pod_id!r}: no observations, drawdown undefined"
            )
        return float(np.min(series))

    def __repr__(self) -> str:
        return (
            f"LiveTrackRecord(pod_id={self.pod_id!r}, observations={len(self.observations)}, "
            f"periods_per_year={self.periods_per_year})"
        )


def live_track_record(
    pod_id: str,
    observations: "Iterable[LiveReturnObservation]",
    periods_per_year: int = DEFAULT_PERIODS_PER_YEAR,
) -> LiveTrackRecord:
    """The only constructor of a :class:`LiveTrackRecord`.

    Observations must be settled :class:`LiveReturnObservation` instances with
    strictly increasing, unique ``known_ts``. Duplicated or out-of-order marks
    are rejected rather than sorted: an allocator that quietly reorders its
    inputs cannot tell a late settlement from a double-counted day, and both
    inflate a Sharpe.
    """
    if not isinstance(pod_id, str) or not pod_id.strip():
        raise NotLiveEvidenceError("pod_id must be a non-empty string")
    if not isinstance(periods_per_year, int) or isinstance(periods_per_year, bool):
        raise NotLiveEvidenceError(
            f"periods_per_year must be an int, got {type(periods_per_year).__name__}"
        )
    if periods_per_year <= 0:
        raise NotLiveEvidenceError(f"periods_per_year must be positive, got {periods_per_year}")

    obs = tuple(observations)
    for item in obs:
        # Identity, not isinstance: subclassing already raises, and an identity
        # test additionally rejects any registered virtual subclass.
        if type(item) is not LiveReturnObservation:
            raise NotLiveEvidenceError(
                "every observation must be a LiveReturnObservation carrying a "
                f"reconciliation stamp; got {type(item).__name__}"
            )
    if not obs:
        raise NotLiveEvidenceError(
            f"pod {pod_id!r}: a live track record needs at least one settled observation"
        )
    for prev, nxt in zip(obs, obs[1:]):
        if nxt.known_ts <= prev.known_ts:
            raise NotLiveEvidenceError(
                f"pod {pod_id!r}: observations must be strictly increasing in known_ts; "
                f"{prev.known_ts} is followed by {nxt.known_ts}"
            )
    return LiveTrackRecord(_FACTORY_TOKEN, pod_id.strip(), obs, periods_per_year)


class LiveScenarioSet(_Immutable):
    """A matrix of jointly-observed live returns: scenarios (rows) × pods (columns).

    Built only by :func:`scenarios_from_live`, from :class:`LiveTrackRecord`
    instances aligned on their common ``known_ts`` dates. Every numeric routine
    in this package that needs a return *distribution* — the covariance
    estimator, the mean-variance program, the mean-CVaR program — takes one of
    these rather than a bare array, so there is no entry point through which a
    simulated return panel can reach the optimizers.

    The rows are the empirical scenarios the mean-CVaR program optimizes over
    (SPEC §11, D-029: "CVaR is scenario-based and distribution-free, better
    suited to crypto fat tails").
    """

    __slots__ = ("pod_ids", "known_ts", "_matrix", "periods_per_year")

    pod_ids: "Tuple[str, ...]"
    known_ts: "Tuple[_dt.date, ...]"
    periods_per_year: int

    def __init_subclass__(cls, **kwargs: object) -> None:
        _reject_subclassing(cls)

    def __init__(
        self,
        _token: object,
        pod_ids: "Tuple[str, ...]",
        known_ts: "Tuple[_dt.date, ...]",
        matrix: np.ndarray,
        periods_per_year: int,
    ) -> None:
        if _token is not _FACTORY_TOKEN:
            raise NotLiveEvidenceError(
                "LiveScenarioSet cannot be constructed directly — use "
                "allocator.scenarios_from_live(records). The optimizers accept no other "
                "carrier of return data (SPEC §11)."
            )
        matrix.setflags(write=False)
        object.__setattr__(self, "pod_ids", pod_ids)
        object.__setattr__(self, "known_ts", known_ts)
        object.__setattr__(self, "_matrix", matrix)
        object.__setattr__(self, "periods_per_year", periods_per_year)

    @property
    def n_scenarios(self) -> int:
        return int(self._matrix.shape[0])

    @property
    def n_pods(self) -> int:
        return int(self._matrix.shape[1])

    def matrix(self) -> np.ndarray:
        """A read-only view of the scenario matrix, shape ``(n_scenarios, n_pods)``."""
        return self._matrix

    def mean_returns(self) -> np.ndarray:
        """Per-period sample mean return per pod, in scenario order."""
        return np.asarray(self._matrix.mean(axis=0), dtype=float)

    def column(self, pod_id: str) -> np.ndarray:
        try:
            idx = self.pod_ids.index(pod_id)
        except ValueError as exc:
            raise KeyError(f"unknown pod {pod_id!r}") from exc
        return np.asarray(self._matrix[:, idx], dtype=float)

    def __repr__(self) -> str:
        return (
            f"LiveScenarioSet(pods={self.pod_ids!r}, n_scenarios={self.n_scenarios}, "
            f"periods_per_year={self.periods_per_year})"
        )


def scenarios_from_live(records: "Sequence[LiveTrackRecord]") -> LiveScenarioSet:
    """Align live track records on their common dates into a scenario matrix.

    Alignment is an *intersection* of ``known_ts`` across every pod. A pod that
    was dark on a given day contributes no scenario for that day, and no value
    is imputed: filling a gap with a zero return would tell the covariance
    estimator the pod was flat when in truth it was unobserved, and zeros
    inserted into a return panel bias correlations toward zero — which shows up
    as a *lower* estimated portfolio risk and a *larger* allocation. The failure
    mode of imputation here is over-allocation, so this package refuses it.
    """
    recs = tuple(records)
    if len(recs) < 1:
        raise NotLiveEvidenceError("at least one live track record is required")
    for rec in recs:
        if type(rec) is not LiveTrackRecord:
            raise NotLiveEvidenceError(
                "scenarios may only be built from LiveTrackRecord instances created by "
                f"allocator.live_track_record(...); got {type(rec).__name__}"
            )
    pod_ids = tuple(r.pod_id for r in recs)
    if len(set(pod_ids)) != len(pod_ids):
        raise NotLiveEvidenceError(f"pod ids must be unique, got {pod_ids!r}")

    calendars = [set(r.known_timestamps()) for r in recs]
    common = set.intersection(*calendars)
    if not common:
        raise InsufficientLiveTrackError(
            "live track records share no common known_ts; the pods have never been "
            "observed on the same day, so no joint distribution can be estimated"
        )
    dates = tuple(sorted(common))

    periods = {r.periods_per_year for r in recs}
    if len(periods) != 1:
        raise NotLiveEvidenceError(
            f"all pods must share one annualisation convention, got {sorted(periods)}"
        )

    columns = []
    for rec in recs:
        by_date: "Dict[_dt.date, float]" = {o.known_ts: o.net_return for o in rec.observations}
        columns.append([by_date[d] for d in dates])
    matrix = np.array(columns, dtype=float).T
    return LiveScenarioSet(_FACTORY_TOKEN, pod_ids, dates, matrix, periods.pop())


def require_live_track_records(records: "Sequence[object]") -> "Tuple[LiveTrackRecord, ...]":
    """Boundary check for the public allocation API.

    Uses ``type(x) is LiveTrackRecord`` deliberately. ``isinstance`` would
    accept an ABC-registered virtual subclass, which is precisely the escape
    hatch an "adapter" wrapping Arena output would use.
    """
    recs = tuple(records)
    if not recs:
        raise NotLiveEvidenceError("allocate() requires at least one pod's live track record")
    for rec in recs:
        if type(rec) is not LiveTrackRecord:
            raise NotLiveEvidenceError(
                "allocate() accepts only LiveTrackRecord instances built by "
                f"allocator.live_track_record(...); got {type(rec).__name__}. There is no "
                "adapter for backtest results and there will not be one (SPEC §11)."
            )
    return recs


def drawdowns_from_live(records: "Sequence[LiveTrackRecord]") -> "Dict[str, float]":
    """Current drawdown from high-water mark, per pod — the ladder's input."""
    return {rec.pod_id: rec.current_drawdown() for rec in require_live_track_records(records)}
