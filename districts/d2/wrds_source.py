"""WRDS/CRSP as District 2's research data source (D-142).

Wharton Research Data Services carries CRSP — every NYSE/AMEX/Nasdaq security
with delisting returns, the survivorship-free standard — under an ACADEMIC
licence: research and teaching, no commercial use, no redistribution. That is
exactly District 2 as designed (paper-only in v1, SPEC §4): backtests and the
write-up. Three rules are enforced here rather than trusted:

* **No CRSP row is ever written into the repository.** Frames go to
  ``data/`` (gitignored) or stay in memory; nothing in this module writes.
* **The D2 holdout is refused at the source.** RULES §1 fixes D2's holdout at
  2024-07-01 → 2026-06-30 for every tribute, so unlike D1 there is nothing to
  crystallize per tribute: a read whose window touches that interval raises
  :class:`holdout.HoldoutReachError` before any SQL is sent. ``D2District``
  checks the same thing for registered tributes; this is the belt for the
  notebook that never went through a district. The only way past it is the
  named constructor flag ``unlock_holdout_for_final_judgment=True``, which
  must be accompanied by a written reason (it is logged into the frame's
  ``attrs``) — the Gamemakers' final-judgment path, never research.
* **Two timestamps.** ``event_ts`` is the session close; ``known_ts`` is the
  close plus the vendor publication lag (``datasource.PUBLICATION_LAG``) — a
  daily bar is knowable the next morning, not at midnight. Delisting returns
  are stamped on their delisting date.

The ``wrds`` package (and a network) is needed only at connection time: the
class takes any object with ``raw_sql(sql, params=...)`` so the tests inject a
fake and no test ever reaches Wharton.
"""
from __future__ import annotations

from typing import Any, Iterable, List, Optional, Sequence

import pandas as pd

from cornucopia.loaders import Listing
from holdout import HoldoutBoundary, HoldoutReachError

from . import schemas as S
from .datasource import PUBLICATION_LAG

#: RULES §1: "D2 US equities — 2024-07-01 → 2026-06-30. FIXED."
D2_HOLDOUT_START = pd.Timestamp("2024-07-01T00:00:00Z")
D2_HOLDOUT_END = pd.Timestamp("2026-06-30T23:59:59Z")
#: RULES.md header: "holdout locked 2026-07-21".
RULES_LOCKED_AT = pd.Timestamp("2026-07-21T00:00:00Z")

#: The district-wide boundary every WRDS read is checked against.
D2_HOLDOUT = HoldoutBoundary(
    district="D2",
    registered_at=RULES_LOCKED_AT,
    locked_intervals=((D2_HOLDOUT_START, D2_HOLDOUT_END),),
    rule="RULES §1 (D2 fixed holdout, enforced at the WRDS source)",
)

#: CRSP share codes 10/11 = ordinary common shares; exchange codes 1/2/3 =
#: NYSE / AMEX / Nasdaq. The academic convention, stated so it can be changed
#: deliberately rather than drift.
COMMON_SHARE_CODES = (10, 11)
MAJOR_EXCHANGE_CODES = (1, 2, 3)

#: NYSE session open/close as UTC clock times (ET is UTC-4/-5; the calendar
#: module owns the exact DST conversion for bars, this is for listing edges).
_OPEN_UTC = pd.Timedelta(hours=14, minutes=30)
_CLOSE_UTC = pd.Timedelta(hours=21)

LISTINGS_SQL = """
select permno, ticker, namedt, nameendt, shrcd, exchcd, comnam
from crsp.dsenames
where shrcd in %(shrcds)s and exchcd in %(exchcds)s
order by permno, namedt
"""

BARS_SQL = """
select n.ticker, d.permno, d.date, d.openprc, d.askhi, d.bidlo, d.prc, d.vol, d.ret, d.cfacpr
from crsp.dsf d
join crsp.dsenames n
  on n.permno = d.permno and d.date between n.namedt and n.nameendt
where n.ticker in %(tickers)s
  and n.shrcd in %(shrcds)s and n.exchcd in %(exchcds)s
  and d.date between %(start)s and %(end)s
order by n.ticker, d.date
"""

DELISTINGS_SQL = """
select n.ticker, l.permno, l.dlstdt, l.dlret, l.dlstcd
from crsp.dsedelist l
join crsp.dsenames n
  on n.permno = l.permno and l.dlstdt between n.namedt and n.nameendt
where n.ticker in %(tickers)s
  and l.dlstdt between %(start)s and %(end)s
order by n.ticker, l.dlstdt
"""


