"""LLM audit checklist — the gauntlet's front door (SPEC §8 Gamemaker step 1).

The cheap model is asked to review a tribute against the ten checks SPEC §8
step 1 enumerates and answer each with PASS, FAIL, or FIX. This module turns
that free-text exchange into a typed, structured report fit to file on the
tribute record — never prose, per SPEC §8 step 1's own wording ("structured
PASS/FAIL/FIX report").

RULES §2 is conjunctive: a tribute is alive only if every one of its
Gamemaker checks holds. This module's job is to apply that same fail-closed
rule *within* step 1 — a single audit spanning ten checks, not ten separate
Gamemaker steps, but the same logic: a check the model did not answer, or
answered in a form we cannot trust, must read as ``NOT_RUN`` and block a
pass. It must never default to ``PASS`` — the direction every reporting bug
in a review pipeline naturally falls, since a missing "FAIL" is much easier
to overlook than a missing "PASS" would be. ``ChecklistReport.passed`` is
``True`` iff all ten checks come back ``PASS``; a single ``FAIL``, ``FIX``,
or ``NOT_RUN`` blocks it.

This module never runs the gauntlet, never calls a live API (the caller
injects an ``audits.llm_client.LlmClient``; see that module's docstring),
and never touches the locked holdout — it consumes only whatever context the
caller passes in.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Optional

from audits.llm_client import LlmClient


class CheckStatus(str, Enum):
    """A single check's verdict. PASS/FAIL/FIX come from the model;
    NOT_RUN is assigned by this module and the model may never claim it."""

    PASS = "PASS"
    FAIL = "FAIL"
    FIX = "FIX"
    NOT_RUN = "NOT_RUN"


# The ten checks SPEC §8 step 1 enumerates, in the order given there.
CHECKS: tuple[str, ...] = (
    "lookahead",
    "survivorship",
    "leakage",
    "cherry_picked_dates",
    "unrealistic_fills",
    "missing_fees_slippage",
    "too_few_trades",
    "parameter_sensitivity",
    "regime_dependence",
    "benchmark_comparison",
)

CHECK_DESCRIPTIONS: dict[str, str] = {
    "lookahead": (
        "Does any feature or signal use information not available at "
        "decision time (violates the two-timestamp rule)?"
    ),
    "survivorship": (
        "Does the universe or backtest exclude delisted, failed, or "
        "defunct assets in a way that inflates the result?"
    ),
    "leakage": (
        "Does information leak across the train/validation/test split "
        "(overlapping label windows, features built from future folds)?"
    ),
    "cherry_picked_dates": (
        "Was the backtest window chosen after seeing the result, rather "
        "than pre-registered before it?"
    ),
    "unrealistic_fills": (
        "Are fills assumed at prices or sizes the strategy could not "
        "actually have achieved (mid-price fills, unlimited size)?"
    ),
    "missing_fees_slippage": (
        "Are exchange fees, funding, and slippage fully modeled, or "
        "ignored/underestimated?"
    ),
    "too_few_trades": (
        "Is the trade count large enough to support the statistical claim, "
        "or is the result driven by a handful of trades?"
    ),
    "parameter_sensitivity": (
        "Does performance collapse under small parameter perturbations, "
        "suggesting an overfit configuration rather than a robust edge?"
    ),
    "regime_dependence": (
        "Does the strategy work in only one market regime, with no "
        "accounting for how it would fare in others?"
    ),
    "benchmark_comparison": (
        "Is performance compared to a relevant benchmark (buy-and-hold, "
        "risk-free rate), rather than presented in isolation?"
    ),
}

_VALID_MODEL_STATUSES = (CheckStatus.PASS, CheckStatus.FAIL, CheckStatus.FIX)


@dataclass(frozen=True)
class CheckResult:
    """One check's outcome: the model's verdict plus its one-line reasoning."""

    check: str
    status: CheckStatus
    detail: str


@dataclass(frozen=True)
class ChecklistReport:
    """The full step-1 verdict for one tribute, filed to the tribute record."""

    tribute_id: str
    results: tuple[CheckResult, ...]  # exactly len(CHECKS), CHECKS order
    passed: bool  # True iff every result.status == PASS (fail-closed)
    raw_response: str  # verbatim model output, kept for the audit trail
    parse_error: Optional[str] = None  # set when raw_response was not usable JSON


def build_prompt(tribute_id: str, context: Mapping[str, Any]) -> str:
    """The cheap-model prompt for one tribute's step-1 audit.

    ``context`` is caller-supplied free-form key/value pairs (mechanism,
    entry/exit rules, date range, trade count, fee assumptions, parameter
    grid, benchmark returns, ...) — this module places no schema on it
    beyond rendering it into the prompt. It must never include the locked
    holdout (CLAUDE.md).
    """
    lines = [
        "You are the cheap-model front door of a systematic-trading "
        "strategy validation gauntlet. Review the tribute below against "
        "the ten checks listed and answer every one — do not skip any.",
        "",
        f"Tribute: {tribute_id}",
        "Context:",
    ]
    if context:
        lines.extend(f"- {key}: {value}" for key, value in context.items())
    else:
        lines.append("- (none supplied)")
    lines.append("")
    lines.append("Checks:")
    lines.extend(f"- {check}: {CHECK_DESCRIPTIONS[check]}" for check in CHECKS)
    lines.append("")
    lines.append(
        "Respond with ONLY a JSON object, no prose before or after it, "
        "mapping every check name above to an object of the form "
        '{"status": "PASS" | "FAIL" | "FIX", "detail": "<one sentence>"}. '
        "PASS means no issue found; FAIL means a disqualifying issue; FIX "
        "means a fixable issue that must be addressed before this tribute "
        "can proceed. Every one of the ten checks must appear."
    )
    return "\n".join(lines)


def _strip_code_fence(text: str) -> str:
    """Unwrap a ```json ... ``` or ``` ... ``` fence some models add."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _parse_response(raw: str) -> tuple[Optional[dict], Optional[str]]:
    """Best-effort parse of the model's raw text into a dict.

    Returns (data, error): exactly one is None. A refusal, truncated
    output, or any non-JSON-object response yields (None, <reason>) and
    every check for that response becomes NOT_RUN — never a silent PASS.
    """
    candidate = _strip_code_fence(raw)
    if not candidate:
        return None, "response was empty"
    try:
        data = json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, f"response was not valid JSON: {exc}"
    if not isinstance(data, dict):
        return None, f"response JSON was a {type(data).__name__}, not an object"
    return data, None


