"""Read-only Supabase queries feeding the Chronicle (SPEC §16, RULES §7).

STRICTLY READ-ONLY, same invariant as ``mission_control/data.py`` (D-045,
D-019, D-030): every method ends in ``.select(...).execute()``, nothing else.
``tests/chronicle/test_readonly_guard.py`` asserts this by inspecting the
source, mirroring ``tests/mission_control/test_readonly_guard.py``.

**Paginated (turning-point C7).** A bare ``.select("*")`` returns at most one
server page: PostgREST enforces a max-rows cap (commonly 1000) and truncates
*without an error*, so a Chronicle built from a roster past the cap would be
missing tributes — including deaths — and would look exactly like a complete
one. The roster is nowhere near 1000 today, which is why this was a dormant
finding (``docs/redteam-report.md`` §6) rather than a live bug; it is fixed now
because the fix costs one loop and the failure mode is silent.

Two things make the loop honest rather than decorative:

* it keeps asking until a short page proves the end of the table, so the cap's
  exact value does not have to be known here; and
* it **refuses** rather than looping or truncating if the client appears to
  ignore ``.range()`` — a client that returns the same page forever, or a page
  bigger than the one requested, cannot be paginated, and "we could not prove
  we read it all" must not resolve to "we read it all".

The real ``supabase-py`` client is imported lazily, inside
:func:`build_client`, never at module load (D-031 pattern) — this module and
its tests import cleanly with only ``requirements-core.txt`` installed.
"""
from __future__ import annotations

from typing import Any, List, Optional

from chronicle.config import ChronicleConfig, CredentialsNotConfigured
from chronicle.errors import ChronicleReadError

#: Rows requested per round trip. Sized at the common PostgREST ``max-rows``
#: cap: asking for more than the server will ever return would make a full
#: page indistinguishable from a truncated one, which is the whole problem.
PAGE_SIZE = 1000

#: Rows after which the reader stops and complains instead of paging forever.
#: A roster of a million tributes is a bug in the query or the table, not a
#: research log; an unbounded loop against a misbehaving server is worse than
#: either.
MAX_ROWS = 200_000


def build_client(config: Optional[ChronicleConfig] = None) -> Any:
    """Construct a ``supabase-py`` client from env credentials.

    Raises :class:`CredentialsNotConfigured` before ever importing the
    ``supabase`` package if the env vars are missing.
    """
    config = config or ChronicleConfig()
    if not config.supabase_url or not config.supabase_service_key:
        raise CredentialsNotConfigured(
            "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in the environment "
            "(.env, never committed) to read the Chronicle's source data."
        )
    from supabase import create_client  # lazy: heavy dep, see module docstring

    return create_client(config.supabase_url, config.supabase_service_key)


class ChronicleReader:
    """Every query the Chronicle generator needs, and nothing else.

    Takes a ``supabase-py`` client (or any object exposing the same
    ``.table(name).select(...).range(...).execute()`` chain — see
    ``tests/chronicle/fakes.py``) so tests never touch a live database.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def tributes(self) -> "list[dict]":
        """Every tribute row on record — the Chronicle never filters at read time.

        Any status selection (e.g. graveyard-only for the kill list) happens
        downstream in :mod:`chronicle.generator`, over the full result of
        this call — never here, so a query-level filter can never become the
        place a tribute quietly goes missing.
        """
        return self._select_all("tributes")

    def verdicts(self) -> "list[dict]":
        """Every verdict row on record, across every tribute."""
        return self._select_all("verdicts")

    # ------------------------------------------------------------- internals

    def _select_all(self, table: str) -> "list[dict]":
        """Read a whole table, one server page at a time. Never truncates quietly."""
        rows: List[dict] = []
        previous: "Optional[list]" = None
        offset = 0
        while True:
            response = (
                self._client.table(table)
                .select("*")
                .range(offset, offset + PAGE_SIZE - 1)
                .execute()
            )
            page = list(getattr(response, "data", None) or [])

            if len(page) > PAGE_SIZE:
                raise ChronicleReadError(
                    f"reading {table!r}: asked for {PAGE_SIZE} rows from offset {offset} and got "
                    f"{len(page)} — this client is ignoring .range(), so a truncated table would "
                    "be indistinguishable from a complete one"
                )
            if page and page == previous:
                raise ChronicleReadError(
                    f"reading {table!r}: the page at offset {offset} is identical to the previous "
                    "page, so .range() is not advancing. Completeness cannot be proven and the "
                    "Chronicle will not be built from a possibly-truncated read"
                )

            rows.extend(page)
            if len(page) < PAGE_SIZE:
                return rows
            if len(rows) >= MAX_ROWS:
                raise ChronicleReadError(
                    f"reading {table!r}: passed {MAX_ROWS} rows without reaching the end of the "
                    "table; refusing to keep paging"
                )
            previous = page
            offset += PAGE_SIZE
