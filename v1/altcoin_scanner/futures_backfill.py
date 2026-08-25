"""
Binance USDS-M Futures collector — historical OHLCV + funding rate + open interest.

Direct REST to https://fapi.binance.com (no API key needed for public endpoints).
Supports forward catch-up (cursor=max(open_time)+1 → now) and backward backfill (cursor=min(open_time)-1 ← past).

Tables written:
  altcoin.ohlcv            (market='um_futures')
  altcoin.futures_funding  (8h funding rate + mark price)
  altcoin.futures_open_interest (period 5m..1d historical OI)

Symbols: discovered from /fapi/v1/exchangeInfo (perpetual USDT, status=TRADING).
"""

import argparse
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from altcoin_scanner.config import load_settings
from altcoin_scanner.storage import ClickHouseStore

LOG = logging.getLogger("futures_backfill")

FAPI_BASE = os.getenv("BINANCE_FUTURES_BASE_URL", "https://fapi.binance.com").rstrip(
    "/"
)
EXCHANGE_ID = "binance"
MARKET = "um_futures"
DEFAULT_DELAY_MS = int(os.getenv("BINANCE_FUTURES_DELAY_MS", "300"))
DEFAULT_KLINE_LIMIT = 1500  # max per request
FORWARD_KLINE_LIMIT = 99  # Binance request weight 1 for limit < 100
OI_PERIOD_SECONDS = {
    "5m": 300,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "6h": 21600,
    "12h": 43200,
    "1d": 86400,
}
OI_REPAIR_CHUNK_SIZE = 498  # leave room for one boundary point on each side


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ms_to_dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)


def closed_klines(rows: list[list], now_ms: int | None = None) -> list[list]:
    cutoff = time.time_ns() // 1_000_000 if now_ms is None else now_ms
    return [row for row in rows if int(row[6]) < cutoff]


def oi_gap_chunks(
    previous: datetime, following: datetime, period: str
) -> list[list[int]]:
    """Return missing Binance timestamps, chunked below the API limit of 500."""
    step_ms = OI_PERIOD_SECONDS[period] * 1000
    first_ms = int(previous.timestamp() * 1000) + step_ms
    following_ms = int(following.timestamp() * 1000)
    missing = list(range(first_ms, following_ms, step_ms))
    return [
        missing[index : index + OI_REPAIR_CHUNK_SIZE]
        for index in range(0, len(missing), OI_REPAIR_CHUNK_SIZE)
    ]


def fetch_json(
    client: httpx.Client, path: str, params: dict | None = None, retries: int = 5
) -> Any:
    url = f"{FAPI_BASE}{path}"
    last_err = None
    for attempt in range(retries):
        try:
            r = client.get(url, params=params, timeout=20.0)
            if r.status_code in (418, 429):
                wait = float(r.headers.get("Retry-After", "1"))
                LOG.warning("rate limited, sleep %ss", wait)
                time.sleep(min(wait, 30))
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            time.sleep(attempt + 1)
    raise RuntimeError(f"fetch failed: {url} {params} -- {last_err}")


def discover_symbols(client: httpx.Client) -> list[dict[str, Any]]:
    info = fetch_json(client, "/fapi/v1/exchangeInfo")
    out = []
    for s in info.get("symbols", []):
        if (
            s.get("quoteAsset") == "USDT"
            and s.get("contractType") == "PERPETUAL"
            and s.get("status") == "TRADING"
        ):
            out.append(
                {
                    "symbol": s["symbol"],
                    "base_asset": s.get("baseAsset", ""),
                    "quote_asset": s.get("quoteAsset", ""),
                    "onboard_ms": int(s.get("onboardDate") or 0),
                }
            )
    return out


