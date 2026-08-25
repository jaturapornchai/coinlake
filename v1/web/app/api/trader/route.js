import { NextResponse } from "next/server";
import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";

const HERE = dirname(new URL(import.meta.url).pathname).replace(/^\/([A-Za-z]:)/, "$1");
const TRADER_DIR = join(HERE, "..", "..", "logs", "trader");

function readState() {
  const p = join(TRADER_DIR, "paper_state.json");
  if (!existsSync(p)) return { equity: 100, realized: 0, positions: [], trades: 0 };
  return JSON.parse(readFileSync(p, "utf8"));
}

function readTrades() {
  const p = join(TRADER_DIR, "paper_trades.csv");
  if (!existsSync(p)) return [];
  const lines = readFileSync(p, "utf8").trim().split("\n");
  if (lines.length < 2) return [];
  const head = lines[0].split(",");
  return lines.slice(1).map((l) => {
    const vals = l.split(",");
    const o = {};
    head.forEach((h, i) => (o[h] = vals[i]));
    return o;
  });
}

export async function GET() {
  const state = readState();
  const trades = readTrades();
  const equityCurve = trades
    .filter((t) => t.close_time && t.close_time !== "open")
    .map((t) => ({
      time: Math.floor(new Date(t.close_time).getTime() / 1000),
      equity: parseFloat(t.equity),
    }));
  return NextResponse.json({
    state,
    trades: trades.slice(-50).reverse(),
    equityCurve,
  });
}
