import { NextResponse } from "next/server";
import { ch } from "@/lib/ch";

export async function GET() {
  const rows = await ch(`
    SELECT symbol, round(sum(toFloat64(quote_volume))/1e6, 1) qv
    FROM altcoin.ohlcv FINAL
    WHERE market='um_futures' AND interval='1h' AND open_time > now64(3) - INTERVAL 2 DAY
    GROUP BY symbol HAVING qv >= 20
    ORDER BY qv DESC LIMIT 150
  `);
  return NextResponse.json(rows.map((r) => ({ symbol: r.symbol, qv: Number(r.qv) })));
}