class WRDSEquityDataSource:
    """``districts.d2.datasource.EquityDataSource`` backed by CRSP on WRDS."""

    def __init__(
        self,
        connection: Any,
        venue: str = "ALPACA",
        *,
        publication_lag: pd.Timedelta = PUBLICATION_LAG,
        unlock_holdout_for_final_judgment: bool = False,
        final_judgment_reason: str = "",
    ) -> None:
        if not hasattr(connection, "raw_sql"):
            raise TypeError("connection must expose raw_sql(sql, params=...) (a wrds.Connection)")
        if unlock_holdout_for_final_judgment and not final_judgment_reason.strip():
            raise ValueError(
                "unlocking the D2 holdout requires a written reason — this path exists for the "
                "Gamemakers' final judgment only (RULES §1), never for research"
            )
        self._conn = connection
        self._venue = venue
        self._lag = publication_lag
        self._unlocked = bool(unlock_holdout_for_final_judgment)
        self._reason = final_judgment_reason.strip()

    @classmethod
    def connect(cls, username: Optional[str] = None, **kwargs: Any) -> "WRDSEquityDataSource":
        """Open a WRDS connection from ``WRDS_USERNAME`` (or ``username``).

        The password never passes through this code: the ``wrds`` package
        reads ``~/.pgpass`` (created once by ``connection.create_pgpass_file()``)
        or prompts. Nothing here logs or stores it.
        """
        import os

        try:
            import wrds  # noqa: WPS433 — optional dependency (requirements-wrds.txt)
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "the `wrds` package is not installed: pip install -r requirements-wrds.txt"
            ) from exc
        user = username or os.environ.get("WRDS_USERNAME")
        if not user:
            raise RuntimeError("set WRDS_USERNAME in .env (never the password — that lives in ~/.pgpass)")
        return cls(wrds.Connection(wrds_username=user), **kwargs)

    # ------------------------------------------------------------ guards

    def _guard(self, start: pd.Timestamp, end: pd.Timestamp) -> None:
        start = _utc(start, "start")
        end = _utc(end, "end")
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")
        if self._unlocked:
            return
        D2_HOLDOUT.check(start, end)

    def _attrs(self, df: pd.DataFrame) -> pd.DataFrame:
        df.attrs["source"] = "WRDS/CRSP (academic licence: research only, no redistribution)"
        if self._unlocked:
            df.attrs["holdout_unlocked_reason"] = self._reason
        return df

    # ------------------------------------------------------ the interface

    def listings(self) -> Iterable[Listing]:
        """Membership intervals from ``crsp.dsenames``: common shares on the
        three major exchanges, one interval per (permno, name span), so a
        ticker that was reused by a later company yields two listings.

        **An interval that runs to the end of the data is still open.** CRSP
        closes every name row at ``nameendt``, and for a company that is
        still listed that value is the last date in the file, not a
        delisting. Comparing it to *today* — which is what the first version
        of this method did — marks the entire market delisted: the operator's
        first real pull returned 78,716 intervals of which 78,716 carried a
        delisting date. The fix is to compare against the data's own end
        rather than the wall clock: an interval ending on the maximum
        ``nameendt`` in the answer is open, and `delisted_ts` is None.
        Getting this backwards is survivorship bias with the sign flipped —
        instead of quietly dropping the dead it quietly buries the living,
        and any universe asked for a date after the file's end would come
        back empty.
        """
        raw = self._conn.raw_sql(
            LISTINGS_SQL, params={"shrcds": COMMON_SHARE_CODES, "exchcds": MAJOR_EXCHANGE_CODES}
        )
        rows = _records(raw)
        ends = [e for e in (_date(r.get("nameendt")) for r in rows) if e is not None]
        data_end = max(ends) if ends else None
        out: List[Listing] = []
        for row in rows:
            ticker = str(row.get("ticker") or "").strip()
            if not ticker:
                continue
            listed = _date(row.get("namedt"))
            ended = _date(row.get("nameendt"))
            if listed is None:
                continue
            delisted = None
            if ended is not None and (data_end is None or ended < data_end):
                # exclusive edge: the day after the last day the name traded
                delisted = (ended + pd.Timedelta(days=1)).tz_localize("UTC")
            out.append(
                Listing(
                    venue=self._venue,
                    symbol=ticker,
                    listed_ts=listed.tz_localize("UTC") + _OPEN_UTC,
                    delisted_ts=delisted,
                )
            )
        return out

    def daily_bars(
        self, symbols: Sequence[str], start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.DataFrame:
        """Unadjusted OHLCV from ``crsp.dsf`` in the D2 bar schema.

        CRSP conventions handled: ``prc`` is negative when it is a bid/ask
        midpoint rather than a trade (sign dropped, the level kept); a
        missing high/low falls back to the close so the schema's
        high/low-bound-open/close check holds; volume is shares.
        """
        self._guard(start, end)
        raw = self._conn.raw_sql(
            BARS_SQL,
            params={
                "tickers": tuple(symbols) or ("",),
                "shrcds": COMMON_SHARE_CODES,
                "exchcds": MAJOR_EXCHANGE_CODES,
                "start": pd.Timestamp(start).date().isoformat(),
                "end": pd.Timestamp(end).date().isoformat(),
            },
        )
        rows = []
        for row in _records(raw):
            date = _date(row.get("date"))
            prc = _num(row.get("prc"))
            if date is None or prc is None or prc == 0:
                continue
            close = abs(prc)
            open_px = _num(row.get("openprc"))
            open_px = close if open_px is None or open_px <= 0 else open_px
            high = _num(row.get("askhi"))
            low = _num(row.get("bidlo"))
            high = max(open_px, close) if high is None or high <= 0 else max(high, open_px, close)
            low = min(open_px, close) if low is None or low <= 0 else min(low, open_px, close)
            vol = _num(row.get("vol"))
            event_ts = date.tz_localize("UTC") + _CLOSE_UTC
            rows.append(
                {
                    S.SYMBOL: str(row.get("ticker")),
                    S.VENUE: self._venue,
                    S.EVENT_TS: event_ts,
                    S.KNOWN_TS: event_ts + self._lag,
                    S.OPEN: float(open_px),
                    S.HIGH: float(high),
                    S.LOW: float(low),
                    S.CLOSE: float(close),
                    S.VOLUME: float(vol if vol is not None and vol >= 0 else 0.0),
                }
            )
        if not rows:
            return self._attrs(pd.DataFrame(columns=list(S.D2_BARS_SCHEMA.columns)))
        df = pd.DataFrame(rows).sort_values([S.SYMBOL, S.EVENT_TS]).reset_index(drop=True)
        return self._attrs(S.validate(S.CHANNEL_D2_BARS, df))

    def delistings(
        self, symbols: Sequence[str], start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.DataFrame:
        """Delisting events (``crsp.dsedelist``): the survivorship-free part.

        ``dlret`` is the return on the delisting day — the loss a backtest
        must take on a bankruptcy instead of quietly dropping the name.
        Columns: symbol, permno, event_ts, known_ts, dlret, dlstcd.
        """
        self._guard(start, end)
        raw = self._conn.raw_sql(
            DELISTINGS_SQL,
            params={
                "tickers": tuple(symbols) or ("",),
                "start": pd.Timestamp(start).date().isoformat(),
                "end": pd.Timestamp(end).date().isoformat(),
            },
        )
        rows = []
        for row in _records(raw):
            date = _date(row.get("dlstdt"))
            if date is None:
                continue
            event_ts = date.tz_localize("UTC") + _CLOSE_UTC
            rows.append(
                {
                    "symbol": str(row.get("ticker")),
                    "permno": int(row.get("permno")),
                    "event_ts": event_ts,
                    "known_ts": event_ts + self._lag,
                    "dlret": _num(row.get("dlret")),
                    "dlstcd": _num(row.get("dlstcd")),
                }
            )
        return self._attrs(pd.DataFrame(rows, columns=["symbol", "permno", "event_ts", "known_ts", "dlret", "dlstcd"]))


# ------------------------------------------------------------- helpers


def _utc(ts: Any, name: str) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got {ts!r}")
    return ts.tz_convert("UTC")


def _records(raw: Any) -> "list[dict]":
    if raw is None:
        return []
    if isinstance(raw, pd.DataFrame):
        return raw.to_dict("records")
    return [dict(r) for r in raw]


def _date(value: Any) -> Optional[pd.Timestamp]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        return None
    return ts.tz_localize(None).normalize() if ts.tzinfo is not None else ts.normalize()


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


__all__ = [
    "WRDSEquityDataSource",
    "D2_HOLDOUT",
    "D2_HOLDOUT_START",
    "D2_HOLDOUT_END",
    "HoldoutReachError",
]
