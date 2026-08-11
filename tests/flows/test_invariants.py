"""Hard invariants (CLAUDE.md, SPEC §9/§16), enforced at the package boundary.

1. The Warden (or any loop here) never restarts, stops, or reconfigures the
   recorder — the data clock is not a thing a daemon touches.
2. Alerts are one-way — nothing here reads a reply and takes a trading action
   from a message.

Both are true by construction (no such method exists to call), but AST scans
over actual imports/calls/defs (never docstring prose, which necessarily
*discusses* the forbidden actions while forbidding them) pin that down so a
future edit can't silently add one.
"""
from __future__ import annotations

import ast
import inspect

import flows.allocator_flow as allocator_flow
import flows.artifacts as artifacts
import flows.bench_flow as bench_flow
import flows.contracts as contracts
import flows.deploy as deploy
import flows.mentor_flow as mentor_flow
import flows.qc_flow as qc_flow
import flows.recorder_flow as recorder_flow
import flows.reconcile_flow as reconcile_flow
import flows.warden as warden

FLOWS_MODULES = (
    warden,
    deploy,
    recorder_flow,
    qc_flow,
    mentor_flow,
    allocator_flow,
    bench_flow,
    reconcile_flow,
    artifacts,
)

FORBIDDEN_RECORDER_TOKENS = (
    "run_recorder",
    "start_recorder",
    "stop_recorder",
    "restart_recorder",
    "systemctl",
    "subprocess",
)


def _imported_and_called_names(module) -> "set[str]":
    """Names actually imported, plus every ``ast.Name``/``ast.Attribute``
    identifier referenced in *code* (defs, calls, imports) — not the module's
    docstring or any other string literal.
    """
    tree = ast.parse(inspect.getsource(module))
    names: "set[str]" = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def test_no_module_in_flows_imports_or_calls_recorder_process_control():
    for module in FLOWS_MODULES:
        used = _imported_and_called_names(module)
        for token in FORBIDDEN_RECORDER_TOKENS:
            assert not any(token in name for name in used), (
                f"{module.__name__} references {token!r} in code (not docstring)"
            )


def test_alerter_contract_exposes_only_send():
    public_methods = [
        name for name, value in vars(contracts.Alerter).items()
        if not name.startswith("_") and callable(value)
    ]
    assert public_methods == ["send"]


def test_no_module_in_flows_reads_or_polls_alert_channels():
    forbidden = ("read_messages", "poll_replies", "on_message", "listen", "get_updates")
    for module in FLOWS_MODULES:
        used = _imported_and_called_names(module)
        for token in forbidden:
            assert token not in used, f"{module.__name__} references {token!r} in code"


# 3. Nothing here moves capital, and the only thing any loop persists is a
#    description of what it read and what it proposes.

FORBIDDEN_CAPITAL_TOKENS = (
    "submit_order",
    "place_order",
    "create_order",
    "cancel_order",
    "modify_order",
    "send_order",
    "close_position",
    "market_order",
    "limit_order",
    "kill_switch",
    "set_risk",
    "apply_allocation",
)


def test_no_module_in_flows_calls_anything_that_moves_capital():
    for module in FLOWS_MODULES:
        used = _imported_and_called_names(module)
        for token in FORBIDDEN_CAPITAL_TOKENS:
            assert not any(token in name for name in used), (
                f"{module.__name__} references {token!r} in code (not docstring); only the "
                "allocator plus explicit human approval move capital (CLAUDE.md)"
            )


def test_the_only_writer_in_this_package_is_the_artifact_store():
    """Persistence is centralised so "what can this package write?" has one
    answer. Every other module goes through ``flows.artifacts``, whose names
    cannot traverse out of the artifact root.
    """
    for module in FLOWS_MODULES:
        if module is artifacts:
            continue
        used = _imported_and_called_names(module)
        for token in ("open", "write_text", "write_bytes", "mkdir", "unlink", "rmtree"):
            assert token not in used, (
                f"{module.__name__} writes to the filesystem directly; artifacts go through "
                "flows.artifacts.ArtifactStore"
            )
