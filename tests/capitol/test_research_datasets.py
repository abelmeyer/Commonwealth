"""``datasets.json`` — District 2's research data, and the licence that governs it.

The WRDS/CRSP licence is academic: research and teaching only, no
redistribution, no sharing outside the account holder (D-142). ``datasets.json``
is a **published** artefact — it is served by the Capitol to anyone with the
URL — so the licence is not a policy this file documents, it is a constraint
this file must be structurally incapable of breaking.

Hence the central test here: build the snapshot over a membership table full of
recognisable tickers and assert that not one of them appears anywhere in the
serialised JSON. A test that only checked the *shape* of ``coverage`` would pass
just as happily on a builder that had started emitting a ticker list, which is
the failure this module exists to make impossible.

The other axis is honesty about what this machine can see. Three per-dataset
states — ``ready`` / ``licensed`` / ``unavailable`` — and the third one is the
one that matters: CI and the droplet have no WRDS credentials, and "we could
not look from here" must never render as "District 2 has no research data".
"""
from __future__ import annotations

import json
import shutil

import pytest

from capitol.export.config import CapitolConfig
from capitol.export.envelope import dumps
from capitol.export.snapshots import (
    RESEARCH_ACCESS_LINE,
    RESEARCH_SENTENCE,
    ExportContext,
    build_datasets,
)

#: Famous failures and one survivor. Every one of these is a security
#: identifier; none may ever leave the gitignored data/ tree.
LICENSED_TICKERS = ("ENRNQ", "LEHMQ", "WCOEQ", "BEARS", "AAPL", "MSFT")


def _world(tmp_path, repo_root, *, with_table=True, with_doc=True):
    root = tmp_path / "world"
    (root / "docs").mkdir(parents=True)
    if with_doc:
        shutil.copy(repo_root / "docs" / "wrds.md", root / "docs" / "wrds.md")
    if with_table:
        import pandas as pd

        path = root / "data" / "d2" / "universe.csv.gz"
        path.parent.mkdir(parents=True)
        n = len(LICENSED_TICKERS)
        pd.DataFrame(
            {
                "venue": ["ALPACA"] * n,
                "symbol": list(LICENSED_TICKERS),
                "listed_ts": pd.to_datetime(
                    ["1986-07-01", "1994-02-01", "1989-11-10", "1962-01-02",
                     "1980-12-12", "1986-03-13"], utc=True
                ),
                "delisted_ts": pd.to_datetime(
                    ["2004-01-15", "2008-09-17", "2002-07-22", "2008-05-30", None, None],
                    utc=True,
                ),
            }
        ).to_csv(path, index=False, compression="infer")
    return root


def _build(root, *, username="a-wrds-account"):
    config = CapitolConfig(_env_file=None)
    config.wrds_username = username
    return build_datasets(ExportContext(repo_root=root, config=config))


# ------------------------------------------------------------ the licence

def test_not_one_licensed_row_reaches_the_published_snapshot(tmp_path, repo_root):
    """THE test. Recognisable tickers go in; none may come out.

    Checked against the serialised bytes, not the object graph, because that is
    what is actually published — and case-insensitively, so a builder that
    lower-cased a symbol on the way through would not slip past.
    """
    snapshot = _build(_world(tmp_path, repo_root))
    served = dumps(snapshot.to_object({"generated_at_utc": "2026-09-12T00:00:00Z",
                                       "git_sha": "0" * 40, "git_dirty": False}))
    haystack = served.lower()
    for ticker in LICENSED_TICKERS:
        assert ticker.lower() not in haystack, (
            f"{ticker} reached datasets.json — the WRDS academic licence forbids "
            "redistributing a single row, and this file is published (D-142)"
        )


def test_the_licence_test_can_actually_fail(tmp_path, repo_root):
    """A guard that cannot fire proves nothing (schemas/README.md's own rule)."""
    snapshot = _build(_world(tmp_path, repo_root))
    served = dumps(snapshot.to_object({"generated_at_utc": "2026-09-12T00:00:00Z",
                                       "git_sha": "0" * 40, "git_dirty": False}))
    poisoned = served.replace('"datasets"', '"ENRNQ"', 1)
    assert "enrnq" in poisoned.lower()


def test_coverage_is_counts_and_date_spans_and_nothing_else(tmp_path, repo_root):
    snapshot = _build(_world(tmp_path, repo_root))
    ready = [d for d in snapshot.data["datasets"] if d["status"] == "ready"]
    assert ready, "the membership table should make crsp.dsenames ready"
    coverage = ready[0]["coverage"]
    assert set(coverage) <= {
        "listing_intervals", "distinct_tickers", "with_delisting_date",
        "first_listed", "last_listed",
    }
    assert coverage["listing_intervals"] == len(LICENSED_TICKERS)
    assert coverage["distinct_tickers"] == len(LICENSED_TICKERS)
    assert coverage["with_delisting_date"] == 4
    # spans are dates, not timestamps carrying a machine's clock
    assert coverage["first_listed"] == "1962-01-02"
    assert coverage["last_listed"] == "1994-02-01"


def test_no_credential_hostname_or_home_path_appears(tmp_path, repo_root):
    """CONTRACT rule 6, on the file that reads a credentialled source."""
    snapshot = _build(_world(tmp_path, repo_root), username="secret-wrds-login")
    served = dumps(snapshot.to_object({"generated_at_utc": "2026-09-12T00:00:00Z",
                                       "git_sha": "0" * 40, "git_dirty": False}))
    assert "secret-wrds-login" not in served
    assert ".pgpass" not in served
    for fragment in ("/Users/", "/home/", "wrds-cloud", "postgres://", str(tmp_path)):
        assert fragment not in served, fragment


