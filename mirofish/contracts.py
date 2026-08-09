"""The value types a forecast is made of, and the economic-only door (SPEC §4).

Everything here is frozen. A registered forecast is a historical claim: once it
exists, the only honest operations on it are *read* and *score*. Python cannot
make an object truly immutable, but ``frozen=True`` means mutating one is a
``FrozenInstanceError`` at the line that tried, not a silently different number
in tomorrow's calibration table.

**No sports, structurally.** SPEC §4 restricts D3 to economic/financial
contracts (the user is in NY; sports event contracts are legally contended).
That is enforced three ways here, deliberately redundantly, because a filter
someone forgets to apply is not a constraint:

1. :class:`Category` has no sports member, so a sports contract cannot be
   *expressed* — there is no enum value to give it.
2. The series ticker must appear in the D3 economic universe allowlist
   (``config/d3_universe.yaml``, read-only — the poller's own source of truth,
   so the two cannot drift).
3. A denylist of sports vocabulary is checked against the ticker and the
   question text, which catches a mislabelled contract that satisfies (1) and
   (2) by accident.

Rule 2 is the load-bearing one: it is an allowlist, so a new contract family is
excluded until someone adds it to a reviewed config file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional

from mirofish.errors import NonEconomicContract

# The repo root, two levels up from this file. Used only to read the poller's
# universe config; this package never writes outside its own record file.
_REPO_ROOT = Path(__file__).resolve().parent.parent
D3_UNIVERSE_CONFIG = _REPO_ROOT / "config" / "d3_universe.yaml"


class Category(str, Enum):
    """Permitted D3 contract families. There is deliberately no sports member."""

    INFLATION = "inflation"      # CPI, PCE, inflation expectations
    RATES = "rates"              # Fed funds target, policy decisions
    LABOR = "labor"              # payrolls, unemployment, claims
    GROWTH = "growth"            # GDP, industrial production
    MACRO_OTHER = "macro_other"  # other economic/financial releases


class Outcome(str, Enum):
    """How a binary contract settled.

    ``VOID`` exists because Kalshi can void a market. A voided contract has no
    truth value, so it is recorded and then EXCLUDED from scoring rather than
    being scored as a NO — treating "never happened" as "did not happen" would
    quietly reward every forecast that said no.
    """

    YES = "yes"
    NO = "no"
    VOID = "void"

    @property
    def indicator(self) -> int:
        """1 for YES, 0 for NO. Raises for VOID, which has no truth value."""
        if self is Outcome.VOID:
            raise ValueError("a voided contract has no outcome indicator; exclude it from scoring")
        return 1 if self is Outcome.YES else 0


# Sports vocabulary, matched case-insensitively against ticker and question as
# defence in depth behind the allowlist. Whole-word matching only: "NBA" must
# not fire on "NBAND", and the words below are chosen to be ones no economic
# release uses. This list is a backstop; the allowlist is the constraint.
_SPORTS_TERMS = (
    "nba", "nfl", "nhl", "mlb", "ncaa", "ufc", "pga", "atp", "wta", "fifa",
    "superbowl", "super bowl", "world series", "playoff", "playoffs", "olympics",
    "soccer", "football", "basketball", "baseball", "hockey", "tennis", "golf",
    "boxing", "wrestling", "cricket", "rugby", "nascar", "grand prix", "formula 1",
    "touchdown", "home run", "sports",
)
_SPORTS_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t in _SPORTS_TERMS) + r")\b",
                        re.IGNORECASE)


def economic_universe(config_path: Optional[Path] = None) -> "frozenset[str]":
    """The allowed D3 series tickers, read from the poller's own config.

    Read-only: this is ``config/d3_universe.yaml``, owned by the recording side
    (D-002, economic contracts only). Reading it rather than restating it means
    the forecast harness and the recorder cannot disagree about what D3 is.

    A missing or unreadable config yields an EMPTY allowlist, which refuses
    everything. That is the fail-closed direction: a harness that silently
    accepts every ticker because it could not find its config would admit
    exactly the contracts this function exists to exclude.
    """
    path = Path(config_path) if config_path is not None else D3_UNIVERSE_CONFIG
    try:
        import yaml  # requirements-core; imported here so an import error is local

        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ImportError, ValueError):
        return frozenset()
    series = loaded.get("series") if isinstance(loaded, dict) else None
    if not isinstance(series, (list, tuple)):
        return frozenset()
    return frozenset(str(s).strip().upper() for s in series if str(s).strip())


def series_of(event_ticker: str) -> str:
    """The series prefix of a Kalshi market ticker (``KXCPIYOY-25AUG-T3.2`` -> ``KXCPIYOY``)."""
    return str(event_ticker).strip().upper().split("-", 1)[0]


@dataclass(frozen=True)
class ContractRef:
    """One D3 binary contract, checked economic at construction.

    ``__post_init__`` is where the SPEC §4 door lives, so there is no way to
    hold a ``ContractRef`` for a sports contract — not a validated one and not
    an unvalidated one.
    """

    event_ticker: str
    question: str
    category: Category
    allowed_series: Optional[Iterable[str]] = None

    def __post_init__(self) -> None:
        ticker = str(self.event_ticker).strip()
        if not ticker:
            raise NonEconomicContract(self.event_ticker, "empty ticker")
        if not str(self.question).strip():
            raise NonEconomicContract(ticker, "a contract must carry its question text")
        if not isinstance(self.category, Category):
            raise NonEconomicContract(
                ticker, f"category must be a mirofish.Category, got {type(self.category).__name__}"
            )

        allowed = (
            frozenset(str(s).strip().upper() for s in self.allowed_series)
            if self.allowed_series is not None
            else economic_universe()
        )
        series = series_of(ticker)
        if series not in allowed:
            raise NonEconomicContract(
                ticker,
                f"series {series!r} is not in the D3 economic universe "
                f"({sorted(allowed) or 'the allowlist is empty'}); "
                "extend config/d3_universe.yaml through a reviewed change if it belongs there",
            )

        hit = _SPORTS_RE.search(ticker) or _SPORTS_RE.search(str(self.question))
        if hit:
            raise NonEconomicContract(
                ticker, f"sports vocabulary in ticker/question: {hit.group(0)!r} (SPEC §4)"
            )

        object.__setattr__(self, "event_ticker", ticker)
        object.__setattr__(self, "question", str(self.question).strip())
        object.__setattr__(self, "allowed_series", None)  # not part of identity

    @property
    def series(self) -> str:
        return series_of(self.event_ticker)


@dataclass(frozen=True)
class MarketQuote:
    """The market's own probability at a moment, from the recorded book.

    Both sides are kept, not just the mid: a 40/60 book and a 49/51 book give
    the same mid and are not the same benchmark, and the width is what tells a
    reader whether "beat the market" cleared the spread.

    Prices are integer cents on the YES contract, matching the recorded
    ``kalshi_book`` schema exactly (``cornucopia.recorder.schemas``).
    """

    yes_bid_cents: int
    yes_ask_cents: int
    quote_known_ts: str  # ISO-8601 UTC; the recorded known_ts of the snapshot used
    depth_yes: int = 0
    depth_no: int = 0

    @property
    def mid_probability(self) -> float:
        return (self.yes_bid_cents + self.yes_ask_cents) / 200.0

    @property
    def spread_cents(self) -> int:
        return self.yes_ask_cents - self.yes_bid_cents

    def to_dict(self) -> "dict":
        return {
            "yes_bid_cents": self.yes_bid_cents,
            "yes_ask_cents": self.yes_ask_cents,
            "quote_known_ts": self.quote_known_ts,
            "depth_yes": self.depth_yes,
            "depth_no": self.depth_no,
            "mid_probability": self.mid_probability,
        }


@dataclass(frozen=True)
class BaseRate:
    """The dumb benchmark, with its provenance attached.

    ``source`` and ``method`` are mandatory. A base rate is trivially
    manipulable after the fact — "the historical frequency" can be computed
    over whichever window makes the forecast look good — so the record stores
    where the number came from and how it was derived, fixed at registration
    time along with everything else.
    """

    probability: float
    source: str
    method: str

    def __post_init__(self) -> None:
        p = float(self.probability)
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"base rate must be a probability in [0, 1], got {p}")
        if not str(self.source).strip() or not str(self.method).strip():
            raise ValueError(
                "a base rate must carry its source and method; an unattributed base rate "
                "can be chosen after the outcome is known"
            )
        object.__setattr__(self, "probability", p)
        object.__setattr__(self, "source", str(self.source).strip())
        object.__setattr__(self, "method", str(self.method).strip())

    def to_dict(self) -> "dict":
        return {"probability": self.probability, "source": self.source, "method": self.method}


@dataclass(frozen=True)
class Forecast:
    """What the forecaster claims, and nothing else.

    Deliberately excludes the timestamp, the market price and the base rate:
    those are captured by the record and the seam from trusted sources. A
    forecaster — human or model — supplies a probability and its reasoning.
    It never supplies its own clock or its own benchmark.
    """

    probability: float
    rationale: str
    forecaster: str = "mirofish"
    model_id: str = ""

    def __post_init__(self) -> None:
        p = float(self.probability)
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"forecast probability must be in [0, 1], got {p}")
        if not str(self.rationale).strip():
            raise ValueError(
                "a forecast must carry its reasoning — an unexplained probability cannot be "
                "audited and cannot be argued against later"
            )
        object.__setattr__(self, "probability", p)
        object.__setattr__(self, "rationale", str(self.rationale).strip())
        object.__setattr__(self, "forecaster", str(self.forecaster).strip() or "mirofish")
        object.__setattr__(self, "model_id", str(self.model_id).strip())

    def to_dict(self) -> "dict":
        return {
            "probability": self.probability,
            "rationale": self.rationale,
            "forecaster": self.forecaster,
            "model_id": self.model_id,
        }