class FuturesBackfill:
    def __init__(self, *, delay_ms: int = DEFAULT_DELAY_MS) -> None:
        self.client = httpx.Client(headers={"User-Agent": "tread-futures/1.0"})
        self.store = ClickHouseStore(load_settings())
        self.delay = max(0, delay_ms) / 1000.0

    def close(self) -> None:
        self.client.close()

    def _stored_time(self, query: str, parameters: dict[str, str]) -> datetime | None:
        rows = self.store.rows(query, parameters)
        if not rows or not rows[0][0]:
            return None
        value = rows[0][1]
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

    def existing_max_open_time(self, symbol: str, interval: str) -> datetime | None:
        return self._stored_time(
            """
            SELECT count(), max(open_time)
            FROM ohlcv
            WHERE exchange={exchange:String} AND market={market:String}
              AND symbol={symbol:String} AND interval={interval:String}
            """,
            {
                "exchange": EXCHANGE_ID,
                "market": MARKET,
                "symbol": symbol,
                "interval": interval,
            },
        )

    def existing_min_open_time(self, symbol: str, interval: str) -> datetime | None:
        return self._stored_time(
            """
            SELECT count(), min(open_time)
            FROM ohlcv
            WHERE exchange={exchange:String} AND market={market:String}
              AND symbol={symbol:String} AND interval={interval:String}
            """,
            {
                "exchange": EXCHANGE_ID,
                "market": MARKET,
                "symbol": symbol,
                "interval": interval,
            },
        )

    def persist_symbol(self, item: dict[str, Any]) -> None:
        now = utc_now()
        onboard = ms_to_dt(item["onboard_ms"]) if item.get("onboard_ms") else None
        self.store.insert(
            "symbols",
            [
                (
                    EXCHANGE_ID,
                    MARKET,
                    item["symbol"],
                    item.get("base_asset", ""),
                    item.get("quote_asset", ""),
                    "TRADING",
                    onboard,
                    now,
                    now,
                    json.dumps(item, separators=(",", ":")),
                )
            ],
            [
                "exchange",
                "market",
                "symbol",
                "base_asset",
                "quote_asset",
                "status",
                "onboard_time",
                "first_seen_at",
                "last_seen_at",
                "raw_json",
            ],
        )

    def persist_klines(self, symbol: str, interval: str, rows: list[list]) -> int:
        now = utc_now()
        out = []
        for r in rows:
            out.append(
                (
                    EXCHANGE_ID,
                    MARKET,
                    symbol,
                    interval,
                    ms_to_dt(int(r[0])),
                    ms_to_dt(int(r[6])),
                    str(r[1]),
                    str(r[2]),
                    str(r[3]),
                    str(r[4]),
                    str(r[5]),
                    str(r[7]),
                    int(r[8]),
                    str(r[9]),
                    str(r[10]),
                    now,
                )
            )
        if out:
            self.store.insert(
                "ohlcv",
                out,
                [
                    "exchange",
                    "market",
                    "symbol",
                    "interval",
                    "open_time",
                    "close_time",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "quote_volume",
                    "trade_count",
                    "taker_buy_base_volume",
                    "taker_buy_quote_volume",
                    "ingested_at",
                ],
            )
        return len(out)

    def backfill_klines(
        self, symbol: str, interval: str, *, max_pages: int, forward: bool
    ) -> dict:
        if forward:
            existing_max = self.existing_max_open_time(symbol, interval)
            since = int(existing_max.timestamp() * 1000) if existing_max else None
        else:
            existing_min = self.existing_min_open_time(symbol, interval)
            until = int(existing_min.timestamp() * 1000) - 1 if existing_min else None

        rows_written = 0
        requests_made = 0
        stop_reason = "empty"
        page_limit = FORWARD_KLINE_LIMIT if forward else DEFAULT_KLINE_LIMIT
        for _ in range(max_pages or 10**9):
            params = {"symbol": symbol, "interval": interval, "limit": page_limit}
            if forward and since is not None:
                params["startTime"] = since
            elif not forward and until is not None:
                params["endTime"] = until
            request_cutoff_ms = time.time_ns() // 1_000_000
            try:
                data = fetch_json(self.client, "/fapi/v1/klines", params)
            except Exception as e:
                LOG.warning("kline fetch failed %s %s: %s", symbol, interval, e)
                stop_reason = f"error:{e}"
                break
            requests_made += 1
            if not data:
                stop_reason = "empty"
                break
            rows_written += self.persist_klines(
                symbol, interval, closed_klines(data, request_cutoff_ms)
            )
            if forward:
                next_since = int(data[-1][0]) + 1
                if since is not None and next_since <= since:
                    stop_reason = "cursor_not_moving"
                    break
                since = next_since
            else:
                until = int(data[0][0]) - 1
                if until <= 0:
                    stop_reason = "reached_start"
                    break
            if len(data) < page_limit:
                stop_reason = "short_page"
                break
            time.sleep(self.delay)
        return {"rows": rows_written, "requests": requests_made, "stop": stop_reason}

    def existing_max_funding(self, symbol: str) -> datetime | None:
        return self._stored_time(
            """
            SELECT count(), max(funding_time)
            FROM futures_funding
            WHERE exchange={exchange:String} AND symbol={symbol:String}
            """,
            {"exchange": EXCHANGE_ID, "symbol": symbol},
        )

    def backfill_funding(self, symbol: str, *, max_pages: int) -> dict:
        existing = self.existing_max_funding(symbol)
        since = int(existing.timestamp() * 1000) + 1 if existing else 0
        rows_written = 0
        requests_made = 0
        stop_reason = "empty"
        for _ in range(max_pages or 10**9):
            params = {"symbol": symbol, "limit": 1000}
            if since > 0:
                params["startTime"] = since
            try:
                data = fetch_json(self.client, "/fapi/v1/fundingRate", params)
            except Exception as e:
                LOG.warning("funding fetch failed %s: %s", symbol, e)
                stop_reason = f"error:{e}"
                break
            requests_made += 1
            if not data:
                stop_reason = "empty"
                break
            now = utc_now()
            out = []
            for r in data:
                out.append(
                    (
                        EXCHANGE_ID,
                        symbol,
                        ms_to_dt(int(r["fundingTime"])),
                        float(r["fundingRate"]),
                        float(r["markPrice"]) if r.get("markPrice") else None,
                        now,
                    )
                )
            self.store.insert(
                "futures_funding",
                out,
                [
                    "exchange",
                    "symbol",
                    "funding_time",
                    "funding_rate",
                    "mark_price",
                    "ingested_at",
                ],
            )
            rows_written += len(out)
            next_since = int(data[-1]["fundingTime"]) + 1
            if next_since <= since:
                stop_reason = "cursor_not_moving"
                break
            since = next_since
            if len(data) < 1000:
                stop_reason = "short_page"
                break
            time.sleep(self.delay)
        return {"rows": rows_written, "requests": requests_made, "stop": stop_reason}

    def existing_max_oi(self, symbol: str, period: str) -> datetime | None:
        return self._stored_time(
            """
            SELECT count(), max(timestamp)
            FROM futures_open_interest
            WHERE exchange={exchange:String} AND symbol={symbol:String} AND period={period:String}
            """,
            {"exchange": EXCHANGE_ID, "symbol": symbol, "period": period},
        )

    def persist_open_interest(
        self, symbol: str, period: str, rows: list[dict[str, Any]]
    ) -> int:
        now = utc_now()
        output = [
            (
                EXCHANGE_ID,
                symbol,
                period,
                ms_to_dt(int(row["timestamp"])),
                float(row["sumOpenInterest"]),
                float(row["sumOpenInterestValue"]),
                now,
            )
            for row in rows
        ]
        self.store.insert(
            "futures_open_interest",
            output,
            [
                "exchange",
                "symbol",
                "period",
                "timestamp",
                "sum_open_interest",
                "sum_open_interest_value",
                "ingested_at",
            ],
        )
        return len(output)

    def backfill_open_interest(
        self, symbol: str, period: str, *, max_pages: int
    ) -> dict:
        # OI history endpoint only returns last 30 days max — single window per call
        existing = self.existing_max_oi(symbol, period)
        since = int(existing.timestamp() * 1000) + 1 if existing else None
        rows_written = 0
        requests_made = 0
        stop_reason = "empty"
        for _ in range(max_pages or 10**9):
            params = {"symbol": symbol, "period": period, "limit": 500}
            if since is not None:
                params["startTime"] = since
            try:
                data = fetch_json(self.client, "/futures/data/openInterestHist", params)
            except Exception as e:
                LOG.warning("OI fetch failed %s %s: %s", symbol, period, e)
                stop_reason = f"error:{e}"
                break
            requests_made += 1
            if not data:
                stop_reason = "empty"
                break
            fresh = [
                row for row in data if since is None or int(row["timestamp"]) >= since
            ]
            if not fresh:
                stop_reason = "up_to_date"
                break
            rows_written += self.persist_open_interest(symbol, period, fresh)
            next_since = int(fresh[-1]["timestamp"]) + 1
            if since is not None and next_since <= since:
                stop_reason = "cursor_not_moving"
                break
            since = next_since
            if len(data) < 500:
                stop_reason = "short_page"
                break
            time.sleep(self.delay)
        return {"rows": rows_written, "requests": requests_made, "stop": stop_reason}

    def find_open_interest_gaps(
        self, symbols: list[str], periods: list[str], *, lookback_days: int
    ) -> list[tuple[str, str, datetime, datetime]]:
        unknown = sorted(set(periods) - OI_PERIOD_SECONDS.keys())
        if unknown:
            raise ValueError(f"unsupported OI periods: {','.join(unknown)}")
        repair_cutoff = utc_now() - timedelta(days=lookback_days)
        rows = self.store.rows(
            """
            SELECT symbol, period, previous_timestamp, timestamp
            FROM
            (
                SELECT
                    symbol,
                    period,
                    timestamp,
                    multiIf(
                        period='5m', 300,
                        period='30m', 1800,
                        period='1h', 3600,
                        period='2h', 7200,
                        period='4h', 14400,
                        period='6h', 21600,
                        period='12h', 43200,
                        86400
                    ) AS step_seconds,
                    lagInFrame(timestamp, 1, timestamp) OVER
                    (
                        PARTITION BY symbol, period
                        ORDER BY timestamp
                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                    ) AS previous_timestamp
                FROM futures_open_interest FINAL
                WHERE exchange={exchange:String}
                  AND has({symbols:Array(String)}, symbol)
                  AND has({periods:Array(String)}, period)
                  AND timestamp >= {scan_cutoff:DateTime64(3)}
            )
            WHERE timestamp >= {repair_cutoff:DateTime64(3)}
              AND dateDiff('second', previous_timestamp, timestamp) > step_seconds
            ORDER BY symbol, period, previous_timestamp
            """,
            {
                "exchange": EXCHANGE_ID,
                "symbols": symbols,
                "periods": periods,
                "scan_cutoff": repair_cutoff - timedelta(days=1),
                "repair_cutoff": repair_cutoff,
            },
        )
        gaps = []
        for symbol, period, previous, following in rows:
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
            if following.tzinfo is None:
                following = following.replace(tzinfo=timezone.utc)
            gaps.append((symbol, period, previous, following))
        return gaps

    def repair_open_interest_gap(
        self,
        symbol: str,
        period: str,
        previous: datetime,
        following: datetime,
        *,
        dry_run: bool,
    ) -> dict[str, int]:
        chunks = oi_gap_chunks(previous, following, period)
        step_ms = OI_PERIOD_SECONDS[period] * 1000
        source_rows: dict[int, dict[str, Any]] = {}
        requests_made = 0
        errors = 0
        for missing in chunks:
            expected = set(missing)
            params = {
                "symbol": symbol,
                "period": period,
                "limit": 500,
                "startTime": missing[0] - step_ms,
                "endTime": missing[-1] + step_ms,
            }
            requests_made += 1
            try:
                data = fetch_json(self.client, "/futures/data/openInterestHist", params)
                for row in data:
                    timestamp = int(row["timestamp"])
                    if timestamp in expected:
                        source_rows[timestamp] = row
            except Exception as error:
                errors += 1
                LOG.warning("OI repair fetch failed %s %s: %s", symbol, period, error)
            time.sleep(self.delay)

        recovered = [source_rows[timestamp] for timestamp in sorted(source_rows)]
        rows_written = 0
        if recovered and not dry_run:
            rows_written = self.persist_open_interest(symbol, period, recovered)
        missing_points = sum(len(chunk) for chunk in chunks)
        return {
            "missing": missing_points,
            "source_rows": len(recovered),
            "rows": rows_written,
            "unresolved": missing_points - len(recovered),
            "requests": requests_made,
            "errors": errors,
        }

    def repair_open_interest_gaps(
        self,
        symbols: list[dict[str, Any]],
        periods: list[str],
        *,
        lookback_days: int,
        dry_run: bool,
    ) -> dict[str, int]:
        gaps = self.find_open_interest_gaps(
            [item["symbol"] for item in symbols],
            periods,
            lookback_days=lookback_days,
        )
        summary = {
            "oi_gap_ranges": len(gaps),
            "oi_gap_points": 0,
            "oi_repair_source_rows": 0,
            "oi_repair_rows": 0,
            "oi_repair_unresolved": 0,
            "oi_repair_requests": 0,
            "oi_repair_errors": 0,
        }
        for symbol, period, previous, following in gaps:
            result = self.repair_open_interest_gap(
                symbol, period, previous, following, dry_run=dry_run
            )
            summary["oi_gap_points"] += result["missing"]
            summary["oi_repair_source_rows"] += result["source_rows"]
            summary["oi_repair_rows"] += result["rows"]
            summary["oi_repair_unresolved"] += result["unresolved"]
            summary["oi_repair_requests"] += result["requests"]
            summary["oi_repair_errors"] += result["errors"]
        if summary["oi_repair_unresolved"]:
            LOG.warning(
                "OI repair left %d source-missing points unresolved",
                summary["oi_repair_unresolved"],
            )
        return summary

    def run_klines(
        self,
        symbols: list[dict[str, Any]],
        intervals: list[str],
        *,
        max_pages: int,
        forward: bool,
    ) -> dict:
        summary = {"klines_rows": 0, "klines_requests": 0, "klines_errors": 0}
        for i, sym in enumerate(symbols, start=1):
            self.persist_symbol(sym)
            for iv in intervals:
                try:
                    r = self.backfill_klines(
                        sym["symbol"], iv, max_pages=max_pages, forward=forward
                    )
                    summary["klines_rows"] += r["rows"]
                    summary["klines_requests"] += r["requests"]
                    summary["klines_errors"] += r["stop"] == "cursor_not_moving" or str(
                        r["stop"]
                    ).startswith("error:")
                    LOG.debug(
                        "klines %s/%s %s %s rows=%s req=%s stop=%s",
                        i,
                        len(symbols),
                        sym["symbol"],
                        iv,
                        r["rows"],
                        r["requests"],
                        r["stop"],
                    )
                except Exception as e:
                    summary["klines_errors"] += 1
                    LOG.exception("klines failed %s %s: %s", sym["symbol"], iv, e)
        return summary

    def run_funding(self, symbols: list[dict[str, Any]], *, max_pages: int) -> dict:
        summary = {"funding_rows": 0, "funding_requests": 0, "funding_errors": 0}
        for i, sym in enumerate(symbols, start=1):
            try:
                r = self.backfill_funding(sym["symbol"], max_pages=max_pages)
                summary["funding_rows"] += r["rows"]
                summary["funding_requests"] += r["requests"]
                summary["funding_errors"] += r["stop"] == "cursor_not_moving" or str(
                    r["stop"]
                ).startswith("error:")
                LOG.debug(
                    "funding %s/%s %s rows=%s req=%s stop=%s",
                    i,
                    len(symbols),
                    sym["symbol"],
                    r["rows"],
                    r["requests"],
                    r["stop"],
                )
            except Exception as e:
                summary["funding_errors"] += 1
                LOG.exception("funding failed %s: %s", sym["symbol"], e)
        return summary

    def run_open_interest(
        self, symbols: list[dict[str, Any]], periods: list[str], *, max_pages: int
    ) -> dict:
        summary = {"oi_rows": 0, "oi_requests": 0, "oi_errors": 0}
        for i, sym in enumerate(symbols, start=1):
            for p in periods:
                try:
                    r = self.backfill_open_interest(
                        sym["symbol"], p, max_pages=max_pages
                    )
                    summary["oi_rows"] += r["rows"]
                    summary["oi_requests"] += r["requests"]
                    summary["oi_errors"] += r["stop"] == "cursor_not_moving" or str(
                        r["stop"]
                    ).startswith("error:")
                    LOG.debug(
                        "OI %s/%s %s %s rows=%s req=%s stop=%s",
                        i,
                        len(symbols),
                        sym["symbol"],
                        p,
                        r["rows"],
                        r["requests"],
                        r["stop"],
                    )
                except Exception as e:
                    summary["oi_errors"] += 1
                    LOG.exception("OI failed %s %s: %s", sym["symbol"], p, e)
        return summary


