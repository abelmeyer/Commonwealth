"""Mentor loop (SPEC §16 loop 3, §10) — rate-limited drafting, wired.

``mentors/`` already implements the whole hypothesis -> DRAFT manifest
pipeline (grammar validation, LLM mechanism drafting, rate limiting, schema
re-check, file write) and never registers anything (see the invariants
proved in ``tests/mentors/test_no_registration.py``). This module is the
orchestration around it: pull a batch of candidates, attempt to draft each
one within the weekly cap, isolate one candidate's failure from the rest,
and alert on the outcome — the same shape as ``flows/warden.py``, one level
up the stack. ``draft_tribute`` (mentors/draft.py) is the only thing here
that actually validates grammar, calls the LLM, and writes a file; this
module never does any of that itself.

Two things this loop still does NOT do, both flagged rather than faked:

1. Decide WHAT hypotheses to try. SPEC §10 says "Mentors draw structured
   candidates from the grammar", but ``mentors/grammar.py`` only VALIDATES a
   candidate once one exists — no sampler over the grammar's product space
   exists anywhere in this repo yet. This loop takes a ``CandidateSource``
   (``flows.contracts``) and attempts whatever it is handed, in the order
   given, up to the remaining weekly slots.
2. Mint tribute ids or read the trial counter. Both are caller-injected
   (``TributeIdMinter``, ``TrialCounter``) for the same reason ``mentors/``
   itself refuses to do either (module docstring, ``mentors/draft.py``): a
   Mentor drafts, it never registers, and it has no access to registration
   infrastructure. This package does not either — it only snapshots what it
   is handed into each draft's ``trials_at_entry``.

Per-candidate isolation, mirroring ``flows/warden.py``: a grammar rejection,
an LLM refusal, a malformed LLM response, or the rate limiter tripping
mid-batch are all *expected* outcomes of running untrusted candidates through
a gate — they are recorded and drafting continues. Only a genuinely
unexpected exception (a bug, an I/O failure) counts as a failure that makes
``run_once`` raise once the whole batch has been attempted.

Alerts are one-way (``flows/__init__.py`` invariant 2) and this module never
touches the recorder (invariant 1) — enforced for every module in this
package by ``tests/flows/test_invariants.py``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from mentors.draft import draft_tribute
from mentors.errors import MentorError, RateLimitExceeded
from mentors.llm import LlmClient
from mentors.ratelimit import RateLimiter

from .contracts import Alerter, CandidateSource, Clock, TributeIdMinter, TrialCounter, utc_now
from .skeleton import LoopMeta

log = logging.getLogger("flows.mentor")

MENTOR_LOOP = LoopMeta(
    name="mentor-hypothesis-generation",
    spec_ref="SPEC §16 loop 3 (Mentor loop), §10 (The Mentors)",
    schedule="0 6 * * 1",  # weekly, Monday 06:00 — rate limit is "max K submissions/week"
    depends_on=("nightly-qc",),  # drafts against current Cornucopia state
)


@dataclass(frozen=True)
class MentorOutcome:
    hypothesis_name: str
    tribute_id: Optional[str]
    status: str  # "drafted" | "rejected" | "rate_limited" | "error"
    manifest_path: Optional[Path] = None
    detail: Optional[str] = None


@dataclass(frozen=True)
class MentorRunResult:
    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    outcomes: "tuple[MentorOutcome, ...]" = field(default_factory=tuple)

    @property
    def drafted(self) -> "tuple[str, ...]":
        return tuple(o.tribute_id for o in self.outcomes if o.status == "drafted")

    @property
    def rejected(self) -> "tuple[str, ...]":
        return tuple(o.hypothesis_name for o in self.outcomes if o.status == "rejected")

    @property
    def rate_limited(self) -> "tuple[str, ...]":
        return tuple(o.hypothesis_name for o in self.outcomes if o.status == "rate_limited")

    @property
    def failed(self) -> "tuple[str, ...]":
        return tuple(o.hypothesis_name for o in self.outcomes if o.status == "error")

    @property
    def ok(self) -> bool:
        return not self.failed

    def summary(self) -> str:
        return (
            f"mentor run @ {self.ran_at}: {len(self.outcomes)} attempted, "
            f"{len(self.drafted)} drafted, {len(self.rejected)} rejected, "
            f"{len(self.rate_limited)} rate-limited, {len(self.failed)} failed"
        )


class MentorRunError(RuntimeError):
    """Raised by ``run_once`` (not ``draft_batch``) when one or more
    candidates hit an unexpected error, after every candidate in the batch
    was given a chance. A rejection or a rate limit is normal control flow
    for this loop and never raises this — only a genuinely unexpected
    exception does.
    """

    def __init__(self, result: MentorRunResult) -> None:
        super().__init__(
            f"{len(result.failed)} candidate(s) failed unexpectedly during drafting: "
            f"{result.failed}"
        )
        self.result = result


def draft_batch(
    candidate_source: CandidateSource,
    llm_client: LlmClient,
    rate_limiter: RateLimiter,
    id_minter: TributeIdMinter,
    trial_counter: TrialCounter,
    alerter: Alerter,
    *,
    model_name: str,
    output_dir: "str | Path",
    clock: Clock = utc_now,
) -> MentorRunResult:
    """One Mentor pass. Never raises on a per-candidate failure — collects it
    into an outcome and continues, so one bad candidate cannot hide the
    others'. Use ``run_once`` to turn a non-empty ``failed`` into a hard
    failure for Prefect.
    """
    ran_at = clock()
    outcomes: "list[MentorOutcome]" = []

    remaining = rate_limiter.remaining(ran_at)
    if remaining <= 0:
        log.info("mentor loop: weekly rate limit already exhausted, nothing drafted this run")
        return MentorRunResult(ran_at=ran_at, outcomes=())

    candidates = list(candidate_source.next_batch(remaining))
    trials_at_entry = trial_counter.current()

    for hypothesis in candidates:
        name = getattr(hypothesis, "name", repr(hypothesis))

        if rate_limiter.remaining(ran_at) <= 0:
            outcomes.append(
                MentorOutcome(name, None, "rate_limited", detail="weekly cap reached mid-batch")
            )
            continue

        tribute_id = id_minter.mint()
        try:
            result = draft_tribute(
                hypothesis,
                llm_client=llm_client,
                rate_limiter=rate_limiter,
                model_name=model_name,
                tribute_id=tribute_id,
                trials_at_entry=trials_at_entry,
                output_dir=output_dir,
                created=ran_at.date(),
                now=ran_at,
            )
        except RateLimitExceeded as exc:
            # RateLimitExceeded IS a MentorError, so this branch must come
            # first — it is a race between our own remaining() check above
            # and draft_tribute's record(), not a candidate defect.
            outcomes.append(MentorOutcome(name, tribute_id, "rate_limited", detail=str(exc)))
        except MentorError as exc:
            # Grammar rejection, LLM refusal, malformed LLM response, or a
            # manifest that failed the lint gate — every one of these is
            # mentors/ doing its job correctly, not this loop failing.
            outcomes.append(MentorOutcome(name, tribute_id, "rejected", detail=str(exc)))
        except Exception as exc:  # noqa: BLE001 - isolate this candidate, keep drafting
            log.exception("mentor loop: unexpected error drafting %s", name)
            outcomes.append(MentorOutcome(name, tribute_id, "error", detail=repr(exc)))
        else:
            outcomes.append(
                MentorOutcome(name, tribute_id, "drafted", manifest_path=result.manifest_path)
            )

    run_result = MentorRunResult(ran_at=ran_at, outcomes=tuple(outcomes))

    if run_result.drafted:
        alerter.send(
            title="Mentor loop: drafts ready for intake review",
            message=(
                f"{len(run_result.drafted)} draft manifest(s) written, awaiting human intake "
                f"review (never auto-registered): {', '.join(run_result.drafted)}."
            ),
            severity="info",
        )
    if run_result.failed:
        alerter.send(
            title="Mentor loop: unexpected drafting failure",
            message=(
                f"{len(run_result.failed)} candidate(s) failed unexpectedly (not a grammar/LLM "
                f"rejection): {', '.join(run_result.failed)}. See logs for tracebacks."
            ),
            severity="error",
        )

    return run_result


def run_once(
    candidate_source: CandidateSource,
    llm_client: LlmClient,
    rate_limiter: RateLimiter,
    id_minter: TributeIdMinter,
    trial_counter: TrialCounter,
    alerter: Alerter,
    *,
    model_name: str,
    output_dir: "str | Path",
    clock: Clock = utc_now,
) -> MentorRunResult:
    """``draft_batch`` plus turning any unexpected per-candidate error into a
    hard failure (``MentorRunError``) once the whole batch has been
    attempted — same split as ``flows.warden.sweep_once``/``run_once``.
    """
    result = draft_batch(
        candidate_source,
        llm_client,
        rate_limiter,
        id_minter,
        trial_counter,
        alerter,
        model_name=model_name,
        output_dir=output_dir,
        clock=clock,
    )
    if not result.ok:
        raise MentorRunError(result)
    return result


def default_dependencies():  # pragma: no cover - exercised only against real infra
    """Production dependency bundle. Two pieces genuinely do not exist
    anywhere in this repo yet, and this function says so loudly instead of
    stubbing something that looks like it works: a candidate sampler over
    the SPEC §10 grammar, and a tribute-id minting scheme. The rate limiter,
    the trial counter (``cornucopia.trials``) and the alerter ARE wireable
    today and are wired here.
    """
    import os

    from cornucopia.recorder.alerts import SlackAlerter
    from cornucopia.trials import TrialRegistry

    class _TrialCounter:
        """The registry is built on FIRST USE, not at construction (D-112).

        ``TrialRegistry()`` imports mlflow, a services-node dependency CI does
        not install. Building it eagerly here made ``build_deployments()``
        — merely *describing* the deployments — hard-require mlflow, which
        broke every PR's py3.11 check the moment Tracks AK and AV met.

        Deferring is also the better design independent of CI: a deployment
        DEFINITION should not need a live tracking server. The registry is
        needed when a mentor run actually counts trials, and that is when it
        is now built. The failure mode is unchanged for a real run — a
        missing mlflow still raises there, loudly, at the point it matters.
        """

        def __init__(self) -> None:
            self._registry: Any = None

        def current(self) -> int:
            if self._registry is None:
                self._registry = TrialRegistry()
            return self._registry.trial_count()

    class _NotBuilt:
        """Raises on first use, naming exactly what has no implementation
        yet — see the module docstring's two flagged gaps."""

        def __init__(self, what: str) -> None:
            self._what = what

        def __getattr__(self, _name: str) -> Any:
            raise NotImplementedError(
                f"{self._what} does not exist in this repo yet. Wire a real implementation "
                "here (flows.mentor_flow.default_dependencies) before scheduling this loop "
                "against Prefect."
            )

    return {
        "candidate_source": _NotBuilt("a SPEC §10 grammar candidate sampler"),
        "llm_client": _NotBuilt(
            "a real Mentor LLM client — which model, and its credentials, is a human "
            "decision (CLAUDE.md), not something this function should default"
        ),
        "rate_limiter": RateLimiter(max_per_window=5),
        "id_minter": _NotBuilt("tribute-id minting"),
        "trial_counter": _TrialCounter(),
        "alerter": SlackAlerter(os.environ.get("MENTOR_SLACK_WEBHOOK_URL")),
        # Plain config, not infrastructure — harmless to default even though
        # llm_client/candidate_source/id_minter above will raise before either
        # is ever read.
        "model_name": "mentor-model-not-yet-chosen",
        "output_dir": "drafts/mentor",
    }


def mentor_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over ``run_once``."""
    return run_once(*args, **kwargs)
