CREATE DATABASE IF NOT EXISTS altcoin;

CREATE TABLE IF NOT EXISTS altcoin.symbols
(
    exchange String,
    market String,
    symbol String,
    base_asset String,
    quote_asset String,
    status String,
    onboard_time Nullable(DateTime64(3, 'UTC')),
    first_seen_at DateTime64(3, 'UTC'),
    last_seen_at DateTime64(3, 'UTC'),
    raw_json String
)
ENGINE = ReplacingMergeTree(last_seen_at)
ORDER BY (exchange, market, symbol);

CREATE TABLE IF NOT EXISTS altcoin.ohlcv
(
    exchange String,
    market String,
    symbol String,
    interval String,
    open_time DateTime64(3, 'UTC'),
    close_time DateTime64(3, 'UTC'),
    open Decimal(38, 18),
    high Decimal(38, 18),
    low Decimal(38, 18),
    close Decimal(38, 18),
    volume Decimal(38, 18),
    quote_volume Nullable(Decimal(38, 18)),
    trade_count Nullable(UInt64),
    taker_buy_base_volume Nullable(Decimal(38, 18)),
    taker_buy_quote_volume Nullable(Decimal(38, 18)),
    ingested_at DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYYYYMM(open_time)
ORDER BY (exchange, market, symbol, interval, open_time);

CREATE TABLE IF NOT EXISTS altcoin.futures_funding
(
    exchange String,
    symbol String,
    funding_time DateTime64(3, 'UTC'),
    funding_rate Float64,
    mark_price Nullable(Float64),
    ingested_at DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYYYYMM(funding_time)
ORDER BY (exchange, symbol, funding_time);

CREATE TABLE IF NOT EXISTS altcoin.futures_open_interest
(
    exchange String,
    symbol String,
    period String,
    timestamp DateTime64(3, 'UTC'),
    sum_open_interest Float64,
    sum_open_interest_value Float64,
    ingested_at DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYYYYMM(timestamp)
ORDER BY (exchange, symbol, period, timestamp);

-- Spot APIs do not all publish quote volume, trade count or taker flow.
-- NULL preserves "not supplied" without inventing a zero value.
ALTER TABLE altcoin.ohlcv
    MODIFY COLUMN quote_volume Nullable(Decimal(38, 18)),
    MODIFY COLUMN trade_count Nullable(UInt64),
    MODIFY COLUMN taker_buy_base_volume Nullable(Decimal(38, 18)),
    MODIFY COLUMN taker_buy_quote_volume Nullable(Decimal(38, 18));
