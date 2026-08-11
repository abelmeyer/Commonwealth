"""Attack surface 1c — can a completion happen whose spend is not recorded?

The claim under attack: every ``complete()`` writes one ``llm_api`` row the
Bursar can read, and ``_record_spend``'s own comment — "Spend tracking must
never take down an already-successful completion".

Three ways a real, billed completion produces no usable spend row, and one way
it destroys the completion instead:

* the response carries no ``usage`` block -> silent no-op, no row, no warning;
* the configured model is not in the sticker table (``LLMCLIENTS_*_MODEL`` is
  an env-settable field) -> a row that says ``est. 0.0000`` for real tokens;
* the model id contains the ledger's ``|`` column delimiter -> a row the Bursar
  parser drops as malformed, so the spend vanishes from the accounting;
* a non-numeric ``usage`` value -> ``ValueError`` escapes ``complete()`` after
  the API has already been paid, which is exactly the failure the guard around
  ``record_usage`` (``except OSError``) was written to prevent.
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal

import pytest

from bursar.parser import parse_ledger_dir
from llmclients import AnthropicClient, TransportResponse
from llmclients.config import ModelTier
from llmclients.ledger import record_usage


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-REDTEAM-II")


def _client(tmp_path, payload, model=None):
    def transport(url, body, headers, timeout):
        return TransportResponse(status=200, body=json.dumps(payload).encode("utf-8"))

    client = AnthropicClient(transport=transport, sleep=lambda _s: None, ledger_dir=tmp_path)
    if model is not None:
        object.__setattr__(client, "_model", model)
    return client


def _spend_rows(tmp_path):
    rows, _errors = parse_ledger_dir(tmp_path)
    return rows


def _parse_errors(tmp_path):
    _rows, errors = parse_ledger_dir(tmp_path)
    return errors


# --------------------------------------------------------------------- armor


def test_a_normal_completion_writes_one_readable_spend_row(tmp_path):
    text = _client(
        tmp_path,
        {
            "content": [{"type": "text", "text": "hello"}],
            "usage": {"input_tokens": 1_000_000, "output_tokens": 1_000_000},
        },
    ).complete("hi")
    assert text == "hello"
    rows = _spend_rows(tmp_path)
    assert len(rows) == 1
    assert rows[0].amount_usd == Decimal("6.0000")  # haiku sticker: 1.00 in + 5.00 out
    assert rows[0].is_estimate is True


def test_a_ledger_write_failure_does_not_destroy_the_completion(tmp_path, monkeypatch):
    """The documented OSError guard works: the answer survives a broken disk."""
    import llmclients.anthropic_client as module

    def exploding(**kwargs):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(module, "record_usage", exploding)
    text = _client(
        tmp_path,
        {
            "content": [{"type": "text", "text": "survived"}],
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    ).complete("hi")
    assert text == "survived"


def test_the_ledger_module_only_ever_appends(tmp_path):
    """Two rows, and the first is still a byte-prefix of the file."""
    record_usage(
        ledger_dir=tmp_path, on_date=dt.date(2026, 8, 11), model="claude-haiku-4-5",
        tier=ModelTier.CHEAP, input_tokens=10, output_tokens=10, cost_usd=Decimal("0.0001"),
    )
    path = tmp_path / "2026-08.md"
    first = path.read_bytes()
    record_usage(
        ledger_dir=tmp_path, on_date=dt.date(2026, 8, 11), model="claude-haiku-4-5",
        tier=ModelTier.CHEAP, input_tokens=10, output_tokens=10, cost_usd=Decimal("0.0001"),
    )
    assert path.read_bytes().startswith(first)


# ------------------------------------------------------------------ the hole


def test_a_completion_with_no_usage_block_writes_no_row_at_all(tmp_path):
    """Documents reality (passing): 5,000 characters of billed output, no row."""
    text = _client(tmp_path, {"content": [{"type": "text", "text": "A" * 5000}]}).complete("hi")
    assert len(text) == 5000
    assert _spend_rows(tmp_path) == []


@pytest.mark.xfail(
    strict=True,
    reason="R3a: _record_spend returns silently when the response has no usage block, so a "
    "billed completion leaves no trace. Fix: write a row with unknown token counts (or an "
    "explicit 'unmetered' marker) instead of returning.",
)
def test_a_completion_with_no_usage_block_should_still_leave_a_trace(tmp_path):
    _client(tmp_path, {"content": [{"type": "text", "text": "A" * 5000}]}).complete("hi")
    assert _spend_rows(tmp_path), "a billed completion recorded nothing"


@pytest.mark.xfail(
    strict=True,
    reason="R3b: estimate_cost_usd returns 0 for a model missing from the sticker table, and "
    "the model id is env-settable (LLMCLIENTS_FRONTIER_MODEL). A model override therefore "
    "zeroes the spend counter silently. Fix: record the row with a loud 'UNPRICED' marker "
    "rather than 0.0000.",
)
def test_an_unpriced_model_should_not_record_a_zero_dollar_row(tmp_path):
    _client(
        tmp_path,
        {
            "content": [{"type": "text", "text": "x"}],
            "usage": {"input_tokens": 900_000, "output_tokens": 900_000},
        },
        model="claude-some-model-released-after-this-table",
    ).complete("hi")
    rows = _spend_rows(tmp_path)
    assert rows and rows[0].amount_usd > 0, f"1.8M tokens recorded as {rows[0].amount_usd}"


@pytest.mark.xfail(
    strict=True,
    reason="R3c: the note is interpolated into a '|'-delimited markdown row with no escaping, "
    "and the model id comes from config. A model id containing '|' produces a row the Bursar "
    "drops as malformed, so real spend disappears from the accounting. Fix: escape '|' in "
    "record_usage (observatory.memo_render already does this for its own reason strings).",
)
def test_a_pipe_in_the_model_id_should_not_delete_the_row_from_the_accounting(tmp_path):
    record_usage(
        ledger_dir=tmp_path, on_date=dt.date(2026, 8, 11), model="claude-opus-5 | x | y",
        tier=ModelTier.FRONTIER, input_tokens=1_000_000, output_tokens=1_000_000,
        cost_usd=Decimal("30.00"),
    )
    rows = _spend_rows(tmp_path)
    assert sum(r.amount_usd for r in rows) == Decimal("30.0000"), (
        f"$30 of spend vanished; parse errors: {[str(e) for e in _parse_errors(tmp_path)]}"
    )


@pytest.mark.xfail(
    strict=True,
    reason="R3d: _record_spend catches OSError only, so a malformed usage value raises "
    "ValueError out of complete() AFTER the API call was billed — destroying the answer the "
    "module's own comment says must never be discarded. Fix: catch Exception around the whole "
    "spend block, or coerce defensively.",
)
def test_a_malformed_usage_value_should_not_destroy_a_paid_for_completion(tmp_path):
    text = _client(
        tmp_path,
        {
            "content": [{"type": "text", "text": "the answer"}],
            "usage": {"input_tokens": "many", "output_tokens": 3},
        },
    ).complete("hi")
    assert text == "the answer"


def test_the_spend_row_carries_no_identifier_that_would_catch_a_double_count(tmp_path):
    """Documents reality (passing): two identical calls write two identical rows.

    There is no request id, no MLflow run id, no idempotency key — so a retried
    batch job double-counts and a hand-typed row is indistinguishable from a
    recorded one. The Bursar sums whatever it finds.
    """
    for _ in range(2):
        record_usage(
            ledger_dir=tmp_path, on_date=dt.date(2026, 8, 11), model="claude-haiku-4-5",
            tier=ModelTier.CHEAP, input_tokens=10, output_tokens=10, cost_usd=Decimal("0.0001"),
        )
    body = [line for line in (tmp_path / "2026-08.md").read_text().splitlines() if "llm_api" in line]
    assert len(body) == 2 and body[0] == body[1]
