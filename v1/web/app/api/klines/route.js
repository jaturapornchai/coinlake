import { NextResponse } from "next/server";
import { ch, ema } from "@/lib/ch";
import { rsi, macd, supertrend, adx } from "@/lib/ind";

export async function GET(req) {
  const url = new URL(req.url);
  const symbol = (url.searchParams.get("symbol") || "BTCUSDT").replace(/[^A-Z0-9]/g, "");
  const interval = ["15m", "1h", "4h", "1d"].includes(url.searchParams.get("interval"))
    ? url.searchParams.get("interval") : "1h";
  const market = ["um_futures", "spot"].includes(url.searchParams.get("market"))
    ? url.searchParams.get("market") : "um_futures";
  const limit = Math.min(parseInt(url.searchParams.get("limit") || "400", 10), 1000);

  const rows = await ch(`
    SELECT open_time, toFloat64(open) o, toFloat64(high) h, toFloat64(low) l,
           toFloat64(close) c, toFloat64(quote_volume) qv
    FROM altcoin.ohlcv FINAL
    WHERE market='${market}' AND interval='${interval}' AND symbol='${symbol}'
    ORDER BY open_time DESC LIMIT ${limit}
  `);
  rows.reverse();
  const closes = rows.map((r) => r.c);
  const e7 = ema(closes, 7), e25 = ema(closes, 25), e99 = ema(closes, 99);
  const e50 = ema(closes, 50), e200 = ema(closes, 200);
  const r = rsi(closes, 14);
  const m = macd(closes);
  const sup = supertrend(rows);
  const ax = adx(rows);
  return NextResponse.json({
    symbol, interval, market,
    candles: rows.map((row, i) => ({
      time: Math.floor(new Date(row.open_time.replace(" ", "T") + "Z").getTime() / 1000),
      open: row.o, high: row.h, low: row.l, close: row.c, qv: row.qv,
      e7: e7[i], e25: e25[i], e50: e50[i], e99: e99[i], e200: e200[i],
      rsi: r[i],
      macd: m.line[i], macdSig: m.signal[i], macdHist: m.hist[i],
      st: sup.st[i], stDir: sup.dir[i],
      adx: ax.adx[i], pdi: ax.pdi[i], mdi: ax.mdi[i],
    })),
  });
}
