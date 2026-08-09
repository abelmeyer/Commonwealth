from __future__ import annotations

import pytest

from chronicle.config import ChronicleConfig, CredentialsNotConfigured
from chronicle.reader import ChronicleReader, build_client
from chronicle.records import build_entries
from tests.chronicle.fakes import FakeSupabaseClient
from tests.chronicle.fixtures import ALL_TRIBUTES, ALL_VERDICTS


def test_reader_fetches_full_tables_and_feeds_build_entries():
    client = FakeSupabaseClient({"tributes": ALL_TRIBUTES, "verdicts": ALL_VERDICTS})
    reader = ChronicleReader(client)

    entries = build_entries(reader.tributes(), reader.verdicts())

    assert len(entries) == 3
    ids = {e.tribute.id for e in entries}
    assert ids == {"T-0001", "T-0002", "T-0003"}


def test_reader_does_not_filter_at_read_time():
    client = FakeSupabaseClient({"tributes": ALL_TRIBUTES})
    reader = ChronicleReader(client)
    rows = reader.tributes()
    statuses = {r["status"] for r in rows}
    assert statuses == {"victor", "cryo", "graveyard"}


def test_build_client_raises_without_credentials(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)
    with pytest.raises(CredentialsNotConfigured):
        build_client(ChronicleConfig(_env_file=None))
