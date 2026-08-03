"""THE trial counter — MLflow-backed registration of every experiment (SPEC §3, RULES §2).

Every backtest run, sweep cell, revival and mentor submission MUST register here
before/with execution; the Gamemakers read N — the DSR multiple-testing
denominator — from MLflow, scoped by family × district (RULES §2). The
correction is infrastructure, not an honor system (SPEC §3 hard rule 2), so this
module is deliberately restrictive:

* ``register_trial`` refuses to log a run missing any mandatory tag
  (tribute_id, family, district, kind, git_sha, data_start, data_end — the
  SPEC §16 field list).
* There is NO delete or archive API, and ``trial_count`` counts runs in every
  lifecycle state including failed and soft-deleted ones (RULES §7: no result
  is deleted, re-run to a better seed, or quietly re-parameterized). A trial
  that errored still raised the bar for everyone.
* Counting happens client-side over a full paginated scan rather than through
  MLflow's filter-string engine: counter reads are rare (judgment time,
  manifest snapshots) and correctness must be unit-testable — the counting
  semantics live in THIS file, not in a query dialect.

``mlflow`` is imported lazily (same pattern as ``recorder/feed.py``) so this
module and its unit tests run on machines without it; a node that actually
registers trials installs ``requirements-services.txt``.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Mapping, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The manifest enums from SPEC §7 — a trial outside these scopes would silently
# start a new DSR denominator, so membership is enforced at registration.
DISTRICTS = ("D1", "D2", "D3")
FAMILIES = ("carry", "momentum", "reversal", "microstructure", "event", "vol", "calibration")
TRIAL_KINDS = ("backtest", "sweep_cell", "revival", "mentor_submission")

EXPERIMENT_NAME = "tribute-trials"

# mlflow.entities.ViewType.ALL, as its stable wire value — spelled as an int so
# importing this module never imports mlflow. ALL (not ACTIVE_ONLY) is the
# point: a run soft-deleted through the UI must still count (RULES §7).
_VIEW_ALL = 3

_MANDATORY_TAGS = ("tribute_id", "family", "district", "kind", "git_sha", "data_start", "data_end")


class TrialsConfig(BaseSettings):
    """MLflow connection settings; env prefix MLFLOW_ matches mlflow's own vars.

    ``tracking_uri`` therefore reads ``MLFLOW_TRACKING_URI`` — the exact
    variable mlflow's client honors natively — so one .env line configures both.
    """

    model_config = SettingsConfigDict(env_prefix="MLFLOW_", env_file=".env", extra="ignore")

    tracking_uri: str = Field(default="http://127.0.0.1:5000")
    experiment_name: str = Field(default=EXPERIMENT_NAME)


def _validate_iso_date(name: str, value: str) -> None:
    try:
        _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


class TrialRegistry:
    """Registers trials and reads the counter. Client injectable for tests."""

    def __init__(self, config: Optional[TrialsConfig] = None, client: Any = None) -> None:
        self.config = config or TrialsConfig()
        self._client = client if client is not None else self._default_client()

    def _default_client(self) -> Any:
        from mlflow.tracking import MlflowClient  # lazy: heavy dep, services nodes only

        return MlflowClient(tracking_uri=self.config.tracking_uri)

    def _experiment_id(self) -> str:
        """Get-or-create the single trials experiment (idempotent setup)."""
        exp = self._client.get_experiment_by_name(self.config.experiment_name)
        if exp is not None:
            return exp.experiment_id
        return self._client.create_experiment(self.config.experiment_name)

    # -- registration ---------------------------------------------------------
    def register_trial(
        self,
        *,
        tribute_id: str,
        family: str,
        district: str,
        kind: str,
        git_sha: str,
        data_start: str,
        data_end: str,
        params: Optional[Mapping[str, Any]] = None,
        metrics: Optional[Mapping[str, float]] = None,
    ) -> str:
        """Register one trial; returns the MLflow run id.

        Refuses anything outside the SPEC §7 enums or missing a mandatory
        field. Registration is the increment — call it when the trial is
        COMMITTED to (submission / run start), not after cherry-picking results.
        """
        if not tribute_id or not str(tribute_id).strip():
            raise ValueError("tribute_id is mandatory — a trial must belong to a tribute")
        if family not in FAMILIES:
            raise ValueError(f"unknown family {family!r}; expected one of {FAMILIES}")
        if district not in DISTRICTS:
            raise ValueError(f"unknown district {district!r}; expected one of {DISTRICTS}")
        if kind not in TRIAL_KINDS:
            raise ValueError(f"unknown trial kind {kind!r}; expected one of {TRIAL_KINDS}")
        if not git_sha or not str(git_sha).strip():
            raise ValueError("git_sha is mandatory — a trial must be reproducible from a commit")
        _validate_iso_date("data_start", data_start)
        _validate_iso_date("data_end", data_end)
        if data_end < data_start:
            raise ValueError(f"data_end {data_end} precedes data_start {data_start}")

        tags = {
            "tribute_id": str(tribute_id),
            "family": family,
            "district": district,
            "kind": kind,
            "git_sha": str(git_sha),
            "data_start": data_start,
            "data_end": data_end,
        }
        run = self._client.create_run(self._experiment_id(), tags=tags, run_name=f"{tribute_id}:{kind}")
        run_id = run.info.run_id
        for key, value in (params or {}).items():
            self._client.log_param(run_id, key, value)
        for key, value in (metrics or {}).items():
            self._client.log_metric(run_id, key, float(value))
        self._client.set_terminated(run_id)
        return run_id

    # -- the counter ----------------------------------------------------------
    def _all_runs(self) -> list:
        """Full paginated scan of the trials experiment, every run state."""
        experiment_id = self._experiment_id()
        runs: list = []
        page_token = None
        while True:
            page = self._client.search_runs(
                [experiment_id],
                run_view_type=_VIEW_ALL,
                max_results=1000,
                page_token=page_token,
            )
            runs.extend(page)
            page_token = getattr(page, "token", None)
            if not page_token:
                return runs

    def trial_count(self, family: Optional[str] = None, district: Optional[str] = None) -> int:
        """N for the DSR bar (RULES §2): trials in the family×district scope.

        With no arguments this is the global counter — the ``trials_at_entry``
        manifest snapshot (SPEC §7). Every run state counts; there is no way to
        shrink this number, only to grow it.
        """
        if family is not None and family not in FAMILIES:
            raise ValueError(f"unknown family {family!r}; expected one of {FAMILIES}")
        if district is not None and district not in DISTRICTS:
            raise ValueError(f"unknown district {district!r}; expected one of {DISTRICTS}")
        count = 0
        for run in self._all_runs():
            tags = run.data.tags
            if family is not None and tags.get("family") != family:
                continue
            if district is not None and tags.get("district") != district:
                continue
            count += 1
        return count
