// Shared technical indicators (single source of truth for the web app).

import { ema } from "@/lib/ch";

export function rsi(closes, period = 14) {
  const out = new Array(closes.length).fill(null);
  if (closes.length <= period) return out;
  let gain = 0, loss = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    if (d >= 0) gain += d; else loss -= d;
  }
  let avgG = gain / period, avgL = loss / period;
  out[period] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
  for (let i = period + 1; i < closes.length; i++) {
    const d = closes[i] - closes[i - 1];
    avgG = (avgG * (period - 1) + Math.max(d, 0)) / period;
    avgL = (avgL * (period - 1) + Math.max(-d, 0)) / period;
    out[i] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
  }
  return out;
}

export function macd(closes, fast = 12, slow = 26, sig = 9) {
  const ef = ema(closes, fast), es = ema(closes, slow);
  const line = closes.map((_, i) => ef[i] - es[i]);
  const signal = ema(line, sig);
  const hist = line.map((v, i) => v - signal[i]);
  return { line, signal, hist };
}

export function atr(rows, period = 10) {
  const out = new Array(rows.length).fill(null);
  let a;
  const trs = [];
  for (let i = 1; i < rows.length; i++) {
    const tr = Math.max(
      rows[i].h - rows[i].l,
      Math.abs(rows[i].h - rows[i - 1].c),
      Math.abs(rows[i].l - rows[i - 1].c)
    );
    trs.push(tr);
    if (trs.length === period) a = trs.reduce((x, y) => x + y, 0) / period;
    else if (trs.length > period) a = (a * (period - 1) + tr) / period;
    out[i] = a ?? null;
  }
  return out;
}

export function supertrend(rows, period = 10, mult = 3) {
  const n = rows.length;
  const st = new Array(n).fill(null);
  const dir = new Array(n).fill(0); // 1 up, -1 down
  const a = atr(rows, period);
  let fU = null, fL = null, d = 1;
  for (let i = 0; i < n; i++) {
    if (a[i] == null) continue;
    const mid = (rows[i].h + rows[i].l) / 2;
    const bU = mid + mult * a[i], bL = mid - mult * a[i];
    if (fU == null) { fU = bU; fL = bL; d = -1; }  // TV init: isDownTrend until ATR ready
    else {
      fU = bU < fU || rows[i - 1].c > fU ? bU : fU;
      fL = bL > fL || rows[i - 1].c < fL ? bL : fL;
      if (rows[i].c > fU) d = 1;
      else if (rows[i].c < fL) d = -1;
    }
    dir[i] = d;
    st[i] = d === 1 ? fL : fU;
  }
  return { st, dir };
}

export function adx(rows, period = 14) {
  const n = rows.length;
  const out = { adx: new Array(n).fill(null), pdi: new Array(n).fill(null), mdi: new Array(n).fill(null) };
  let sTR = 0, sPDM = 0, sMDM = 0;
  const dxs = [];
  let adxV = null;
  for (let i = 1; i < n; i++) {
    const up = rows[i].h - rows[i - 1].h;
    const dn = rows[i - 1].l - rows[i].l;
    const pdm = up > dn && up > 0 ? up : 0;
    const mdm = dn > up && dn > 0 ? dn : 0;
    const tr = Math.max(
      rows[i].h - rows[i].l,
      Math.abs(rows[i].h - rows[i - 1].c),
      Math.abs(rows[i].l - rows[i - 1].c)
    );
    if (i <= period) {
      sTR += tr; sPDM += pdm; sMDM += mdm;
      if (i < period) continue;
    } else {
      sTR = sTR - sTR / period + tr;
      sPDM = sPDM - sPDM / period + pdm;
      sMDM = sMDM - sMDM / period + mdm;
    }
    const pdi = sTR === 0 ? 0 : (100 * sPDM) / sTR;
    const mdi = sTR === 0 ? 0 : (100 * sMDM) / sTR;
    out.pdi[i] = pdi;
    out.mdi[i] = mdi;
    const dx = pdi + mdi === 0 ? 0 : (100 * Math.abs(pdi - mdi)) / (pdi + mdi);
    if (dxs.length < period) {
      dxs.push(dx);
      if (dxs.length === period) adxV = dxs.reduce((x, y) => x + y, 0) / period;
    } else {
      adxV = (adxV * (period - 1) + dx) / period;
    }
    out.adx[i] = adxV;
  }
  return out;
}
