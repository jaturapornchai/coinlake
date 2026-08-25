"""Collect closed Spot candles from Binance."""

import argparse
import json
import logging
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

import httpx

from altcoin_scanner.config import load_settings
from altcoin_scanner.storage import ClickHouseStore

LOG = logging.getLogger("spot_backfill")
MARKET = "spot"
INTERVAL_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
BASE_URL = os.getenv(
    "BINANCE_SPOT_BASE_URL", "https://data-api.binance.vision"
).rstrip("/")
DEFAULT_DELAY_MS = 250
DEFAULT_WORKERS = 2


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ms_to_dt(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)


def fetch_json(
    client: httpx.Client,
    base_url: str,
    path: str,
    params: dict[str, Any] | None = None,
    *,
    retries: int = 5,
) -> Any:
    url = f"{base_url}{path}"
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            response = client.get(url, params=params, timeout=30.0)
            if response.status_code in (418, 429):
                wait = float(response.headers.get("Retry-After", attempt + 1))
                time.sleep(min(max(wait, 1), 30))
                continue
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as error:
            if error.response.status_code < 500:
                detail = error.response.text[:200].replace("\n", " ")
                raise RuntimeError(
                    f"HTTP {error.response.status_code}: {detail}"
                ) from error
            last_error = error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            last_error = error
        if attempt + 1 < retries:
            time.sleep(attempt + 1)
    raise RuntimeError(f"fetch failed: {url} {params} -- {last_error}")