# ------------------------------------------------- the three honest states

def test_the_membership_table_makes_exactly_its_own_query_ready(tmp_path, repo_root):
    """The artefact vouches for ``crsp.dsenames`` and for nothing else.

    ``WRDSEquityDataSource.listings()`` reads ``crsp.dsenames`` alone, so the
    table it writes proves that query works and says nothing about ``crsp.dsf``
    or ``crsp.dsedelist``. Marking those ready too would be an inferred green.
    """
    snapshot = _build(_world(tmp_path, repo_root))
    by_id = {d["id"]: d for d in snapshot.data["datasets"]}
    assert by_id["crsp.dsenames"]["status"] == "ready"
    assert by_id["crsp.dsenames"]["evidence"] == "data/d2/universe.csv.gz"
    assert by_id["crsp.dsf"]["status"] == "licensed"
    assert by_id["crsp.dsedelist"]["status"] == "licensed"
    assert "coverage" not in by_id["crsp.dsf"]


def test_no_credentials_reads_could_not_look_never_not_licensed(tmp_path, repo_root):
    """CI and the droplet. The snapshot is still written, and still says the
    datasets are licensed — it just cannot prove anything from here."""
    snapshot = _build(_world(tmp_path, repo_root, with_table=False), username=None)
    assert snapshot.status == "live"
    assert snapshot.data["datasets"]
    for dataset in snapshot.data["datasets"]:
        assert dataset["status"] == "unavailable"
        assert dataset["access"] == RESEARCH_ACCESS_LINE
        assert "NOT 'not licensed'" in dataset["status_note"]
        # never a fabricated zero for a dataset we could not look at
        assert "coverage" not in dataset


def test_an_unreadable_inventory_is_unavailable_not_empty(tmp_path, repo_root):
    """"We could not read which datasets are licensed" is not "there are none"."""
    snapshot = _build(_world(tmp_path, repo_root, with_doc=False, with_table=False))
    assert snapshot.status == "unavailable"
    assert snapshot.data["datasets"] == []
    assert "NOT 'District 2 has no research data'" in snapshot.note


def test_an_inventory_with_no_verdict_yet_is_empty_not_unavailable(tmp_path, repo_root):
    """The doc exists but the preflight has not ruled — honestly empty."""
    root = _world(tmp_path, repo_root, with_table=False)
    doc = root / "docs" / "wrds.md"
    text = doc.read_text(encoding="utf-8")
    doc.write_text(text.replace("Present:", "Expected:").replace("Absent:", "Missing:"),
                   encoding="utf-8")
    snapshot = _build(root)
    assert snapshot.status == "empty"
    assert snapshot.data["datasets"] == []
    assert "check_wrds_access" in snapshot.note


def test_the_snapshot_is_written_on_a_machine_with_neither_doc_nor_table(tmp_path, repo_root):
    """CONTRACT rule 4: a missing source is never a missing file."""
    root = tmp_path / "bare"
    root.mkdir()
    snapshot = _build(root, username=None)
    assert snapshot.name == "datasets"
    assert snapshot.status == "unavailable"
    assert snapshot.note


# ------------------------------------------------------- what it says, plainly

def test_every_dataset_carries_the_licence_line_and_the_research_sentence(tmp_path, repo_root):
    snapshot = _build(_world(tmp_path, repo_root))
    assert snapshot.data["access"] == RESEARCH_ACCESS_LINE
    assert snapshot.data["sentence"] == RESEARCH_SENTENCE
    assert "never traded" in RESEARCH_ACCESS_LINE
    assert "paper-only by design" in RESEARCH_SENTENCE
    for dataset in snapshot.data["datasets"]:
        assert dataset["access"] == RESEARCH_ACCESS_LINE
        assert dataset["note"] == RESEARCH_SENTENCE


def test_the_d2_holdout_is_stated_on_every_slate_dataset_and_refused_at_source(
    tmp_path, repo_root
):
    """RULES §1: 2024-07-01 → 2026-06-30, fixed, and refused before any SQL."""
    snapshot = _build(_world(tmp_path, repo_root))
    slate = [d for d in snapshot.data["datasets"] if d.get("district") == "D2"]
    assert slate, "the CRSP tables are on District 2's pre-registered slate"
    for dataset in slate:
        assert dataset["holdout"] == {
            "district": "D2",
            "start": "2024-07-01",
            "end": "2026-06-30",
            "refused_at_source": True,
        }


def test_only_libraries_the_doc_records_as_present_are_listed(tmp_path, repo_root):
    """No invented libraries, and nothing the preflight found absent."""
    snapshot = _build(_world(tmp_path, repo_root))
    libraries = {d["library"] for d in snapshot.data["datasets"]}
    # docs/wrds.md's own Present line, as of the 2026-09-12 preflight
    assert libraries == {"crsp", "comp", "ibes", "ff", "tfn", "wrdssec",
                         "taqmsec", "optionm", "trace"}
    assert "audit" not in libraries, "docs/wrds.md records audit as absent"


def test_dataset_ids_are_stable_and_unique(tmp_path, repo_root):
    snapshot = _build(_world(tmp_path, repo_root))
    ids = [d["id"] for d in snapshot.data["datasets"]]
    assert len(ids) == len(set(ids))
    for required in ("crsp.dsf", "crsp.dsenames", "crsp.dsedelist"):
        assert required in ids