def _extract_check(data: Optional[dict], check: str) -> CheckResult:
    """Fail-closed extraction of one check's result from the parsed payload.

    Any shape other than a recognized PASS/FAIL/FIX status yields NOT_RUN
    with an explanatory detail — including a check the response omitted
    entirely, and including the model attempting to hand back NOT_RUN
    itself (that status is system-assigned only; a model is never entitled
    to declare its own check unanswered as a way of dodging FAIL).
    """
    if data is None:
        return CheckResult(check, CheckStatus.NOT_RUN, "response was not parseable")

    entry = data.get(check)
    if entry is None:
        return CheckResult(check, CheckStatus.NOT_RUN, "check omitted from response")

    if isinstance(entry, str):
        status_raw: Any = entry
        detail = ""
    elif isinstance(entry, dict):
        status_raw = entry.get("status")
        detail_raw = entry.get("detail", "")
        detail = detail_raw if isinstance(detail_raw, str) else str(detail_raw)
    else:
        return CheckResult(
            check, CheckStatus.NOT_RUN, f"unrecognized entry shape: {entry!r}"
        )

    if not isinstance(status_raw, str) or not status_raw.strip():
        return CheckResult(
            check, CheckStatus.NOT_RUN, f"missing or non-string status: {status_raw!r}"
        )

    try:
        status = CheckStatus(status_raw.strip().upper())
    except ValueError:
        return CheckResult(
            check, CheckStatus.NOT_RUN, f"unrecognized status: {status_raw!r}"
        )

    if status not in _VALID_MODEL_STATUSES:
        return CheckResult(
            check,
            CheckStatus.NOT_RUN,
            f"model returned {status.value}, which is not a valid model verdict",
        )

    return CheckResult(check, status, detail)


def run_checklist(
    client: LlmClient, tribute_id: str, context: Optional[Mapping[str, Any]] = None
) -> ChecklistReport:
    """Run the step-1 cheap-model audit for one tribute.

    ``client`` is injected (see ``audits.llm_client.LlmClient``) — this
    function makes exactly one ``client.complete`` call and never touches a
    network itself. In tests, inject a fake client for determinism.
    """
    prompt = build_prompt(tribute_id, context or {})
    raw = client.complete(prompt)
    data, parse_error = _parse_response(raw)
    results = tuple(_extract_check(data, check) for check in CHECKS)
    passed = all(result.status == CheckStatus.PASS for result in results)
    return ChecklistReport(
        tribute_id=tribute_id,
        results=results,
        passed=passed,
        raw_response=raw,
        parse_error=parse_error,
    )
