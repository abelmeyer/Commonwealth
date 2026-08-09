"""RULES §1: the locked holdout is structurally unreachable from this package.

"Never read it" is a promise. These tests are the part that is checkable:

* the record's holdout field is a constant and rejects any other value;
* no function or dataclass in ``funnel`` has a parameter that could carry
  holdout data, checked by reading the package's own signatures;
* ``funnel`` imports nothing that loads market data by date range;
* the D2 holdout window RULES §1 states in fixed dates (2024-07-01 →
  2026-06-30) appears in no artifact, no prompt and no rendered record;
* every prompt the funnel sends a model is built from an allow-list of
  manifest fields, and no field whose name mentions the holdout is on it.

The last one is the one that would be easiest to break by accident: a new
manifest key gets added, someone renders the whole frontmatter into a prompt
for convenience, and a locked date range leaves the building inside an LLM
call that nobody re-reads.
"""
from __future__ import annotations

import inspect
import pkgutil
from pathlib import Path

import pytest

import funnel
from funnel.errors import HoldoutReachError
from funnel.rehearsal import honest_sweep, manifest_text
from funnel.runner import AUDIT_CONTEXT_KEYS, PROMPT_EXCLUDED_KEYS
from gamemaker.verdict import HOLDOUT_NOT_RUN
from tests.funnel.fakes import build_rig

#: RULES §1's D2 holdout, the only holdout window the project states as fixed
#: dates. If any of these strings ever appears in a funnel artifact, the
#: pre-registration that gives every other number its meaning is gone.
D2_HOLDOUT_STRINGS = ("2024-07-01", "2026-06-30")

PACKAGE_ROOT = Path(funnel.__file__).parent


def _funnel_sources():
    for module in pkgutil.iter_modules([str(PACKAGE_ROOT)]):
        yield (PACKAGE_ROOT / f"{module.name}.py")
    yield PACKAGE_ROOT / "__init__.py"


# --- the record's constant ---------------------------------------------------


def test_the_record_refuses_any_holdout_status_but_not_run(tmp_path):
    from dataclasses import replace

    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0501").run()
    assert record.holdout_status == HOLDOUT_NOT_RUN
    with pytest.raises(HoldoutReachError):
        replace(record, holdout_status="passed on the locked holdout")


def test_the_constant_is_imported_from_gamemaker_not_restated():
    """One definition of "not run", so it cannot drift into two."""
    import funnel.record as record_module

    assert record_module.HOLDOUT_NOT_RUN is HOLDOUT_NOT_RUN


# --- no code path could carry it ---------------------------------------------


#: The ONE holdout-named parameter in the package's public surface: the
#: record's status field, which exists so the constant is on every record and
#: which ``TributeRecord.__post_init__`` refuses to let hold anything else.
ALLOWED_HOLDOUT_PARAMETERS = {"TributeRecord(holdout_status)"}


def test_the_only_holdout_parameter_in_the_package_is_the_guarded_constant():
    found = set()
    for name in dir(funnel):
        obj = getattr(funnel, name)
        if not (inspect.isfunction(obj) or inspect.isclass(obj)):
            continue
        try:
            signature = inspect.signature(obj)
        except (TypeError, ValueError):  # pragma: no cover - builtins
            continue
        found.update(
            f"{name}({parameter})"
            for parameter in signature.parameters
            if "holdout" in parameter.lower()
        )
    assert found == ALLOWED_HOLDOUT_PARAMETERS
    # ...and it is not an input anyone can use: only one value is accepted.
    with pytest.raises(HoldoutReachError):
        funnel.TributeRecord(
            tribute_id="T-0001",
            tribute_name="x",
            manifest={},
            entered_status="in_arena",
            final_status="in_arena",
            disposition=funnel.Disposition(
                destination=funnel.Destination.BLOCKED, reason="r", rule="u"
            ),
            holdout_status="2024-07-01 -> 2026-06-30: Sharpe 1.2",
        )


def test_the_package_source_never_names_a_holdout_loader():
    """No import, no attribute access, no call that would fetch holdout data.

    ``holdout`` appears throughout this package — in docstrings, in the
    "not run" constant, in ``holdout_status`` and in graduation blockers.
    What must never appear is the shape of a *read*.
    """
    forbidden = (
        "load_holdout",
        "read_holdout",
        "holdout_data",
        "holdout_returns",
        "holdout_start",
        "holdout_end",
        "holdout_period=",
    )
    for path in _funnel_sources():
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"{path.name} names {token!r}"


def test_the_d2_holdout_window_appears_nowhere_in_the_package():
    for path in _funnel_sources():
        text = path.read_text(encoding="utf-8")
        for token in D2_HOLDOUT_STRINGS:
            assert token not in text, f"{path.name} contains the locked D2 window {token}"


# --- and nothing reaches a model ---------------------------------------------


def test_the_audit_prompt_is_built_from_an_allow_list():
    assert not set(AUDIT_CONTEXT_KEYS) & set(PROMPT_EXCLUDED_KEYS)
    assert "holdout_period" in PROMPT_EXCLUDED_KEYS
    assert not any("holdout" in key for key in AUDIT_CONTEXT_KEYS)


def test_no_prompt_sent_to_the_audit_model_mentions_the_holdout(tmp_path):
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0502")
    rig.run()

    assert rig.audit_client.prompts, "the step-1 audit did not run at all"
    for prompt in rig.audit_client.prompts:
        assert "holdout" not in prompt.lower()
        for token in D2_HOLDOUT_STRINGS:
            assert token not in prompt


def test_no_prompt_sent_to_the_prosecutor_mentions_the_holdout(tmp_path):
    from prosecutor.llm import ScriptedLlmClient

    client = ScriptedLlmClient(['{"charges": []}', "{}"])
    rig = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0503",
        prosecutor_client=client,
    )
    rig.run()

    assert client.prompts, "the Prosecutor's model was never called"
    for _system, prompt in client.prompts:
        for token in D2_HOLDOUT_STRINGS:
            assert token not in prompt


def test_the_manifests_locked_marker_never_becomes_a_date(tmp_path):
    """SPEC §7 stores ``holdout_period: LOCKED`` and nothing else.

    The fixtures cannot smuggle a window in through the manifest, because the
    intake linter rejects any value but the literal ``LOCKED`` — this asserts
    the rehearsal manifest actually relies on that rather than routing around it.
    """
    text = manifest_text()
    assert "holdout_period: LOCKED" in text
    for token in D2_HOLDOUT_STRINGS:
        assert token not in text


def test_the_whole_record_is_free_of_the_locked_window(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0504").run()
    rendered = record.to_json() + record.render()
    for token in D2_HOLDOUT_STRINGS:
        assert token not in rendered
    assert "not run" in record.to_dict()["holdout"]
