"""MiroFish exceptions. Every rejection is loud and carries its reason.

A forecasting harness whose failure mode is a silent skip is worse than no
harness: the forecasts that quietly failed to register are exactly the ones
that would have scored badly. So nothing in this package returns ``None`` to
mean "refused" — it raises, with the specific rule that refused it.

:class:`ForecastAfterResolution` is the one this track exists for. It is
raised, never logged-and-continued, and there is no flag that turns it off.
"""
from __future__ import annotations

from typing import Optional


class MiroFishRejected(Exception):
    """Base class: something was refused entry to the record."""


class NonEconomicContract(MiroFishRejected):
    """The contract is not an economic/financial one (SPEC §4: no sports).

    D3 records economic/financial contracts only — sports contracts are out
    of scope for state-law reasons, not preference, so the refusal is a hard
    error at construction rather than a filter someone can forget to apply.
    """

    def __init__(self, ticker: str, reason: str) -> None:
        self.ticker = ticker
        self.reason = reason
        super().__init__(f"{ticker}: refused as a non-economic contract — {reason}")


class ForecastAfterResolution(MiroFishRejected):
    """A forecast was offered for an event that has already resolved.

    THE invariant (SPEC §10, RULES §4): a MiroFish prediction is pre-registered
    with a timestamp BEFORE resolution. A forecast made with the answer in hand
    is not a forecast, and a record that merely discourages one is a record
    whose calibration numbers mean nothing.
    """

    def __init__(self, event_ticker: str, forecast_ts: str, resolution_ts: str) -> None:
        self.event_ticker = event_ticker
        self.forecast_ts = forecast_ts
        self.resolution_ts = resolution_ts
        super().__init__(
            f"{event_ticker}: refused — a forecast timestamped {forecast_ts} cannot be "
            f"registered against an event whose resolution was recorded at {resolution_ts}. "
            "The record is append-only; there is no path that admits this write."
        )


class AlreadyResolved(MiroFishRejected):
    """A second resolution was offered for an event that already has one.

    Resolutions are facts, and a fact recorded twice is either a duplicate or
    a correction. Neither may overwrite the first: the first is what every
    already-computed score was computed against.
    """

    def __init__(self, event_ticker: str, existing_ts: str) -> None:
        self.event_ticker = event_ticker
        self.existing_ts = existing_ts
        super().__init__(
            f"{event_ticker}: already resolved in this record at {existing_ts}; "
            "a resolution cannot be restated or corrected in place."
        )


class ClockRegression(MiroFishRejected):
    """An entry's recording time precedes the entry already at the tail.

    Append-only storage stops a row being *changed*; it does not by itself stop
    a row being *backdated* into a gap. Requiring the recording clock to be
    non-decreasing closes that: a forecast can only ever be inserted after
    everything already recorded, which is what "pre-registered" has to mean.
    """

    def __init__(self, offered: str, tail: str) -> None:
        self.offered = offered
        self.tail = tail
        super().__init__(
            f"refused — entry recorded at {offered} precedes the record's tail at {tail}; "
            "the recording clock must be non-decreasing."
        )


class RecordTampered(MiroFishRejected):
    """The hash chain does not reproduce — a stored entry was edited or removed.

    The chain cannot *prevent* someone editing the file out of band with a text
    editor. It makes the edit non-deniable: any changed byte, any deleted line,
    any reordering breaks every hash after it, and :meth:`ForecastRecord.verify`
    names the first entry that fails.
    """

    def __init__(self, line_number: int, detail: str) -> None:
        self.line_number = line_number
        self.detail = detail
        super().__init__(
            f"forecast record failed verification at line {line_number}: {detail}. "
            "The stored forecasts can no longer be treated as pre-registered."
        )


class IncompleteRegistration(MiroFishRejected):
    """A registration is missing something scoring cannot be honest without.

    The market price and the base rate are captured AT REGISTRATION, not at
    scoring time, because both move. A forecast registered without them can
    only ever be scored against a benchmark reconstructed after the fact, which
    is the same failure as the forecast itself being reconstructed after the
    fact.
    """

    def __init__(self, event_ticker: str, missing: "list[str]") -> None:
        self.event_ticker = event_ticker
        self.missing = list(missing)
        super().__init__(
            f"{event_ticker}: refused at registration — missing {', '.join(self.missing)}. "
            "A forecast without a market price and a base rate at registration is unscorable."
        )


class UnusableMarketQuote(MiroFishRejected):
    """The recorded book cannot produce an honest market benchmark at ``asof``.

    Raised rather than defaulted. A missing, stale, one-sided or crossed book
    produces a benchmark that is not the market's price, and a benchmark that
    is not the market's price makes "beat the market" unfalsifiable.
    """

    def __init__(self, ticker: str, reason: str, asof: Optional[str] = None) -> None:
        self.ticker = ticker
        self.reason = reason
        self.asof = asof
        at = f" as of {asof}" if asof else ""
        super().__init__(f"{ticker}: no usable market quote{at} — {reason}")


class ForecastUnparseable(MiroFishRejected):
    """The model's output could not be read as a probability, so nothing is registered.

    Fail-closed: a refusal, a truncation, prose instead of JSON, or a
    probability outside [0, 1] all mean *no forecast was made*. Guessing one
    from the text would put a number in the calibration record that no model
    ever committed to.
    """

    def __init__(self, reason: str, raw: str) -> None:
        self.reason = reason
        self.raw = raw
        excerpt = raw if len(raw) <= 300 else raw[:300] + "…"
        super().__init__(f"model output rejected — {reason}; raw={excerpt!r}")


class RoundBudgetExhausted(MiroFishRejected):
    """A MiroFish run hit its round cap without producing a usable forecast.

    SPEC §10 caps runs at 40 rounds. The cap is a cost control and a
    termination guarantee; hitting it is a failed run, not a licence to
    register whatever the last round happened to say.
    """

    def __init__(self, rounds: int) -> None:
        self.rounds = rounds
        super().__init__(
            f"run exhausted its {rounds}-round budget without a usable forecast; "
            "nothing was registered."
        )
