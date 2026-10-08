"""OptionMetrics IvyDB US via WRDS — the Options Lab's licensed research surface (D-195).

Same account, same licence, same discipline as ``districts/d2/wrds_source.py``'s
CRSP reads (D-142): Duke's WRDS subscription already includes the ``optionm``
library (confirmed present, ``docs/wrds.md``, 2026-09-12), so this costs $0
beyond what D2 already pays for. Three rules are enforced here rather than
trusted, the same three as ``wrds_source.py``, because they are the same
licence:

* **No OptionMetrics row is ever written into the repository.** The on-disk
  cache lives under ``data/research-cache/optionmetrics/`` — ``data/`` is
  gitignored, and the writer refuses any other target.
* **The D2 holdout is refused at the source.** This module reuses
  ``wrds_source.D2_HOLDOUT`` directly rather than constructing a second
  boundary object — the licence and the pre-registration discipline are
  shared with CRSP, so the guard is shared too, and cannot drift out of sync
  with it.
* **Two timestamps.** ``event_ts`` is the session close (SPEC §5); ``known_ts``
  is the *next* trading session's official 9:30am US/Eastern open — IvyDB is
  an end-of-day file, so "the close" is not yet knowable the same day, and a
  daily WRDS refresh window means "the next morning" is the earliest honest
  claim. The open of the next session (rather than, say, "close + 17h" as
  ``districts.d2.datasource.PUBLICATION_LAG`` guesses for equities) is used
  because it is an actual calendar event rather than an arbitrary clock hour,
  and it is at least as conservative: a Friday close is not knowable again
  until Monday's open, not Saturday morning. See ``docs/decisions-inbox/w16.md``
  (D-195) for the full reasoning.

**Table names, honestly flagged.** This worker session has no WRDS credentials
(Round 20's charter: build against fixtures). The SQL below targets
OptionMetrics' standard published WRDS schema — ``optionm.opprcd<year>``
(option prices/IV/greeks), ``optionm.secprd<year>`` (underlying prices),
``optionm.secnmd`` (ticker -> ``secid``), ``optionm.vsurfd<year>`` (volatility
surface), ``optionm.stdopd<year>`` (standardized options) — but unlike CRSP's
``crsp.dsf``/``crsp.dsenames`` (live-probed 2026-09-12), **nothing here has
been run against the real account.** The connection is injectable exactly the
way ``WRDSEquityDataSource`` is, so every test in this file drives the whole
path against a fake and reaches no network. ``docs/decisions-inbox/w16.md``
proposes the read-only runner action that should verify these names for real
before the first live pull.

**On-demand queries, capped cache.** Like ``bars_loader.py``'s symbol cap, this
module never pulls "the whole file" — every query names its underlyings and a
date range. Results are cached to disk keyed on exactly that request, so a
repeated research question does not re-hit WRDS; the cache is capped at 5 GB
(the Round 20 charter's per-source limit) and **refuses a write that would
exceed it rather than silently evicting older data** — a cache that quietly
drops history is worse than one that stops and says so.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

from .calendar import NYSECalendar
from .universe_loader import REPO_ROOT, _guard_path
from .wrds_source import D2_HOLDOUT

# ---------------------------------------------------------------------------
# Schemas — one pandera contract per OptionMetrics table this module reads.
# Standalone, like districts.d2.schemas: this is a research-cache contract,
# not a recorder channel, and must never join cornucopia's registry (D-161's
# reasoning, reapplied).
# ---------------------------------------------------------------------------

_UTC_TS = "datetime64[ns, UTC]"

SYMBOL = "symbol"
SECID = "secid"
EVENT_TS = "event_ts"
KNOWN_TS = "known_ts"

CHANNEL_OPTION_PRICES = "optionmetrics_option_prices"
CHANNEL_UNDERLYING_PRICES = "optionmetrics_underlying_prices"
CHANNEL_VOL_SURFACE = "optionmetrics_vol_surface"
CHANNEL_STANDARDIZED_OPTIONS = "optionmetrics_standardized_options"

OPTION_PRICES_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SECID: pa.Column(int, nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "expiration": pa.Column(_UTC_TS, nullable=False),
        "cp_flag": pa.Column(str, pa.Check.isin(["C", "P"]), nullable=False),
        "strike": pa.Column(float, pa.Check.gt(0), nullable=False),
        "best_bid": pa.Column(float, pa.Check.ge(0), nullable=True),
        "best_offer": pa.Column(float, pa.Check.ge(0), nullable=True),
        "volume": pa.Column(float, pa.Check.ge(0), nullable=True),
        "open_interest": pa.Column(float, pa.Check.ge(0), nullable=True),
        "impl_volatility": pa.Column(float, pa.Check.ge(0), nullable=True),
        "delta": pa.Column(float, nullable=True),
        "gamma": pa.Column(float, nullable=True),
        "vega": pa.Column(float, nullable=True),
        "theta": pa.Column(float, nullable=True),
    },
    checks=[
        pa.Check(
            lambda df: df[KNOWN_TS] >= df[EVENT_TS],
            error="known_ts must not precede event_ts (two-timestamp rule)",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

UNDERLYING_PRICES_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SECID: pa.Column(int, nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "close": pa.Column(float, pa.Check.gt(0), nullable=False),
        "volume": pa.Column(float, pa.Check.ge(0), nullable=True),
        "return": pa.Column(float, nullable=True),
        "shares_outstanding": pa.Column(float, pa.Check.ge(0), nullable=True),
    },
    checks=[
        pa.Check(
            lambda df: df[KNOWN_TS] >= df[EVENT_TS],
            error="known_ts must not precede event_ts (two-timestamp rule)",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

VOL_SURFACE_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SECID: pa.Column(int, nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "days": pa.Column(int, pa.Check.gt(0), nullable=False),
        "delta": pa.Column(float, nullable=False),
        "cp_flag": pa.Column(str, pa.Check.isin(["C", "P"]), nullable=False),
        "impl_volatility": pa.Column(float, pa.Check.ge(0), nullable=True),
        "impl_strike": pa.Column(float, pa.Check.gt(0), nullable=True),
    },
    checks=[
        pa.Check(
            lambda df: df[KNOWN_TS] >= df[EVENT_TS],
            error="known_ts must not precede event_ts (two-timestamp rule)",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

STANDARDIZED_OPTIONS_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        SECID: pa.Column(int, nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "days": pa.Column(int, pa.Check.gt(0), nullable=False),
        "cp_flag": pa.Column(str, pa.Check.isin(["C", "P"]), nullable=False),
        "forward_price": pa.Column(float, pa.Check.gt(0), nullable=True),
        "premium": pa.Column(float, pa.Check.ge(0), nullable=True),
        "impl_volatility": pa.Column(float, pa.Check.ge(0), nullable=True),
        "delta": pa.Column(float, nullable=True),
    },
    checks=[
        pa.Check(
            lambda df: df[KNOWN_TS] >= df[EVENT_TS],
            error="known_ts must not precede event_ts (two-timestamp rule)",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

SCHEMAS: Dict[str, "pa.DataFrameSchema"] = {
    CHANNEL_OPTION_PRICES: OPTION_PRICES_SCHEMA,
    CHANNEL_UNDERLYING_PRICES: UNDERLYING_PRICES_SCHEMA,
    CHANNEL_VOL_SURFACE: VOL_SURFACE_SCHEMA,
    CHANNEL_STANDARDIZED_OPTIONS: STANDARDIZED_OPTIONS_SCHEMA,
}


def validate(channel: str, df: pd.DataFrame) -> pd.DataFrame:
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)


# ---------------------------------------------------------------------------
# The cache: capped, refuse-not-evict, never committable.
# ---------------------------------------------------------------------------

#: Under data/ — gitignored — for the same structural reason universe_loader
#: and bars_loader write there (D-142: the licence rule is enforced by the
#: path, not trusted as a convention).
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "research-cache" / "optionmetrics"

#: Round 20 charter: "cache capped at 5 GB per source". Decimal GB, matching
#: D-194's own convention for the R2 budget (8.0 GB decimal), for the same
#: reason: an operator reading "5 GB used" should get the number their OS
#: reports, not one that quietly differs by 7%.
CACHE_CAP_BYTES = 5_000_000_000


class CacheCapExceeded(RuntimeError):
    """A cache write would push the OptionMetrics cache over its 5 GB cap.

    Refused, not silently evicted: a cache that quietly drops old research
    data to make room for new data would make yesterday's re-run of a study
    return different numbers than the run it is trying to reproduce.
    """


def _cache_key(kind: str, tickers: Sequence[str], start: pd.Timestamp, end: pd.Timestamp) -> str:
    payload = f"{kind}|{','.join(sorted(tickers))}|{start.isoformat()}|{end.isoformat()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def cache_usage_bytes(cache_dir: "Path" = DEFAULT_CACHE_DIR) -> int:
    """Total bytes on disk under the cache directory, 0 if it does not exist."""
    root = Path(cache_dir)
    if not root.is_dir():
        return 0
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def _read_cache(path: "Path") -> "Optional[pd.DataFrame]":
    if not path.is_file():
        return None
    return pd.read_parquet(path)


def _write_cache(df: pd.DataFrame, path: "Path", cache_dir: "Path", cache_cap_bytes: int) -> None:
    """Write ``df`` to ``path`` as zstd parquet, refusing if the cache would
    then exceed ``cache_cap_bytes``. The candidate file is written to a temp
    path first so the size estimate is exact rather than guessed, and removed
    again if it would breach the cap — a refused write leaves no partial file
    behind.
    """
    target = _guard_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    df.to_parquet(tmp, engine="pyarrow", compression="zstd", index=False)
    new_size = tmp.stat().st_size
    projected = cache_usage_bytes(cache_dir) + new_size
    if projected > cache_cap_bytes:
        tmp.unlink(missing_ok=True)
        raise CacheCapExceeded(
            f"writing {target.name} ({new_size:,} bytes) would bring the OptionMetrics "
            f"cache to {projected:,} bytes, over the {cache_cap_bytes:,}-byte cap "
            f"({cache_dir}) — refusing rather than evicting older cached research data"
        )
    tmp.replace(target)


# ---------------------------------------------------------------------------
# The source
# ---------------------------------------------------------------------------

SECID_SQL = """
select secid, ticker, cusip, issuer
from optionm.secnmd
where ticker in %(tickers)s
"""

OPTION_PRICES_SQL_TEMPLATE = """
select o.secid, n.ticker, o.date, o.exdate, o.cp_flag, o.strike_price,
       o.best_bid, o.best_offer, o.volume, o.open_interest,
       o.impl_volatility, o.delta, o.gamma, o.vega, o.theta
