import threading
import unittest
from unittest.mock import patch

from altcoin_scanner.spot_backfill import (
    INTERVAL_SECONDS,
    SpotBackfill,
    discover_binance,
    normalize_binance,
)


class SpotBackfillTests(unittest.TestCase):
    def test_supported_intervals_includes_15m(self):
        self.assertEqual(INTERVAL_SECONDS["15m"], 900)
    def test_discovery_keeps_only_requested_quote_markets(self):
        binance = {
            "symbols": [
                {
                    "symbol": "BTCUSDT",
                    "baseAsset": "BTC",
                    "quoteAsset": "USDT",
                    "status": "TRADING",
                    "isSpotTradingAllowed": True,
                },
                {
                    "symbol": "ETHBTC",
                    "baseAsset": "ETH",
                    "quoteAsset": "BTC",
                    "status": "TRADING",
                    "isSpotTradingAllowed": True,
                },
            ]
        }
        with patch("altcoin_scanner.spot_backfill.fetch_json", return_value=binance):
            self.assertEqual(
                [x["symbol"] for x in discover_binance(object())], ["BTCUSDT"]
            )

    def test_normalizers_store_only_closed_candles(self):
        closed = [1000, "1", "2", "0.5", "1.5", "10", 1999, "15", 2, "5", "7"]
        open_ = [2000, "1", "2", "0.5", "1.5", "10", 2999, "15", 2, "5", "7"]
        self.assertEqual(len(normalize_binance([closed, open_], 2500)), 1)

    def test_persist_accepts_source_nulls(self):
        inserted = []

        class Store:
            def insert(self, _table, rows, _columns):
                inserted.extend(rows)

        collector = object.__new__(SpotBackfill)
        collector.exchange = "binance"
        collector.store = Store()
        collector.insert_lock = threading.Lock()
        candle = {
            "open_ms": 1000,
            "close_ms": 1999,
            "open": "1",
            "high": "1",
            "low": "1",
            "close": "1",
            "volume": "1",
            "quote_volume": None,
            "trade_count": None,
            "taker_base": None,
            "taker_quote": None,
        }
        collector.persist_klines("BTCUSDT", "1h", [candle])
        self.assertEqual(inserted[0][11:15], (None, None, None, None))

    def test_requests_are_spaced_by_the_exchange_rate_limit(self):
        collector = object.__new__(SpotBackfill)
        collector.client = object()
        collector.base_url = "https://example.test"
        collector.rate_lock = threading.Lock()
        collector.next_request_at = 10
        collector.request_interval = 0.25
        with (
            patch("altcoin_scanner.spot_backfill.time.monotonic", side_effect=[9, 10]),
            patch("altcoin_scanner.spot_backfill.time.sleep") as sleep,
            patch("altcoin_scanner.spot_backfill.fetch_json", return_value={}),
        ):
            collector.fetch("/candles", {})

        sleep.assert_called_once_with(1)
        self.assertEqual(collector.next_request_at, 10.25)


if __name__ == "__main__":
    unittest.main()
