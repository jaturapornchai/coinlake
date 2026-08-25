import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToURL } from "node:url";

// ClickHouse HTTP helper — server-side only. Credentials come from v1/.env.
const HERE = dirname(new URL(import.meta.url).pathname).replace(/^\/([A-Za-z]:)/, "$1");
const ENV_PATH = join(HERE, "..", "..", ".env");

const env = {};
try {
  for (const line of readFileSync(ENV_PATH, "utf8").split("\n")) {
    const m = line.match(/^([A-Z_]+)=(.*)$/);
    if (m) env[m[1]] = m[2].trim();
  }
} catch {
  // fall back to process.env
}

const HOST = process.env.CLICKHOUSE_HOST || env.CLICKHOUSE_HOST || "127.0.0.1";
const PORT = process.env.CLICKHOUSE_PORT || env.CLICKHOUSE_PORT || "8123";
const USER = process.env.CLICKHOUSE_USER || env.CLICKHOUSE_USER || "default";
const PASS = process.env.CLICKHOUSE_PASSWORD || env.CLICKHOUSE_PASSWORD || "";
const DB = process.env.CLICKHOUSE_DATABASE || env.CLICKHOUSE_DATABASE || "altcoin";

const AUTH = "Basic " + Buffer.from(`${USER}:${PASS}`).toString("base64");

export async function ch(sql) {
  const res = await fetch(`http://${HOST}:${PORT}/`, {
    method: "POST",
    headers: { Authorization: AUTH, "Content-Type": "text/plain" },
    body: sql + " FORMAT JSONEachRow",
    signal: AbortSignal.timeout(30_000),
  });
  if (!res.ok) throw new Error(`ClickHouse ${res.status}: ${await res.text()}`);
  const text = await res.text();
  return text.split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

export function ema(values, period) {
  const k = 2 / (period + 1);
  const out = [];
  let prev;
  for (const v of values) {
    prev = prev === undefined ? v : v * k + prev * (1 - k);
    out.push(prev);
  }
  return out;
}