def discover_binance(client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_json(client, BASE_URL, "/api/v3/exchangeInfo")
    result = []
    for row in payload.get("symbols", []):
        if row.get("quoteAsset") != "USDT":
            continue
        active = row.get("status") == "TRADING" and row.get(
            "isSpotTradingAllowed", False
        )
        result.append(
            {
                "symbol": row["symbol"],
                "base_asset": row.get("baseAsset", ""),
                "quote_asset": row.get("quoteAsset", ""),
                "status": "TRADING" if active else str(row.get("status", "UNKNOWN")),
                "active": active,
                "onboard_ms": None,
                "raw": row,
            }
        )
    return result


def normalize_binance(rows: list[list], cutoff_ms: int) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        if len(row) < 11 or int(row[6]) >= cutoff_ms:
            continue
        result.append(
            {
                "open_ms": int(row[0]),
                "close_ms": int(row[6]),
                "open": str(row[1]),
                "high": str(row[2]),
                "low": str(row[3]),
                "close": str(row[4]),
                "volume": str(row[5]),
                "quote_volume": str(row[7]),
                "trade_count": int(row[8]),
                "taker_base": str(row[9]),
                "taker_quote": str(row[10]),
            }
        )
    return result


class SpotBackfill:
    def __init__(self, *, delay_ms: int) -> None:
        self.exchange = "binance"
        self.base_url = BASE_URL
        self.delay = max(delay_ms, 0) / 1000
        self.client = httpx.Client(
            headers={"User-Agent": "tread-binance-spot/1.0"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=20),
        )
        self.store = ClickHouseStore(load_settings())
        self.insert_lock = threading.Lock()
        self.rate_lock = threading.Lock()
        self.next_request_at = 0.0
        self.request_interval = self.delay
        self.cursors = self._load_cursors()

    def close(self) -> None:
        self.client.close()

    def fetch(self, path: str, params: dict[str, Any]) -> Any:
        with self.rate_lock:
            wait = self.next_request_at - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next_request_at = time.monotonic() + self.request_interval
        return fetch_json(self.client, self.base_url, path, params)

    def _load_cursors(self) -> dict[tuple[str, str], tuple[datetime, datetime]]:
        rows = self.store.rows(
            """
            SELECT symbol, interval, min(open_time), max(open_time)
            FROM ohlcv
            WHERE exchange={exchange:String} AND market={market:String}
            GROUP BY symbol, interval
            """,
            {"exchange": self.exchange, "market": MARKET},
        )
        return {
            (symbol, interval): (
                first.replace(tzinfo=timezone.utc) if first.tzinfo is None else first,
                last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last,
            )
            for symbol, interval, first, last in rows
        }

    def persist_symbols(self, symbols: list[dict[str, Any]]) -> None:
        existing = dict(
            self.store.rows(
                """
                SELECT symbol, min(first_seen_at)
                FROM symbols FINAL
                WHERE exchange={exchange:String} AND market={market:String}
                GROUP BY symbol
                """,
                {"exchange": self.exchange, "market": MARKET},
            )
        )
        now = utc_now()
        rows = []
        for item in symbols:
            first_seen = existing.get(item["symbol"], now)
            if first_seen.tzinfo is None:
                first_seen = first_seen.replace(tzinfo=timezone.utc)
            onboard = ms_to_dt(item["onboard_ms"]) if item.get("onboard_ms") else None
            rows.append(
                (
                    self.exchange,
                    MARKET,
                    item["symbol"],
                    item["base_asset"],
                    item["quote_asset"],
                    item["status"],
                    onboard,
                    first_seen,
                    now,
                    json.dumps(
                        item["raw"],
                        ensure_ascii=False,
                        separators=(",", ":"),
                        default=str,
                    ),
                )
            )
        self.store.insert(
            "symbols",
            rows,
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

    def persist_klines(
        self, symbol: str, interval: str, candles: list[dict[str, Any]]
    ) -> int:
        if not candles:
            return 0
        now = utc_now()
        rows = [
            (
                self.exchange,
                MARKET,
                symbol,
                interval,
                ms_to_dt(row["open_ms"]),
                ms_to_dt(row["close_ms"]),
                row["open"],
                row["high"],
                row["low"],
                row["close"],
                row["volume"],
                row["quote_volume"],
                row["trade_count"],
                row["taker_base"],
                row["taker_quote"],
                now,
            )
            for row in candles
        ]
        with self.insert_lock:
            self.store.insert(
                "ohlcv",
                rows,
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
        return len(rows)

    def backfill_klines(
        self,
        item: dict[str, Any],
        interval: str,
        *,
        max_pages: int,
        forward: bool,
    ) -> dict[str, Any]:
        key = (item["symbol"], interval)
        current = self.cursors.get(key)
        cursor = (
            int(current[1].timestamp() * 1000)
            if forward and current
            else int(current[0].timestamp() * 1000) - 1
            if current
            else None
        )
        limit = 99 if forward else 1000
        rows_written = requests = 0
        stop = "max_pages"
        for _ in range(max_pages or 10**9):
            params: dict[str, Any] = {
                "symbol": item["symbol"],
                "interval": interval,
                "limit": limit,
            }
            if cursor is not None:
                params["startTime" if forward else "endTime"] = cursor
            cutoff_ms = time.time_ns() // 1_000_000
            try:
                data = self.fetch("/api/v3/klines", params)
            except Exception as error:
                return {
                    "rows": rows_written,
                    "requests": requests,
                    "stop": f"error:{error}",
                }
            requests += 1
            if not data:
                stop = "up_to_date" if forward else "reached_start"
                break
            rows_written += self.persist_klines(
                item["symbol"], interval, normalize_binance(data, cutoff_ms)
            )
            next_cursor = int(data[-1][0]) + 1 if forward else int(data[0][0]) - 1
            if cursor is not None and (
                (forward and next_cursor <= cursor)
                or (not forward and next_cursor >= cursor)
            ):
                stop = "cursor_not_moving"
                break
            cursor = next_cursor
            if len(data) < limit:
                stop = "up_to_date" if forward else "reached_start"
                break
        return {"rows": rows_written, "requests": requests, "stop": stop}

    def run(
        self,
        symbols: list[dict[str, Any]],
        intervals: list[str],
        *,
        max_pages: int,
        forward: bool,
        workers: int,
    ) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "exchange": self.exchange,
            "symbols": len(symbols),
            "rows": 0,
            "requests": 0,
            "errors": 0,
        }
        self.request_interval = self.delay / max(workers, 1)
        stops: Counter[str] = Counter()
        tasks = [(item, interval) for interval in intervals for item in symbols]
        with ThreadPoolExecutor(max_workers=max(workers, 1)) as pool:
            futures = {
                pool.submit(
                    self.backfill_klines,
                    item,
                    interval,
                    max_pages=max_pages,
                    forward=forward,
                ): (item["symbol"], interval)
                for item, interval in tasks
            }
            for completed, future in enumerate(as_completed(futures), start=1):
                symbol, interval = futures[future]
                try:
                    result = future.result()
                except Exception as error:
                    result = {"rows": 0, "requests": 0, "stop": f"error:{error}"}
                summary["rows"] += result["rows"]
                summary["requests"] += result["requests"]
                stop = str(result["stop"])
                stops[stop.split(":", 1)[0]] += 1
                if stop.startswith("error:") or stop == "cursor_not_moving":
                    summary["errors"] += 1
                    LOG.error("%s %s stopped: %s", symbol, interval, stop)
                if completed % 100 == 0:
                    LOG.info(
                        "completed %d/%d symbol-interval tasks", completed, len(tasks)
                    )
        summary["stop_reasons"] = dict(stops)
        return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Spot OHLCV collector and backfill")
    parser.add_argument("--intervals", default="1h,4h,1d")
    parser.add_argument("--symbols", default="")
    parser.add_argument("--max-symbols", type=int, default=0)
    parser.add_argument("--max-pages-per-symbol", type=int, default=5)
    parser.add_argument("--delay-ms", type=int)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--forward", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    intervals = [item.strip() for item in args.intervals.split(",") if item.strip()]
    invalid = [item for item in intervals if item not in INTERVAL_SECONDS]
    if invalid:
        parser.error(f"unsupported intervals: {','.join(invalid)}")

    collector = SpotBackfill(
        delay_ms=(
            args.delay_ms
            if args.delay_ms is not None
            else int(os.getenv("BINANCE_SPOT_DELAY_MS", DEFAULT_DELAY_MS))
        ),
    )
    started = time.monotonic()
    try:
        discovered = discover_binance(collector.client)
        collector.persist_symbols(discovered)
        symbols = [item for item in discovered if item["active"]]
        if args.symbols:
            wanted = {
                item.strip().upper() for item in args.symbols.split(",") if item.strip()
            }
            symbols = [item for item in symbols if item["symbol"].upper() in wanted]
        if args.max_symbols > 0:
            symbols = symbols[: args.max_symbols]
        workers = args.workers or int(
            os.getenv("BINANCE_SPOT_WORKERS", DEFAULT_WORKERS)
        )
        LOG.info(
            "discovered=%d active=%d intervals=%s direction=%s workers=%d",
            len(discovered),
            len(symbols),
            ",".join(intervals),
            "forward" if args.forward else "backward",
            workers,
        )
        summary = collector.run(
            symbols,
            intervals,
            max_pages=args.max_pages_per_symbol,
            forward=args.forward,
            workers=workers,
        )
        summary["elapsed_seconds"] = round(time.monotonic() - started, 3)
        print(json.dumps(summary, sort_keys=True), flush=True)
        if summary["errors"]:
            raise SystemExit(1)
    finally:
        collector.close()


if __name__ == "__main__":
    main()
