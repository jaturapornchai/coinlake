import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from altcoin_scanner.futures_backfill import (
    FuturesBackfill,
    closed_klines,
    discover_symbols,
    oi_gap_chunks,
)


class FakeClient:
    def get(self, *_args, **_kwargs):
        class Response:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "symbols": [
                        {
                            "symbol": "BTCUSDT",
                            "quoteAsset": "USDT",
                            "contractType": "PERPETUAL",
                            "status": "TRADING",
                        },
                        {
                            "symbol": "BTCUSD",
                            "quoteAsset": "USD",
                            "contractType": "PERPETUAL",
                            "status": "TRADING",
                        },
                    ]
                }

        return Response()


class FuturesBackfillTests(unittest.TestCase):
    def test_oi_gap_chunks_stay_below_binance_limit(self):
        previous = datetime(2026, 1, 1, tzinfo=timezone.utc)
        following = previous + timedelta(hours=1001)

        chunks = oi_gap_chunks(previous, following, "1h")

        self.assertEqual(sum(map(len, chunks)), 1000)
        self.assertLessEqual(max(map(len, chunks)), 498)

    def test_discovers_only_trading_usdt_perpetuals(self):
        self.assertEqual(
            [row["symbol"] for row in discover_symbols(FakeClient())], ["BTCUSDT"]
        )

    def test_timestamp_lookup_uses_query_parameters(self):
        class Store:
            def rows(self, query, parameters):
                self.query = query
                self.parameters = parameters
                return [(1, datetime(2026, 1, 1))]

        collector = object.__new__(FuturesBackfill)
        collector.store = Store()

        self.assertEqual(
            collector.existing_max_open_time("X'USDT", "1h").tzinfo, timezone.utc
        )
        self.assertNotIn("altcoin.", collector.store.query)
        self.assertEqual(collector.store.parameters["symbol"], "X'USDT")

    def test_keeps_only_closed_klines(self):
        closed = [None] * 7
        closed[6] = 1_999
        open_ = [None] * 7
        open_[6] = 2_000

        self.assertEqual(closed_klines([closed, open_], now_ms=2_000), [closed])

    def test_forward_cursor_refetches_latest_stored_candle(self):
        collector = object.__new__(FuturesBackfill)
        collector.client = object()
        collector.delay = 0
        collector.existing_max_open_time = lambda *_: datetime(
            2026, 1, 1, tzinfo=timezone.utc
        )
        captured = {}

        def fake_fetch(_client, _path, params):
            captured.update(params)
            return []

        with patch(
            "altcoin_scanner.futures_backfill.fetch_json", side_effect=fake_fetch
        ):
            collector.backfill_klines("BTCUSDT", "1h", max_pages=1, forward=True)

        self.assertEqual(captured["startTime"], 1_767_225_600_000)
        self.assertEqual(captured["limit"], 99)

    def test_request_started_before_close_does_not_store_partial_candle(self):
        collector = object.__new__(FuturesBackfill)
        collector.client = object()
        collector.delay = 0
        collector.existing_max_open_time = lambda *_: None
        stored = []
        collector.persist_klines = lambda _symbol, _interval, rows: (
            stored.extend(rows) or len(rows)
        )
        partial = [None] * 7
        partial[0] = 1_000
        partial[6] = 2_000

        with (
            patch(
                "altcoin_scanner.futures_backfill.time.time_ns",
                return_value=1_999_000_000,
            ),
            patch(
                "altcoin_scanner.futures_backfill.fetch_json", return_value=[partial]
            ),
        ):
            collector.backfill_klines("BTCUSDT", "1h", max_pages=1, forward=True)

        self.assertEqual(stored, [])

    def test_phase_summaries_count_fetch_errors_and_keep_partial_progress(self):
        collector = object.__new__(FuturesBackfill)
        collector.persist_symbol = lambda _symbol: None
        failed = {"rows": 3, "requests": 1, "stop": "error:timeout"}
        collector.backfill_klines = lambda *_args, **_kwargs: failed
        collector.backfill_funding = lambda *_args, **_kwargs: failed
        collector.backfill_open_interest = lambda *_args, **_kwargs: failed
        symbols = [{"symbol": "BTCUSDT"}]

        klines = collector.run_klines(symbols, ["1h"], max_pages=1, forward=True)
        funding = collector.run_funding(symbols, max_pages=1)
        oi = collector.run_open_interest(symbols, ["1h"], max_pages=1)

        self.assertEqual((klines["klines_rows"], klines["klines_errors"]), (3, 1))
        self.assertEqual((funding["funding_rows"], funding["funding_errors"]), (3, 1))
        self.assertEqual((oi["oi_rows"], oi["oi_errors"]), (3, 1))

    def test_phase_summary_counts_stalled_cursor_as_error(self):
        collector = object.__new__(FuturesBackfill)
        collector.persist_symbol = lambda _symbol: None
        collector.backfill_klines = lambda *_args, **_kwargs: {
            "rows": 0,
            "requests": 1,
            "stop": "cursor_not_moving",
        }

        summary = collector.run_klines(
            [{"symbol": "BTCUSDT"}], ["1h"], max_pages=1, forward=True
        )

        self.assertEqual(summary["klines_errors"], 1)

    def test_open_interest_discards_bucket_older_than_cursor(self):
        collector = object.__new__(FuturesBackfill)
        collector.client = object()
        collector.delay = 0
        collector.existing_max_oi = lambda *_args: datetime(
            2026, 1, 1, tzinfo=timezone.utc
        )
        inserted = []

        class Store:
            def insert(self, *_args):
                inserted.append(_args)

        collector.store = Store()
        stale = {
            "timestamp": 1_767_225_600_000,
            "sumOpenInterest": "1",
            "sumOpenInterestValue": "2",
        }

        with patch("altcoin_scanner.futures_backfill.fetch_json", return_value=[stale]):
            result = collector.backfill_open_interest("BTCUSDT", "1h", max_pages=1)

        self.assertEqual(result, {"rows": 0, "requests": 1, "stop": "up_to_date"})
        self.assertEqual(inserted, [])

    def test_open_interest_keeps_fresh_row_from_mixed_page(self):
        collector = object.__new__(FuturesBackfill)
        collector.client = object()
        collector.delay = 0
        collector.existing_max_oi = lambda *_args: datetime(
            2026, 1, 1, tzinfo=timezone.utc
        )
        inserted = []

        class Store:
            def insert(self, _table, rows, _columns):
                inserted.extend(rows)

        collector.store = Store()
        stale = {
            "timestamp": 1_767_225_600_000,
            "sumOpenInterest": "1",
            "sumOpenInterestValue": "2",
        }
        fresh = {
            "timestamp": 1_767_229_200_000,
            "sumOpenInterest": "3",
            "sumOpenInterestValue": "4",
        }

        with patch(
            "altcoin_scanner.futures_backfill.fetch_json",
            return_value=[stale, fresh],
        ):
            result = collector.backfill_open_interest("BTCUSDT", "1h", max_pages=1)

        self.assertEqual(result, {"rows": 1, "requests": 1, "stop": "short_page"})
        self.assertEqual(len(inserted), 1)
        self.assertEqual(inserted[0][3], datetime(2026, 1, 1, 1, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
