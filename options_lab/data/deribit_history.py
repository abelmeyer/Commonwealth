"""Deribit options history — expired + live trades and DVOL, for Options Lab
research (SPEC §14, D-195).

``options_lab/deribit.py`` already reads Deribit's *live* order book for the
daily vol-surface refit. This module adds the *history* half: every option
trade Deribit has ever printed for a currency (paginated,
``public/get_last_trades_by_currency_and_time``), the DVOL implied-vol index's
own history (``public/get_volatility_index_data``), and Deribit's own realized
("historical") volatility series (``public/get_historical_volatility``). All
three are public and need no account — this is exactly the "variance risk
premium after fees" and "skew vs. perp funding" research SPEC §14 names, which
needs implied vol (DVOL) sitting next to realized history, not just today's
snapshot.

**Deribit does not accept US persons** (Restricted Jurisdictions, see
``docs/data-sources-options.md``). Nothing here can trade: ``DeribitHistoryClient``
only adds two more GET methods to ``options_lab.deribit.DeribitClient``, the
same structurally-read-only client the live refit already uses — there is
still no method on any class in this module capable of writing to Deribit.
This is research-only, by construction as well as by policy.

**Two timestamps, one of them honestly imputed.** ``event_ts`` is Deribit's
own trade/candle timestamp — a fact, not a guess. ``known_ts`` adds a fixed
``TRADE_LATENCY`` GUESS (the time between a trade printing on Deribit and this
project's poller being able to read it, if it had been running live) because
this project never actually polled Deribit at the time these historical
trades happened — the rows carry no real polling latency, they are a backfill.
Every frame this module returns carries ``attrs["known_ts_is_imputed"] = True``
so nothing downstream can mistake a backfilled column for a truly live one.

**The D1 holdout is different in shape from D2's, and it shows here.** RULES
§1 fixes District 2's holdout as one calendar interval, but District 1 crypto
(which Deribit falls under) is a *forward* boundary crystallized at each
tribute's own registration timestamp — there is no fixed calendar date to
refuse the way ``districts.d2.wrds_source.D2_HOLDOUT`` does. So
``DeribitHistorySource`` takes an *optional* ``holdout: HoldoutBoundary``
(the same seam ``cornucopia.loaders.pit.PITLoader`` uses): unclamped by
default, because bare research exploration belongs to no tribute and a guard
that forced one to be invented would teach people to invent one; callers
researching for a specific, registered tribute pass its crystallized boundary
and every read is checked against it before the cache or the network is
touched.

**Never leaves this module's cache, capped, refuse-not-evict.** Results are
cached to ``data/research-cache/deribit/`` (gitignored) as zstd Parquet, keyed
on exactly the request made, capped at 5 GB (Round 20 charter's per-source
limit) — a write that would exceed the cap is refused, never silently
evicting older cached research.

This module deliberately does not import from ``cornucopia`` or
``districts`` — ``options_lab`` is a standalone package (see
``requirements-optionslab.txt``'s own layering note) and this file keeps that
boundary. It does import ``holdout``, which is itself a standalone top-level
package with no ``cornucopia`` dependency of its own.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import pandas as pd

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

from options_lab.deribit import DeribitClient, Fetch, http_fetch

if TYPE_CHECKING:  # pragma: no cover - typing only
    from holdout import HoldoutBoundary

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Under data/ — gitignored — for the same reason every other research cache
#: in this project lives there: nothing fetched from a licensed or
#: rate-limited third party belongs in the repository.
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "research-cache" / "deribit"

#: Round 20 charter: "cache capped at 5 GB per source", decimal GB (matching
#: D-194's R2 budget and districts.d2.optionmetrics.CACHE_CAP_BYTES).
CACHE_CAP_BYTES = 5_000_000_000

#: GUESS — the gap between a trade printing on Deribit and this project's
#: poller reading it, had it been running live. These rows are a backfill, not
#: a live read, so this is imputed rather than measured; every frame this
#: module returns says so via ``attrs["known_ts_is_imputed"]``.
TRADE_LATENCY = pd.Timedelta(seconds=2)


class CacheCapExceeded(RuntimeError):
    """A cache write would push the Deribit history cache over its 5 GB cap.

    Refused, not silently evicted — see ``districts.d2.optionmetrics``'s
    identical guard for the reasoning; this module repeats rather than
    imports it, since ``options_lab`` never imports from ``districts``.
    """


# ---------------------------------------------------------------------------
# The client: two more read-only GET methods, layered on the existing one.
# ---------------------------------------------------------------------------


class DeribitHistoryClient(DeribitClient):
    """Adds paginated trade history, DVOL history, and realized vol.

    A subclass rather than a change to ``options_lab/deribit.py`` (Round 20
    charter: additive only). Reuses the base class's ``_get`` — the same
    pacing, retry-with-backoff-on-429/5xx, and JSON-RPC envelope handling the
    live refit already relies on and already has tests for — so this class
    adds no new transport logic, only two more endpoint names. Still
    structurally GET-only: no method on this class, or its base, can write
    to Deribit.
    """

    def get_last_trades_by_currency_and_time(
        self,
        currency: str,
        start_timestamp_ms: int,
        end_timestamp_ms: int,
        *,
        kind: str = "option",
        count: int = 1000,
    ) -> "list[dict[str, Any]]":
        """One page (<= ``count`` trades) of trade prints in ``[start, end]``
        (epoch ms), oldest first. Includes trades on since-expired
        instruments — Deribit windows this call by trade time, not by
        whether the instrument is still listed.
        """
        result = self._get(
            "/api/v2/public/get_last_trades_by_currency_and_time",
            currency=currency, kind=kind,
            start_timestamp=start_timestamp_ms, end_timestamp=end_timestamp_ms,
            count=count,
        )
        if isinstance(result, dict):
            trades = result.get("trades")
            return trades if isinstance(trades, list) else []
        return []

    def get_volatility_index_data(
        self,
        currency: str,
        start_timestamp_ms: int,
        end_timestamp_ms: int,
        *,
        resolution: str = "3600",
    ) -> "list[list[float]]":
        """DVOL candles in ``[start, end]``: rows of
        ``[tick_ms, open, high, low, close]``.
        """
        result = self._get(
            "/api/v2/public/get_volatility_index_data",
            currency=currency, start_timestamp=start_timestamp_ms,
            end_timestamp=end_timestamp_ms, resolution=resolution,
        )
        if isinstance(result, dict):
            data = result.get("data")
            return data if isinstance(data, list) else []
        return []

    def get_historical_volatility(self, currency: str) -> "list[list[float]]":
        """Deribit's own realized-volatility series for ``currency``:
        ``[[tick_ms, volatility], ...]``. Deribit retains a rolling recent
        window here, not an arbitrary caller-chosen range — there is no
        start/end parameter on this endpoint.
        """
        result = self._get("/api/v2/public/get_historical_volatility", currency=currency)
        return result if isinstance(result, list) else []


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

_UTC_TS = "datetime64[ns, UTC]"

SYMBOL = "instrument_name"
CURRENCY = "currency"
EVENT_TS = "event_ts"
KNOWN_TS = "known_ts"

CHANNEL_OPTION_TRADES = "deribit_option_trades"
CHANNEL_DVOL = "deribit_dvol"
CHANNEL_HISTORICAL_VOLATILITY = "deribit_historical_volatility"

OPTION_TRADES_SCHEMA = pa.DataFrameSchema(
    {
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        CURRENCY: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "trade_id": pa.Column(str, nullable=False),
        "price": pa.Column(float, pa.Check.gt(0), nullable=False),
        "amount": pa.Column(float, pa.Check.gt(0), nullable=False),
        "direction": pa.Column(str, pa.Check.isin(["buy", "sell"]), nullable=False),
        "index_price": pa.Column(float, pa.Check.gt(0), nullable=True),
        "iv": pa.Column(float, pa.Check.ge(0), nullable=True),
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

DVOL_SCHEMA = pa.DataFrameSchema(
    {
        CURRENCY: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "open": pa.Column(float, pa.Check.ge(0), nullable=False),
        "high": pa.Column(float, pa.Check.ge(0), nullable=False),
        "low": pa.Column(float, pa.Check.ge(0), nullable=False),
        "close": pa.Column(float, pa.Check.ge(0), nullable=False),
    },
    checks=[
        pa.Check(
            lambda df: df[KNOWN_TS] >= df[EVENT_TS],
            error="known_ts must not precede event_ts (two-timestamp rule)",
        ),
        pa.Check(
            lambda df: (df["high"] >= df[["open", "close", "low"]].max(axis=1))
            & (df["low"] <= df[["open", "close", "high"]].min(axis=1)),
            error="high/low must bound open/close",
        ),
    ],
    strict=True,
    coerce=True,
    ordered=False,
)

HISTORICAL_VOLATILITY_SCHEMA = pa.DataFrameSchema(
    {
        CURRENCY: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        "volatility": pa.Column(float, pa.Check.ge(0), nullable=False),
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
    CHANNEL_OPTION_TRADES: OPTION_TRADES_SCHEMA,
    CHANNEL_DVOL: DVOL_SCHEMA,
    CHANNEL_HISTORICAL_VOLATILITY: HISTORICAL_VOLATILITY_SCHEMA,
}


def validate(channel: str, df: pd.DataFrame) -> pd.DataFrame:
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)


# ---------------------------------------------------------------------------
# The cache
# ---------------------------------------------------------------------------


def _cache_key(kind: str, currency: str, start_ms: int, end_ms: int, extra: str = "") -> str:
    payload = f"{kind}|{currency}|{start_ms}|{end_ms}|{extra}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def cache_usage_bytes(cache_dir: "Path" = DEFAULT_CACHE_DIR) -> int:
    root = Path(cache_dir)
    if not root.is_dir():
        return 0
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def _guard_cache_path(path: "Path", cache_dir: "Path") -> "Path":
    """The target must sit inside ``cache_dir``, which must itself sit inside
    the gitignored ``data/`` tree — the same structural guarantee
    ``districts.d2.universe_loader._guard_path`` gives CRSP, repeated here
    rather than imported (``options_lab`` never imports from ``districts``).
    """
    resolved = Path(path).resolve()
    cache_root = Path(cache_dir).resolve()
    try:
        resolved.relative_to(cache_root)
    except ValueError:
        raise CacheCapExceeded(f"refusing to write outside the Deribit cache directory: {resolved}")
    try:
        inside_repo = resolved.relative_to(REPO_ROOT.resolve())
    except ValueError:
        return resolved
    if not str(inside_repo).startswith("data/"):
        raise CacheCapExceeded(
            f"refusing to write Deribit research data to {inside_repo} — only data/ is gitignored"
        )
    return resolved


def _read_cache(path: "Path") -> "Optional[pd.DataFrame]":
    if not path.is_file():
        return None
    return pd.read_parquet(path)


def _write_cache(df: pd.DataFrame, path: "Path", cache_dir: "Path", cache_cap_bytes: int) -> None:
    target = _guard_cache_path(path, cache_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    df.to_parquet(tmp, engine="pyarrow", compression="zstd", index=False)
    new_size = tmp.stat().st_size
    projected = cache_usage_bytes(cache_dir) + new_size
    if projected > cache_cap_bytes:
        tmp.unlink(missing_ok=True)
        raise CacheCapExceeded(
            f"writing {target.name} ({new_size:,} bytes) would bring the Deribit history "
            f"cache to {projected:,} bytes, over the {cache_cap_bytes:,}-byte cap "
            f"({cache_dir}) — refusing rather than evicting older cached research data"
        )
    tmp.replace(target)


# ---------------------------------------------------------------------------
# The source
# ---------------------------------------------------------------------------


class DeribitHistorySource:
    """Cached, holdout-aware, research-only access to Deribit's options
    history and DVOL (D-195). Research-only by policy (US persons) and by
    construction (the underlying client cannot write to Deribit).
    """

    def __init__(
        self,
        client: "DeribitHistoryClient",
        *,
        cache_dir: "Path" = DEFAULT_CACHE_DIR,
        cache_cap_bytes: int = CACHE_CAP_BYTES,
        holdout: "Optional[HoldoutBoundary]" = None,
        latency: pd.Timedelta = TRADE_LATENCY,
    ) -> None:
        self._client = client
        self._cache_dir = Path(cache_dir)
        self._cache_cap_bytes = cache_cap_bytes
        self._holdout = holdout
        self._latency = latency

    @classmethod
    def build(
        cls,
        api_base: str = "https://www.deribit.com",
        timeout: float = 10.0,
        fetch: "Optional[Fetch]" = None,
        *,
        min_request_interval: float = 0.2,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
        **kwargs: Any,
    ) -> "DeribitHistorySource":
        """The ordinary constructor: a real (or injected) transport, sane
        pacing defaults matching ``options_lab.config.VolSurfaceConfig``.
        """
        client = DeribitHistoryClient(
            api_base, timeout, fetch or http_fetch,
            min_request_interval=min_request_interval,
            max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds,
        )
        return cls(client, **kwargs)

    @property
    def holdout(self) -> "Optional[HoldoutBoundary]":
        return self._holdout

    def _guard(self, start: pd.Timestamp, end: pd.Timestamp) -> None:
        start = _utc(start, "start")
        end = _utc(end, "end")
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")
        if self._holdout is not None:
            self._holdout.check(start, end)

    def _attrs(self, df: pd.DataFrame) -> pd.DataFrame:
        df.attrs["source"] = "Deribit public API (deribit.com) — research only, US persons restricted"
        df.attrs["known_ts_is_imputed"] = True
        return df

    # ------------------------------------------------------------- trades

    def option_trades(
        self,
        currency: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        kind: str = "option",
        page_size: int = 1000,
    ) -> pd.DataFrame:
        """Every option trade print for ``currency`` in ``[start, end]``,
        paginated to completion, cached on the whole window.
        """
        start = _utc(start, "start")
        end = _utc(end, "end")
        self._guard(start, end)

        start_ms = int(start.timestamp() * 1000)
        end_ms = int(end.timestamp() * 1000)
        cache_path = self._cache_dir / "option_trades" / f"{_cache_key('option_trades', currency, start_ms, end_ms, kind)}.parquet"
        cached = _read_cache(cache_path)
        if cached is not None:
            return self._attrs(cached)

        rows: List[Dict[str, Any]] = []
        cursor = start_ms
        seen_ids: "set[str]" = set()
        while cursor <= end_ms:
            page = self._client.get_last_trades_by_currency_and_time(
                currency, cursor, end_ms, kind=kind, count=page_size,
            )
            if not page:
                break
            advanced = False
            max_ts = cursor
            for trade in page:
                trade_id = str(trade.get("trade_id") or "")
                if not trade_id or trade_id in seen_ids:
                    continue
                seen_ids.add(trade_id)
                row = _build_trade_row(trade, currency, self._latency)
                if row is not None:
                    rows.append(row)
                ts = int(trade.get("timestamp") or 0)
                if ts > max_ts:
                    max_ts = ts
                    advanced = True
            if not advanced or len(page) < page_size:
                break
            cursor = max_ts + 1

        if not rows:
            df = pd.DataFrame(columns=list(SCHEMAS[CHANNEL_OPTION_TRADES].columns))
        else:
            df = pd.DataFrame(rows).sort_values([SYMBOL, EVENT_TS]).reset_index(drop=True)
            df = validate(CHANNEL_OPTION_TRADES, df)

        _write_cache(df, cache_path, self._cache_dir, self._cache_cap_bytes)
        return self._attrs(df)

    # --------------------------------------------------------------- dvol

    def dvol_history(
        self, currency: str, start: pd.Timestamp, end: pd.Timestamp, *, resolution: str = "3600"
    ) -> pd.DataFrame:
        """DVOL (Deribit's 30-day implied-vol index) candles over ``[start, end]``."""
        start = _utc(start, "start")
        end = _utc(end, "end")
        self._guard(start, end)

        start_ms = int(start.timestamp() * 1000)
        end_ms = int(end.timestamp() * 1000)
        cache_path = self._cache_dir / "dvol" / f"{_cache_key('dvol', currency, start_ms, end_ms, resolution)}.parquet"
        cached = _read_cache(cache_path)
        if cached is not None:
            return self._attrs(cached)

        candles = self._client.get_volatility_index_data(currency, start_ms, end_ms, resolution=resolution)
        rows = [row for c in candles if (row := _build_dvol_row(c, currency, self._latency)) is not None]
        if not rows:
            df = pd.DataFrame(columns=list(SCHEMAS[CHANNEL_DVOL].columns))
        else:
            df = pd.DataFrame(rows).sort_values(EVENT_TS).reset_index(drop=True)
            df = validate(CHANNEL_DVOL, df)

        _write_cache(df, cache_path, self._cache_dir, self._cache_cap_bytes)
        return self._attrs(df)

    # ----------------------------------------------------- realized vol

    def historical_volatility(self, currency: str) -> pd.DataFrame:
        """Deribit's own realized-volatility series. Deribit retains a
        rolling recent window here (no caller-chosen date range exists on
        this endpoint), so this is not holdout-guarded the way a windowed
        query is — there is no window to guard, only "whatever Deribit has
        right now", and it is cached on the calendar day it was fetched.
        """
        today = pd.Timestamp.now(tz="UTC").normalize()
        cache_path = (
            self._cache_dir / "historical_volatility"
            / f"{_cache_key('historical_volatility', currency, 0, 0, today.date().isoformat())}.parquet"
        )
        cached = _read_cache(cache_path)
        if cached is not None:
            return self._attrs(cached)

        points = self._client.get_historical_volatility(currency)
        rows = [row for p in points if (row := _build_hv_row(p, currency, self._latency)) is not None]
        if not rows:
            df = pd.DataFrame(columns=list(SCHEMAS[CHANNEL_HISTORICAL_VOLATILITY].columns))
        else:
            df = pd.DataFrame(rows).sort_values(EVENT_TS).reset_index(drop=True)
            df = validate(CHANNEL_HISTORICAL_VOLATILITY, df)

        _write_cache(df, cache_path, self._cache_dir, self._cache_cap_bytes)
        return self._attrs(df)


# ------------------------------------------------------------- row builders


def _build_trade_row(trade: Dict[str, Any], currency: str, latency: pd.Timedelta) -> "Optional[Dict[str, Any]]":
    name = trade.get("instrument_name")
    ts_ms = trade.get("timestamp")
    price = _num(trade.get("price"))
    amount = _num(trade.get("amount"))
    direction = str(trade.get("direction") or "")
    trade_id = trade.get("trade_id")
    if not name or ts_ms is None or price is None or price <= 0 or amount is None or amount <= 0:
        return None
    if direction not in ("buy", "sell") or not trade_id:
        return None
    event_ts = pd.Timestamp(int(ts_ms), unit="ms", tz="UTC")
    return {
        SYMBOL: str(name),
        CURRENCY: currency,
        EVENT_TS: event_ts,
        KNOWN_TS: event_ts + latency,
        "trade_id": str(trade_id),
        "price": price,
        "amount": amount,
        "direction": direction,
        "index_price": _num(trade.get("index_price")),
        "iv": _num(trade.get("iv")),
    }


def _build_dvol_row(candle: Any, currency: str, latency: pd.Timedelta) -> "Optional[Dict[str, Any]]":
    if not isinstance(candle, (list, tuple)) or len(candle) < 5:
        return None
    tick_ms, o, h, l, c = candle[0], candle[1], candle[2], candle[3], candle[4]
    o, h, l, c = _num(o), _num(h), _num(l), _num(c)
    if tick_ms is None or None in (o, h, l, c):
        return None
    event_ts = pd.Timestamp(int(tick_ms), unit="ms", tz="UTC")
    return {
        CURRENCY: currency,
        EVENT_TS: event_ts,
        KNOWN_TS: event_ts + latency,
        "open": o, "high": max(h, o, c), "low": min(l, o, c), "close": c,
    }


def _build_hv_row(point: Any, currency: str, latency: pd.Timedelta) -> "Optional[Dict[str, Any]]":
    if not isinstance(point, (list, tuple)) or len(point) < 2:
        return None
    tick_ms, vol = point[0], _num(point[1])
    if tick_ms is None or vol is None or vol < 0:
        return None
    event_ts = pd.Timestamp(int(tick_ms), unit="ms", tz="UTC")
    return {
        CURRENCY: currency,
        EVENT_TS: event_ts,
        KNOWN_TS: event_ts + latency,
        "volatility": vol,
    }


def _utc(ts: Any, name: str) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got {ts!r}")
    return ts.tz_convert("UTC")


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


__all__ = [
    "DeribitHistoryClient",
    "DeribitHistorySource",
    "CacheCapExceeded",
    "CACHE_CAP_BYTES",
    "DEFAULT_CACHE_DIR",
    "TRADE_LATENCY",
    "cache_usage_bytes",
    "SCHEMAS",
    "CHANNEL_OPTION_TRADES",
    "CHANNEL_DVOL",
    "CHANNEL_HISTORICAL_VOLATILITY",
    "validate",
]
