from __future__ import annotations

import pytest

from chronicle.config import ChronicleConfig, CredentialsNotConfigured
from chronicle.errors import ChronicleReadError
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


# ------------------------------------------------------------------ pagination


def _roster(n: int) -> "list[dict]":
    """``n`` tribute rows, the last of which is a death — so a truncated read
    is not merely short, it has lost a tribute the log is obliged to report."""
    rows = [{"id": f"T-{i:05d}", "name": f"tribute {i}", "status": "draft"} for i in range(n - 1)]
    rows.append({"id": "T-LAST", "name": "the last death", "status": "graveyard"})
    return rows


def test_a_roster_past_the_server_row_cap_is_read_whole():
    """The dormant finding in docs/redteam-report.md §6, made live.

    The fake enforces the real PostgREST behaviour: a response is capped at
    ``max_rows`` and nothing says so. With 1005 rows and a cap of 1000, an
    unpaginated ``.select("*").execute()`` returns 1000 and loses five tributes
    — including the graveyard row — with no error. This test fails against the
    pre-C7 reader for exactly that reason.
    """
    rows = _roster(1005)
    reader = ChronicleReader(FakeSupabaseClient({"tributes": rows}))

    fetched = reader.tributes()

    assert len(fetched) == 1005
    assert [r["id"] for r in fetched] == [r["id"] for r in rows]
    assert any(r["status"] == "graveyard" for r in fetched), "the death past the cap was lost"


def test_pagination_terminates_on_a_table_that_is_an_exact_multiple_of_a_page():
    """The off-by-one case: the reader asks once more and gets an empty page,
    rather than deciding it is done after a full one."""
    reader = ChronicleReader(FakeSupabaseClient({"verdicts": _roster(2000)}))

    assert len(reader.verdicts()) == 2000


def test_a_short_table_still_reads_in_one_round_trip():
    client = FakeSupabaseClient({"tributes": ALL_TRIBUTES})

    assert len(ChronicleReader(client).tributes()) == 3


def test_a_client_that_ignores_range_is_refused_rather_than_trusted():
    """Truncated-and-silent is the failure this whole change is about. A client
    that ignores ``.range()`` returns the same capped page forever; the reader
    must say so instead of returning 1000 rows as though they were all of them,
    and instead of paging until it runs out of memory."""
    client = FakeSupabaseClient({"tributes": _roster(1005)}, honour_range=False)

    with pytest.raises(ChronicleReadError, match="not advancing"):
        ChronicleReader(client).tributes()


def test_a_client_that_over_returns_is_refused():
    """No cap and no range handling: the first page comes back larger than the
    window that was asked for, which proves the range was ignored before any
    second page exists to compare against."""
    client = FakeSupabaseClient(
        {"tributes": _roster(1500)}, max_rows=10_000, honour_range=False
    )

    with pytest.raises(ChronicleReadError, match="ignoring .range"):
        ChronicleReader(client).tributes()


def test_pagination_did_not_become_a_place_to_filter():
    """Every status in the source is in the result: the loop reads rows, it does
    not select them."""
    client = FakeSupabaseClient({"tributes": ALL_TRIBUTES})

    statuses = {row["status"] for row in ChronicleReader(client).tributes()}

    assert statuses == {"victor", "cryo", "graveyard"}
