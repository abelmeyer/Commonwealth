"""District 2 — US equities L/S, PAPER via Alpaca paper API (SPEC §4).

Public surface:

* ``D2District`` — the SPEC §4 ``District`` protocol implementation
  (district.py), composing everything below.
* ``D2Universe`` / ``load_listings`` — PIT membership, wrapping
  ``cornucopia.loaders.PITUniverse`` (universe.py): ``from_config`` reads the
  five-name illustrative fixture in ``config/d2_universe.yaml``,
  ``from_store`` the real CRSP table.
* ``universe_loader`` — writes that real table once from CRSP to
  ``data/d2/universe.csv.gz``, which is gitignored and stays on the machine
  that pulled it (WRDS academic licence, D-142). Imported on demand, never
  from this file: ``python -m districts.d2.universe_loader`` warns about a
  double import when the package pulls the module in first.
* ``EquityDataSource`` / ``FixtureEquityDataSource`` — the D-007 seam: the
  interface a real survivorship-free data source implements, and today's
  deterministic fixture placeholder (datasource.py).
* ``NYSECalendar`` — a procedural US equity trading calendar (calendar.py).
* ``D2CostModel`` — the SPEC §6 cost aggregate for D2 (costs.py).
* ``PaperExecutionAdapter`` — a no-network, no-credential execution stub
  (execute.py); SPEC §4: "Never live in v1."
"""
from .calendar import NYSECalendar
from .costs import D2CostModel
from .datasource import EquityDataSource, FixtureEquityDataSource
from .district import D2District
from .execute import PaperExecutionAdapter
from .universe import D2Universe, load_listings

__all__ = [
    "D2CostModel",
    "D2District",
    "D2Universe",
    "EquityDataSource",
    "FixtureEquityDataSource",
    "NYSECalendar",
    "PaperExecutionAdapter",
    "load_listings",
]
