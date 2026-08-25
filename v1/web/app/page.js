"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { createChart, CandlestickSeries, LineSeries, HistogramSeries, createSeriesMarkers } from "lightweight-charts";

const INTERVALS = ["15m", "1h", "4h", "1d"];
const LS_KEY = "tread.layout.v1";
const loadLS = () => {
  try { return JSON.parse(localStorage.getItem(LS_KEY)) || {}; } catch { return {}; }
};
const saveLS = (patch) => {
  try {
    const cur = loadLS();
    localStorage.setItem(LS_KEY, JSON.stringify({ ...cur, ...patch }));
  } catch {}
};
const IND = [
  { id: "e7", label: "EMA7", color: "#45dff7" },
  { id: "e25", label: "EMA25", color: "#f6c85f" },
  { id: "e50", label: "EMA50", color: "#b46cff" },
  { id: "e99", label: "EMA99", color: "#ff72b6" },
  { id: "e200", label: "EMA200", color: "#52e091" },
];
const DEFAULT_IND = { e7: true, e25: true, e50: true, e99: true, e200: true, vol: true, rsi: true, st: true, adx: false, macd: false };

export default function Home() {
  const [universe, setUniverse] = useState([]);
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [symbolQuery, setSymbolQuery] = useState("BTCUSDT");
  const [interval, setInterval_] = useState("1h");
  const [market, setMarket] = useState("um_futures");
  const [last, setLast] = useState(null);
  const [trader, setTrader] = useState(null);
  const [showTrader, setShowTrader] = useState(false);
  const [legend, setLegend] = useState(null);
  const [on, setOn] = useState(DEFAULT_IND);
  const [layoutLoaded, setLayoutLoaded] = useState(false);
  const [fs, setFs] = useState(false);
  const chartEl = useRef(null);
  const eqRef = useRef(null);
  const seriesRef = useRef({});
  const markersRef = useRef([]);

  useEffect(() => {
    const saved = loadLS();
    if (saved.symbol) {
      setSymbol(saved.symbol);
      setSymbolQuery(saved.symbol);
    }
    if (INTERVALS.includes(saved.interval)) setInterval_(saved.interval);
    if (["um_futures", "spot"].includes(saved.market)) setMarket(saved.market);
    if (saved.ind && typeof saved.ind === "object") setOn({ ...DEFAULT_IND, ...saved.ind });
    setLayoutLoaded(true);
  }, []);

  // ---- main chart: full height, 3 panes, crosshair legend ----
  useEffect(() => {
    if (!layoutLoaded) return;
    const el = chartEl.current;
    if (!el) return;
    const chart = createChart(el, {
      layout: { background: { color: "#070b14" }, textColor: "#8290a8", fontFamily: "Cascadia Code, Consolas, monospace", attributionLogo: false },
      grid: { vertLines: { color: "rgba(129,154,194,0.08)" }, horzLines: { color: "rgba(129,154,194,0.08)" } },
      autoSize: true,
      crosshair: {
        mode: 0,
        vertLine: { color: "rgba(69,223,247,0.32)", labelBackgroundColor: "#17233a" },
        horzLine: { color: "rgba(69,223,247,0.22)", labelBackgroundColor: "#17233a" },
      },
      rightPriceScale: { borderColor: "rgba(129,154,194,0.18)" },
      timeScale: { borderColor: "rgba(129,154,194,0.18)" },
    });
    const candle = chart.addSeries(CandlestickSeries, {
      upColor: "#16e6aa", downColor: "#ff5c7c", borderVisible: false, wickUpColor: "#16e6aa", wickDownColor: "#ff5c7c",
    });
    const lines = {};
    for (const i of IND) {
      lines[i.id] = chart.addSeries(LineSeries, {
        color: i.color, lineWidth: i.id === "e99" || i.id === "e200" ? 2 : 1,
        priceLineVisible: false, lastValueVisible: false, title: i.label,
      });
    }
    const vol = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "" }, 1);
    const rsi = chart.addSeries(LineSeries, { color: "#d29922", lineWidth: 2, priceLineVisible: false }, 2);
    const stUp = chart.addSeries(LineSeries, { color: "#16e6aa", lineWidth: 3, priceLineVisible: false, lastValueVisible: false, title: "SuperTrend" });
    const stDn = chart.addSeries(LineSeries, { color: "#ff5c7c", lineWidth: 3, priceLineVisible: false, lastValueVisible: false });
    const stMarkers = createSeriesMarkers(candle, []);
    const adxL = chart.addSeries(LineSeries, { color: "#f0883e", lineWidth: 2, priceLineVisible: false, lastValueVisible: false }, 2);
    const pdiL = chart.addSeries(LineSeries, { color: "#3fb950", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }, 2);
    const mdiL = chart.addSeries(LineSeries, { color: "#f85149", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }, 2);
    const macdH = chart.addSeries(HistogramSeries, { priceScaleId: "" }, 3);
    const macdL = chart.addSeries(LineSeries, { color: "#58a6ff", lineWidth: 2, priceLineVisible: false, lastValueVisible: false }, 3);
    const macdS = chart.addSeries(LineSeries, { color: "#f778ba", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }, 3);
    try {
      rsi.createPriceLine({ price: 70, color: "#f85149", lineStyle: 2, title: "70" });
      rsi.createPriceLine({ price: 30, color: "#3fb950", lineStyle: 2, title: "30" });
      chart.panes()[1].setHeight(64);
      chart.panes()[2].setHeight(84);
      chart.panes()[3].setHeight(84);
    } catch {}
    seriesRef.current = { candle, ...lines, vol, rsi, stUp, stDn, stMarkers, adxL, pdiL, mdiL, macdH, macdL, macdS };
    const request = new AbortController();

    fetch(`/api/klines?symbol=${symbol}&interval=${interval}&market=${market}&limit=600`, { signal: request.signal })
      .then((r) => r.json())
      .then((d) => {
        candle.setData(d.candles.map((c) => ({ time: c.time, open: c.open, high: c.high, low: c.low, close: c.close })));
        const byTime = new Map(d.candles.map((c) => [c.time, c]));
        for (const i of IND) {
          lines[i.id].setData(d.candles.filter((c) => c[i.id] > 0).map((c) => ({ time: c.time, value: c[i.id] })));
        }
        vol.setData(d.candles.map((c) => ({
          time: c.time, value: c.qv,
          color: c.close >= c.open ? "rgba(22,230,170,0.38)" : "rgba(255,92,124,0.38)",
        })));
        rsi.setData(d.candles.filter((c) => c.rsi !== null).map((c) => ({ time: c.time, value: c.rsi })));
        stUp.setData(d.candles.map((c) => c.st != null && c.stDir === 1
          ? { time: c.time, value: c.st }
          : { time: c.time }));
        stDn.setData(d.candles.map((c) => c.st != null && c.stDir === -1
          ? { time: c.time, value: c.st }
          : { time: c.time }));
        const flips = [];
        for (let i = 1; i < d.candles.length; i++) {
          const a = d.candles[i - 1], b = d.candles[i];
          if (a.stDir && b.stDir && a.stDir !== b.stDir) {
            flips.push(b.stDir === 1
              ? { time: b.time, position: "belowBar", color: "#16e6aa", shape: "arrowUp", text: "ST▲" }
              : { time: b.time, position: "aboveBar", color: "#ff5c7c", shape: "arrowDown", text: "ST▼" });
          }
        }
        markersRef.current = flips;
        stMarkers.setMarkers(on.st ? flips : []);
        adxL.setData(d.candles.filter((c) => c.adx !== null).map((c) => ({ time: c.time, value: c.adx })));
        pdiL.setData(d.candles.filter((c) => c.pdi !== null).map((c) => ({ time: c.time, value: c.pdi })));
        mdiL.setData(d.candles.filter((c) => c.mdi !== null).map((c) => ({ time: c.time, value: c.mdi })));
        macdH.setData(d.candles.filter((c) => c.macd !== null).map((c) => ({
          time: c.time, value: c.macdHist,
          color: c.macdHist >= 0 ? "rgba(22,230,170,0.38)" : "rgba(255,92,124,0.38)",
        })));
        macdL.setData(d.candles.filter((c) => c.macd !== null).map((c) => ({ time: c.time, value: c.macd })));
        macdS.setData(d.candles.filter((c) => c.macdSig !== null).map((c) => ({ time: c.time, value: c.macdSig })));
        setLast(d.candles[d.candles.length - 1]);
        const saved = loadLS();
        const r = saved && saved.range && saved.range.interval === interval ? saved.range : null;
        const n = d.candles.length;
        if (r && isFinite(r.from) && isFinite(r.to) && r.from < r.to && r.to <= n + 60) {
          try { chart.timeScale().setVisibleLogicalRange({ from: r.from, to: r.to }); }
          catch { chart.timeScale().fitContent(); }
        } else {
          chart.timeScale().fitContent();
        }
        chart.subscribeCrosshairMove((p) => {
          if (!p.time || !byTime.has(p.time)) { setLegend(null); return; }
          setLegend(byTime.get(p.time));
        });
        let saveT = null;
        chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
          if (!range) return;
          clearTimeout(saveT);
          saveT = setTimeout(() => saveLS({ range: { from: range.from, to: range.to, interval } }), 400);
        });
      })
      .catch(() => { if (!request.signal.aborted) setLast(null); });
    return () => {
      request.abort();
      chart.remove();
    };
  }, [layoutLoaded, symbol, interval, market]);

  // persist layout selections
  useEffect(() => {
    if (layoutLoaded) saveLS({ symbol, interval, market, ind: on });
  }, [layoutLoaded, symbol, interval, market, on]);

  // indicator visibility toggles
  useEffect(() => {
    const s = seriesRef.current;
    for (const i of IND) s[i.id]?.applyOptions({ visible: !!on[i.id] });
    s.vol?.applyOptions({ visible: !!on.vol });
    s.rsi?.applyOptions({ visible: !!on.rsi });
    s.stUp?.applyOptions({ visible: !!on.st });
    s.stDn?.applyOptions({ visible: !!on.st });
    s.stMarkers?.setMarkers(on.st ? markersRef.current : []);
    s.adxL?.applyOptions({ visible: !!on.adx });
    s.pdiL?.applyOptions({ visible: !!on.adx });
    s.mdiL?.applyOptions({ visible: !!on.adx });
    s.macdH?.applyOptions({ visible: !!on.macd });
    s.macdL?.applyOptions({ visible: !!on.macd });
    s.macdS?.applyOptions({ visible: !!on.macd });
  }, [on]);

  const loadTrader = useCallback(() => {
    fetch("/api/trader").then((r) => r.json()).then(setTrader).catch(() => {});
  }, []);
  useEffect(() => {
    fetch("/api/universe").then((r) => r.json()).then(setUniverse).catch(() => {});
    loadTrader();
    const t = setInterval(loadTrader, 60_000);
    return () => clearInterval(t);
  }, [loadTrader]);

  useEffect(() => {
    const el = eqRef.current;
    if (!el || !trader || !trader.equityCurve?.length) return;
    const chart = createChart(el, {
      layout: { background: { color: "#090e1a" }, textColor: "#8290a8", fontFamily: "Cascadia Code, Consolas, monospace", attributionLogo: false },
      grid: { vertLines: { color: "rgba(129,154,194,0.08)" }, horzLines: { color: "rgba(129,154,194,0.08)" } },
      autoSize: true,
    });
    const line = chart.addSeries(LineSeries, { color: "#16e6aa", lineWidth: 2 });
    line.setData(trader.equityCurve.map((p) => ({ time: p.time, value: p.equity })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [trader, showTrader]);

  const toggleFs = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().then(() => setFs(true)).catch(() => {});
    } else {
      document.exitFullscreen().then(() => setFs(false)).catch(() => {});
    }
  };

  const st = trader?.state;
  const fmt = (v) => (v == null ? "-" : Number(v).toPrecision(6));
  const cur = legend || last;
  const candleChange = cur?.open ? ((cur.close - cur.open) / cur.open) * 100 : null;
  const candleTone = candleChange == null || candleChange >= 0 ? "tone-up" : "tone-down";
  const candleTime = cur?.time ? `${new Date(cur.time * 1000).toISOString().slice(5, 16).replace("T", " ")} UTC` : "WAITING FOR DATA";
  const marketLabel = market === "um_futures" ? "USDT-M FUTURES" : "BINANCE SPOT";

  const updateSymbolQuery = (value) => {
    const next = value.toUpperCase().replace(/\s/g, "");
    setSymbolQuery(next);
    if (next === symbol || universe.some((u) => u.symbol === next)) setSymbol(next);
  };

  const restoreSymbolQuery = () => {
    if (!universe.some((u) => u.symbol === symbolQuery)) setSymbolQuery(symbol);
  };

  const chip = (id, label, color) => (
    <button
      key={id}
      className={`indicator-chip ${on[id] ? "is-active" : ""}`}
      onClick={() => setOn((o) => ({ ...o, [id]: !o[id] }))}
      style={{ "--indicator-color": color }}
      aria-pressed={!!on[id]}
    >
      <span className="indicator-dot" aria-hidden="true" />
      {label}
    </button>
  );

  return (
    <div className="terminal-shell">
      <header className="command-bar">
        <div className="brand" aria-label="Tread Market Terminal">
          <span className="brand-mark" aria-hidden="true">T</span>
          <span className="brand-copy">
            <strong>TREAD</strong>
            <small>MARKET TERMINAL</small>
          </span>
        </div>

        <div className="control-cluster">
          <label className="instrument-select">
            <span className="control-kicker">INSTRUMENT</span>
            <input
              list="symbol-universe"
              value={symbolQuery}
              onChange={(e) => updateSymbolQuery(e.target.value)}
              onBlur={restoreSymbolQuery}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  restoreSymbolQuery();
                  e.currentTarget.blur();
                }
              }}
              aria-label="ค้นหาเหรียญ"
              autoComplete="off"
              spellCheck="false"
            />
            <datalist id="symbol-universe">
              {(universe.length ? universe : [{ symbol, qv: 0 }]).map((u) => (
                <option key={u.symbol} value={u.symbol} label={u.qv ? `$${u.qv}M` : ""} />
              ))}
            </datalist>
          </label>

          <div className="timeframe-group" role="group" aria-label="Timeframe">
            {INTERVALS.map((iv) => (
              <button
                key={iv}
                className={`timeframe-button ${interval === iv ? "is-active" : ""}`}
                onClick={() => setInterval_(iv)}
                aria-pressed={interval === iv}
              >
                {iv}
              </button>
            ))}
          </div>

          <button
            className="market-button"
            onClick={() => setMarket(market === "um_futures" ? "spot" : "um_futures")}
            aria-label={`ตลาด ${marketLabel}`}
            title="สลับ Spot / Futures"
          >
            {market === "um_futures" ? "FUTURES" : "SPOT"}
          </button>
        </div>

        <div className="command-actions">
          {st && (
            <div className="paper-readout">
              <span>PAPER PORTFOLIO</span>
              <strong>${Number(st.equity).toFixed(2)} · {st.positions.length}/5</strong>
            </div>
          )}
          <button
            className={`action-button ${showTrader ? "is-active" : ""}`}
            onClick={() => setShowTrader((v) => !v)}
            aria-label="เปิด Paper Trader"
            aria-pressed={showTrader}
          >
            <span aria-hidden="true">◇</span> <span className="action-label">PAPER</span>
          </button>
          <button className="action-button" onClick={toggleFs} aria-label={fs ? "ออกจากเต็มจอ" : "เปิดเต็มจอ"}>
            <span aria-hidden="true">{fs ? "⤡" : "⛶"}</span> <span className="action-label">{fs ? "EXIT" : "FOCUS"}</span>
          </button>
        </div>
      </header>

      <section className="indicator-dock" aria-label="Indicators">
        <div className="dock-title">
          <span>LAYERS</span>
          <strong>Indicators</strong>
        </div>
        <div className="indicator-list">
          {IND.map((i) => chip(i.id, i.label, i.color))}
          {chip("vol", "VOL", "#7f8da5")}
          {chip("rsi", "RSI14", "#f6c85f")}
          {chip("st", "SUPER 10×3", "#16e6aa")}
          {chip("adx", "ADX14", "#f59e62")}
          {chip("macd", "MACD", "#6c7cff")}
        </div>
        <div className="data-source" title="แหล่งข้อมูลกราฟ">
          <span className="status-dot" aria-hidden="true" /> CLICKHOUSE
        </div>
      </section>

      <section className="market-overview" aria-label="Market data">
        <div className="asset-summary">
          <div className="asset-name">
            <strong>{symbol}</strong>
            <span>{marketLabel} · {interval.toUpperCase()}</span>
          </div>
          <div className="last-price">
            <strong className={candleTone}>{cur ? fmt(cur.close) : "—"}</strong>
            <span className={candleTone}>
              {candleChange == null ? "SYNCING" : `${interval.toUpperCase()} Δ ${candleChange >= 0 ? "+" : ""}${candleChange.toFixed(2)}%`}
            </span>
          </div>
        </div>

        <div className="metric-scroll">
          {cur ? (
            <>
              <div className="metric-item"><span>OPEN</span><strong>{fmt(cur.open)}</strong></div>
              <div className="metric-item"><span>HIGH</span><strong className="tone-up">{fmt(cur.high)}</strong></div>
              <div className="metric-item"><span>LOW</span><strong className="tone-down">{fmt(cur.low)}</strong></div>
              <div className="metric-item"><span>VOLUME</span><strong>${(cur.qv / 1e6).toFixed(1)}M</strong></div>
              <div className="metric-item">
                <span>RSI14</span>
                <strong className={(cur.rsi ?? 50) > 70 ? "tone-down" : (cur.rsi ?? 50) < 30 ? "tone-up" : ""}>
                  {cur.rsi != null ? cur.rsi.toFixed(1) : "—"}
                </strong>
              </div>
              {IND.filter((i) => on[i.id] && cur[i.id] > 0).map((i) => (
                <div key={i.id} className="metric-item is-indicator">
                  <span>{i.label}</span>
                  <strong style={{ color: i.color }}>{Number(cur[i.id]).toPrecision(6)}</strong>
                </div>
              ))}
              {on.st && cur.st != null && (
                <div className="metric-item is-indicator">
                  <span>SUPER 10×3</span>
                  <strong className={cur.stDir === 1 ? "tone-up" : "tone-down"}>
                    {cur.stDir === 1 ? "▲" : "▼"} {Number(cur.st).toPrecision(6)}
                  </strong>
                </div>
              )}
              {on.adx && cur.adx != null && <div className="metric-item"><span>ADX14</span><strong>{cur.adx.toFixed(1)}</strong></div>}
              {on.macd && cur.macd != null && <div className="metric-item"><span>MACD</span><strong>{cur.macdHist.toFixed(4)}</strong></div>}
              {legend && <span className="cursor-tag">CROSSHAIR ACTIVE</span>}
            </>
          ) : (
            <div className="metric-item is-indicator"><span>DATA STREAM</span><strong>SYNCING CLICKHOUSE…</strong></div>
          )}
        </div>
      </section>

      <main className="chart-stage">
        <div className="chart-context">
          <span className="status-dot" aria-hidden="true" /> {candleTime}
        </div>
        <div ref={chartEl} className="chart-canvas" />
      </main>

      {showTrader && (
        <section className="paper-drawer" aria-label="Paper Trader">
          <div className="paper-ledger">
            <div className="paper-title">
              <span>PAPER TRADER · LRC 4H SHORTS</span>
              <span className="paper-badge">SIMULATION</span>
            </div>
            {st?.positions?.length ? st.positions.map((p, i) => (
              <div key={i} className="paper-row">
                <span className="tone-down">{p.sym}</span> {p.rule} · E {Number(p.entry).toPrecision(5)} · SL {Number(p.stop).toPrecision(5)} · TP {Number(p.tp).toPrecision(5)} · ${Number(p.notional).toFixed(0)}
              </div>
            )) : <div className="paper-empty">ไม่มีตำแหน่งเปิด</div>}
            {trader?.trades?.slice(0, 12).map((t, i) => (
              <div key={`t${i}`} className="paper-row">
                {String(t.close_time).slice(5, 16)} · {t.sym} · {t.side} · {t.reason}{" "}
                <span className={Number(t.pnl) >= 0 ? "tone-up" : "tone-down"}>
                  {Number(t.pnl) >= 0 ? "+" : ""}{Number(t.pnl).toFixed(2)}
                </span>
              </div>
            ))}
          </div>
          <div ref={eqRef} className="equity-chart" />
        </section>
      )}
    </div>
  );
}