from optionm.opprcd{year} o
join optionm.secnmd n on n.secid = o.secid
where o.secid in %(secids)s
  and o.date between %(start)s and %(end)s
"""

UNDERLYING_PRICES_SQL_TEMPLATE = """
select s.secid, n.ticker, s.date, s.close, s.volume, s.return, s.shrout
from optionm.secprd{year} s
join optionm.secnmd n on n.secid = s.secid
where s.secid in %(secids)s
  and s.date between %(start)s and %(end)s
"""

VOL_SURFACE_SQL_TEMPLATE = """
select v.secid, n.ticker, v.date, v.days, v.delta, v.cp_flag,
       v.impl_volatility, v.impl_strike
from optionm.vsurfd{year} v
join optionm.secnmd n on n.secid = v.secid
where v.secid in %(secids)s
  and v.date between %(start)s and %(end)s
"""

STANDARDIZED_OPTIONS_SQL_TEMPLATE = """
select d.secid, n.ticker, d.date, d.days, d.cp_flag,
       d.forward_price, d.premium, d.impl_volatility, d.delta
from optionm.stdopd{year} d
join optionm.secnmd n on n.secid = d.secid
where d.secid in %(secids)s
  and d.date between %(start)s and %(end)s
"""


class OptionMetricsSource:
    """OptionMetrics IvyDB US over a WRDS connection (D-195).

    Mirrors ``WRDSEquityDataSource``'s shape exactly: ``connection`` is any
    object exposing ``raw_sql(sql, params=...)``, injectable so every test
    here runs against a fake and touches no network.
    """

    def __init__(
        self,
        connection: Any,
        *,
        cache_dir: "Path" = DEFAULT_CACHE_DIR,
        cache_cap_bytes: int = CACHE_CAP_BYTES,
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
        self._cache_dir = Path(cache_dir)
        self._cache_cap_bytes = cache_cap_bytes
        self._unlocked = bool(unlock_holdout_for_final_judgment)
        self._reason = final_judgment_reason.strip()
        self._calendar = NYSECalendar()

    @classmethod
    def connect(cls, username: Optional[str] = None, **kwargs: Any) -> "OptionMetricsSource":
        """Open a WRDS connection from ``WRDS_USERNAME`` (or ``username``).

        Same password handling as ``WRDSEquityDataSource.connect``: the
        password never passes through this code, only ``~/.pgpass``.
        """
        import os

        try:
            import wrds  # noqa: WPS433 - optional dependency (requirements-wrds.txt)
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
        df.attrs["source"] = (
            "OptionMetrics IvyDB US via WRDS (academic licence: research only, no redistribution)"
        )
        if self._unlocked:
            df.attrs["holdout_unlocked_reason"] = self._reason
        return df

    def _known_ts(self, event_date: pd.Timestamp) -> pd.Timestamp:
        """The next trading session's 9:30am US/Eastern open, in UTC.

        IvyDB is an end-of-day file: today's close is not knowable today.
        The next session's official open is used instead of a fixed offset
        because it is an actual calendar event (DST-correct via
        ``NYSECalendar``) rather than a guessed number of hours, and it is at
        least as conservative on a weekend/holiday as any fixed-hour guess.
        """
        next_session = self._calendar.next_session(event_date)
        naive_open = pd.Timestamp(next_session.year, next_session.month, next_session.day, 9, 30, 0)
        return naive_open.tz_localize("America/New_York").tz_convert("UTC")

    def _event_ts(self, event_date: pd.Timestamp) -> pd.Timestamp:
        return self._calendar.session_close_utc(event_date)

    # -------------------------------------------------------- secid lookup

    def secid_map(self, tickers: Sequence[str]) -> Dict[str, int]:
        """``{ticker: secid}`` for the requested tickers, dropping unknowns.

        Not holdout-guarded: a ticker/secid mapping carries no per-date
        observation, the same reason ``crsp.dsenames`` listings are read
        without a window check in ``WRDSEquityDataSource.listings``.

        Re-filtered here to exactly ``tickers`` even though the ``where
        ticker in %(tickers)s`` clause already asks WRDS to do that server
        side — the loader trusts nothing upstream of it, the same discipline
        ``cornucopia.loaders.pit.PITLoader.load`` documents for its own
        window re-filter.
        """
        requested = {str(t) for t in tickers}
        raw = self._conn.raw_sql(SECID_SQL, params={"tickers": tuple(tickers) or ("",)})
        out: Dict[str, int] = {}
        for row in _records(raw):
            ticker = str(row.get("ticker") or "").strip()
            secid = row.get("secid")
            if ticker and ticker in requested and secid is not None:
                out[ticker] = int(secid)
        return out

    # ------------------------------------------------------------- reads

    def _run_cached(
        self,
        channel: str,
        kind: str,
        tickers: Sequence[str],
        start: pd.Timestamp,
        end: pd.Timestamp,
        sql_template: str,
        row_builder: Any,
    ) -> pd.DataFrame:
        start = _utc(start, "start")
        end = _utc(end, "end")
        self._guard(start, end)

        cache_path = self._cache_dir / kind / f"{_cache_key(kind, tickers, start, end)}.parquet"
        cached = _read_cache(cache_path)
        if cached is not None:
            return self._attrs(cached)

        secid_map = self.secid_map(tickers)
        if not secid_map:
            empty = pd.DataFrame(columns=list(SCHEMAS[channel].columns))
            return self._attrs(empty)
        secid_to_ticker = {v: k for k, v in secid_map.items()}

        rows: List[Dict[str, Any]] = []
        for year in range(start.year, end.year + 1):
            year_start = max(start, pd.Timestamp(year, 1, 1, tz="UTC"))
            year_end = min(end, pd.Timestamp(year, 12, 31, 23, 59, 59, tz="UTC"))
            if year_end < year_start:
                continue
            sql = sql_template.format(year=year)
            raw = self._conn.raw_sql(
                sql,
                params={
                    "secids": tuple(secid_to_ticker) or (-1,),
                    "start": year_start.date().isoformat(),
                    "end": year_end.date().isoformat(),
                },
            )
            for record in _records(raw):
                built = row_builder(record, secid_to_ticker, self)
                if built is not None:
                    rows.append(built)

        if not rows:
            df = pd.DataFrame(columns=list(SCHEMAS[channel].columns))
        else:
            df = pd.DataFrame(rows).sort_values([SYMBOL, EVENT_TS]).reset_index(drop=True)
            df = validate(channel, df)

        _write_cache(df, cache_path, self._cache_dir, self._cache_cap_bytes)
        return self._attrs(df)

    def option_prices(self, tickers: Sequence[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """Daily option prices, implied vol and greeks for named underlyings."""
        return self._run_cached(
            CHANNEL_OPTION_PRICES, "option_prices", tickers, start, end,
            OPTION_PRICES_SQL_TEMPLATE, _build_option_price_row,
        )

    def underlying_prices(self, tickers: Sequence[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """Daily underlying (equity/index) prices for the same named set."""
        return self._run_cached(
            CHANNEL_UNDERLYING_PRICES, "underlying_prices", tickers, start, end,
            UNDERLYING_PRICES_SQL_TEMPLATE, _build_underlying_price_row,
        )

    def volatility_surface(self, tickers: Sequence[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """The standardized delta/days volatility-surface grid."""
        return self._run_cached(
            CHANNEL_VOL_SURFACE, "vol_surface", tickers, start, end,
            VOL_SURFACE_SQL_TEMPLATE, _build_vol_surface_row,
        )

    def standardized_options(self, tickers: Sequence[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """The standardized (constant-maturity) options table."""
        return self._run_cached(
            CHANNEL_STANDARDIZED_OPTIONS, "standardized_options", tickers, start, end,
            STANDARDIZED_OPTIONS_SQL_TEMPLATE, _build_standardized_option_row,
        )


# ------------------------------------------------------------- row builders
# One per table: raw WRDS record -> the schema's row dict, or None to drop.


def _build_option_price_row(record: Dict[str, Any], secid_to_ticker: Dict[int, str], source: "OptionMetricsSource") -> "Optional[Dict[str, Any]]":
    date = _date(record.get("date"))
    secid = _int(record.get("secid"))
    strike = _num(record.get("strike_price"))
    exdate = _date(record.get("exdate"))
    cp_flag = str(record.get("cp_flag") or "").upper()
    if date is None or secid is None or secid not in secid_to_ticker or strike is None or exdate is None:
        return None
    if cp_flag not in ("C", "P"):
        return None
    return {
        SYMBOL: secid_to_ticker[secid],
        SECID: secid,
        EVENT_TS: source._event_ts(date),
        KNOWN_TS: source._known_ts(date),
        "expiration": exdate.tz_localize("UTC"),
        "cp_flag": cp_flag,
        # OptionMetrics stores strike_price in thousandths of a dollar.
        "strike": strike / 1000.0,
        "best_bid": _num(record.get("best_bid")),
        "best_offer": _num(record.get("best_offer")),
        "volume": _num(record.get("volume")),
        "open_interest": _num(record.get("open_interest")),
        "impl_volatility": _num(record.get("impl_volatility")),
        "delta": _num(record.get("delta")),
        "gamma": _num(record.get("gamma")),
        "vega": _num(record.get("vega")),
        "theta": _num(record.get("theta")),
    }


def _build_underlying_price_row(record: Dict[str, Any], secid_to_ticker: Dict[int, str], source: "OptionMetricsSource") -> "Optional[Dict[str, Any]]":
    date = _date(record.get("date"))
    secid = _int(record.get("secid"))
    close = _num(record.get("close"))
    if date is None or secid is None or secid not in secid_to_ticker or close is None or close <= 0:
        return None
    return {
        SYMBOL: secid_to_ticker[secid],
        SECID: secid,
        EVENT_TS: source._event_ts(date),
        KNOWN_TS: source._known_ts(date),
        "close": close,
        "volume": _num(record.get("volume")),
        "return": _num(record.get("return")),
        "shares_outstanding": _num(record.get("shrout")),
    }


def _build_vol_surface_row(record: Dict[str, Any], secid_to_ticker: Dict[int, str], source: "OptionMetricsSource") -> "Optional[Dict[str, Any]]":
    date = _date(record.get("date"))
    secid = _int(record.get("secid"))
    days = _int(record.get("days"))
    delta = _num(record.get("delta"))
    cp_flag = str(record.get("cp_flag") or "").upper()
    if date is None or secid is None or secid not in secid_to_ticker or days is None or days <= 0 or delta is None:
        return None
    if cp_flag not in ("C", "P"):
        return None
    return {
        SYMBOL: secid_to_ticker[secid],
        SECID: secid,
        EVENT_TS: source._event_ts(date),
        KNOWN_TS: source._known_ts(date),
        "days": days,
        "delta": delta,
        "cp_flag": cp_flag,
        "impl_volatility": _num(record.get("impl_volatility")),
        "impl_strike": _num(record.get("impl_strike")),
    }


def _build_standardized_option_row(record: Dict[str, Any], secid_to_ticker: Dict[int, str], source: "OptionMetricsSource") -> "Optional[Dict[str, Any]]":
    date = _date(record.get("date"))
    secid = _int(record.get("secid"))
    days = _int(record.get("days"))
    cp_flag = str(record.get("cp_flag") or "").upper()
    if date is None or secid is None or secid not in secid_to_ticker or days is None or days <= 0:
        return None
    if cp_flag not in ("C", "P"):
        return None
    return {
        SYMBOL: secid_to_ticker[secid],
        SECID: secid,
        EVENT_TS: source._event_ts(date),
        KNOWN_TS: source._known_ts(date),
        "days": days,
        "cp_flag": cp_flag,
        "forward_price": _num(record.get("forward_price")),
        "premium": _num(record.get("premium")),
        "impl_volatility": _num(record.get("impl_volatility")),
        "delta": _num(record.get("delta")),
    }


# ------------------------------------------------------------------- helpers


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


def _int(value: Any) -> Optional[int]:
    n = _num(value)
    return None if n is None else int(n)


__all__ = [
    "OptionMetricsSource",
    "CacheCapExceeded",
    "CACHE_CAP_BYTES",
    "DEFAULT_CACHE_DIR",
    "cache_usage_bytes",
    "SCHEMAS",
    "CHANNEL_OPTION_PRICES",
    "CHANNEL_UNDERLYING_PRICES",
    "CHANNEL_VOL_SURFACE",
    "CHANNEL_STANDARDIZED_OPTIONS",
    "validate",
]
