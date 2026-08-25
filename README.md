# CoinLake

CoinLake is a self-hosted pipeline for collecting public Binance market data in
ClickHouse. It also includes a local, read-only market terminal for inspecting
the stored data.

## Included

- Binance USDT Spot and USDT-M Futures symbols
- Closed OHLCV candles for `15m`, `1h`, `4h`, and `1d`
- Futures funding rates and open interest
- Idempotent forward catch-up and historical backfill tools
- A Next.js terminal with candlesticks, volume, EMA, RSI, Supertrend, ADX, and MACD

No exchange API key is required for collection. CoinLake does not send live
orders.

## Architecture

```text
Binance public APIs -> Python collectors -> ClickHouse -> local Next.js terminal
```

## Quick start

Prerequisites: Docker with Compose, a reachable ClickHouse instance, Python for
local tests, and a current Node.js LTS release for the terminal.

1. Initialize ClickHouse once with [`v1/sql/init.sql`](v1/sql/init.sql).
2. Create the local configuration:

   ```sh
   cd v1
   cp .env.example .env
   ```

3. Set the ClickHouse connection in `.env`, then start the collectors:

   ```sh
   docker build -t tread-futures-collector:latest .
   docker compose up -d futures-fast futures-slow spot-binance-fast spot-binance-slow
   docker compose logs -f
   ```

4. Start the local terminal:

   ```sh
   cd web
   npm ci
   npm run dev
   ```

   Open <http://localhost:3210>.

See [`v1/README.md`](v1/README.md) for collector schedules, backfill behavior,
and data rules.

## Data integrity

- Only finalized candles are persisted.
- Missing source fields remain `NULL`; they are never replaced with invented
  zeroes.
- Catch-up jobs resume from stored data and can be rerun safely.
- ClickHouse is the source of truth for the terminal.

## Security

- Keep credentials only in `v1/.env`; it is excluded from Git.
- Never commit exchange keys, ClickHouse passwords, private addresses, or
  deployment-specific paths.
- The terminal has no login screen. Keep it on a trusted network or add
  authentication before exposing it through a reverse proxy.

## Verification

```sh
cd v1
python -m pytest tests -q

cd web
npm ci
npm run build
```

CoinLake is research infrastructure, not financial advice or a promise of
profit.
