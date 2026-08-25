# CoinLake collectors

This directory contains the Binance public-data collectors, ClickHouse schema,
tests, and local market terminal used by CoinLake.

## Collected data

- Binance USDT Spot and USDT-M Futures symbols
- Finalized `15m`, `1h`, `4h`, and `1d` OHLCV candles
- Futures funding rates
- Futures open interest for `1h`, `4h`, and `1d`

## Setup

1. Copy `.env.example` to `.env`.
2. Set the ClickHouse connection in `.env`.
3. Execute `sql/init.sql` once for a new database.

The public Binance endpoints used by the collectors do not require an exchange
API key.

## Docker runtime

Build and start one set of collectors on a single host:

```sh
docker build -t tread-futures-collector:latest .
docker compose up -d futures-fast futures-slow spot-binance-fast spot-binance-slow
docker compose logs -f
```

Collector schedules:

- `futures-fast`: finalized Futures `15m/1h` candles every 15 minutes.
- `futures-slow`: finalized Futures `4h/1d` candles, funding, and open interest
  every hour; it also repairs recent open-interest gaps daily.
- `spot-binance-fast`: finalized Spot `15m/1h` candles every 15 minutes.
- `spot-binance-slow`: finalized Spot `4h/1d` candles every hour.

For a full historical Spot backfill, run the optional profile:

```sh
docker compose --profile backfill up spot-binance-backfill
```

Do not run another scheduler against the same tables while these services are
active. Inspect `docker compose logs`; a running container alone does not prove
that the latest collection completed successfully.

## Local market terminal

```sh
cd web
npm ci
npm run dev
```

Open <http://localhost:3210>. The terminal is read-only and uses the ClickHouse
settings from the parent `.env` file. It has no authentication, so it should not
be exposed directly to the public Internet.

## Data rules

- Only closed candles are stored.
- Missing values remain `NULL`; they are not invented as zero.
- Forward catch-up starts from the most recent stored candle.
- Backfill operations are idempotent.
- The collectors contain no live-order execution, proxy, or AI calls.

Market availability comes from the `symbols` table:

```sql
SELECT exchange, market, symbol, quote_asset, status, last_seen_at
FROM symbols FINAL
WHERE base_asset = 'BTC'
ORDER BY exchange, market, symbol;
```

## Tests

```sh
python -m pytest tests -q

cd web
npm ci
npm run build
```

## Secret handling

Keep passwords and deployment-specific values in `.env` only. Do not commit
private addresses, API keys, tokens, credentials, or production paths.