def main() -> None:
    p = argparse.ArgumentParser(description="Binance USDT-M Futures backfill")
    p.add_argument("--intervals", default="1h,4h,1d")
    p.add_argument("--periods", default="1h,4h,1d", help="OI periods")
    p.add_argument(
        "--symbols", default="", help="comma-sep symbols (empty = discover all)"
    )
    p.add_argument("--max-symbols", type=int, default=0)
    p.add_argument("--max-pages-per-symbol", type=int, default=5)
    p.add_argument("--delay-ms", type=int, default=DEFAULT_DELAY_MS)
    p.add_argument(
        "--forward",
        action="store_true",
        help="catch up from the latest stored timestamp",
    )
    p.add_argument("--klines", action="store_true")
    p.add_argument("--funding", action="store_true")
    p.add_argument("--open-interest", action="store_true")
    p.add_argument(
        "--repair-oi-gaps",
        action="store_true",
        help="retry interior OI gaps using exact Binance source timestamps",
    )
    p.add_argument("--repair-lookback-days", type=int, default=29)
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="fetch and report repairable OI gaps without inserting",
    )
    p.add_argument("--all", action="store_true", help="run klines + funding + OI")
    args = p.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not 1 <= args.repair_lookback_days <= 29:
        p.error("--repair-lookback-days must be between 1 and 29")
    if args.dry_run and not args.repair_oi_gaps:
        p.error("--dry-run requires --repair-oi-gaps")
    if args.dry_run and (args.klines or args.funding or args.open_interest or args.all):
        p.error("--dry-run cannot be combined with write modes")
    if not (
        args.klines
        or args.funding
        or args.open_interest
        or args.repair_oi_gaps
        or args.all
    ):
        args.klines = True

    bf = FuturesBackfill(delay_ms=args.delay_ms)
    started = time.monotonic()
    try:
        all_syms = discover_symbols(bf.client)
        LOG.info("discovered %d perpetual USDT symbols", len(all_syms))
        if args.symbols:
            wanted = set(
                s.strip().upper() for s in args.symbols.split(",") if s.strip()
            )
            syms = [s for s in all_syms if s["symbol"] in wanted]
        else:
            syms = all_syms
        if args.max_symbols > 0:
            syms = syms[: args.max_symbols]
        LOG.info("running on %d symbols", len(syms))
        summary = {}
        if args.klines or args.all:
            summary.update(
                bf.run_klines(
                    syms,
                    args.intervals.split(","),
                    max_pages=args.max_pages_per_symbol,
                    forward=args.forward,
                )
            )
        if args.funding or args.all:
            summary.update(bf.run_funding(syms, max_pages=args.max_pages_per_symbol))
        if args.open_interest or args.all:
            summary.update(
                bf.run_open_interest(
                    syms, args.periods.split(","), max_pages=args.max_pages_per_symbol
                )
            )
        if args.repair_oi_gaps:
            summary.update(
                bf.repair_open_interest_gaps(
                    syms,
                    [period.strip() for period in args.periods.split(",")],
                    lookback_days=args.repair_lookback_days,
                    dry_run=args.dry_run,
                )
            )
        summary["elapsed_seconds"] = round(time.monotonic() - started, 3)
        print(json.dumps(summary), flush=True)
    finally:
        bf.close()


if __name__ == "__main__":
    main()
