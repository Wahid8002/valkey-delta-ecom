import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  getApiBaseUrl,
  getTelemetry,
  resetSimulation,
  startSimulation,
  stopSimulation,
} from "../api/deltaApi";
import "./delta-dashboard.scss";

const clamp = (v, min, max) => Math.max(min, Math.min(max, v));

const safeNum = (v, fallback = 0) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
};

function formatPct(v) {
  const n = safeNum(v, 0);
  return `${n.toFixed(1)}%`;
}

function pillClassForType(type) {
  switch (type) {
    case "PROCESSED":
      return "delta-pill delta-pill--processed";
    case "BOT_BLOCKED":
      return "delta-pill delta-pill--bot";
    case "RATE_LIMITED":
      return "delta-pill delta-pill--rl";
    case "OOS":
      return "delta-pill delta-pill--oos";
    default:
      return "delta-pill delta-pill--default";
  }
}

function drawDecayChart(canvas, decayLog, initialStock) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const parent = canvas.parentElement;
  const W = Math.max(260, (parent?.clientWidth || 360) - 8);
  const H = 160;

  canvas.width = W * dpr;
  canvas.height = H * dpr;
  canvas.style.width = `${W}px`;
  canvas.style.height = `${H}px`;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // grid
  ctx.strokeStyle = "rgba(30,41,59,0.75)";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = (H / 4) * i;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
    ctx.stroke();
  }

  const pts = Array.isArray(decayLog) ? decayLog.slice(-80) : [];
  if (pts.length < 2) {
    ctx.fillStyle = "rgba(148,163,184,0.55)";
    ctx.font = "12px ui-monospace, SFMono-Regular, Menlo, monospace";
    ctx.textAlign = "center";
    ctx.fillText("Awaiting simulation data…", W / 2, H / 2);
    return;
  }

  const maxStock = Math.max(1, safeNum(initialStock, 100));

  // fill
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0, "rgba(52,211,153,0.22)");
  grad.addColorStop(1, "rgba(52,211,153,0.0)");

  ctx.beginPath();
  pts.forEach((p, i) => {
    const x = (i / (pts.length - 1)) * W;
    const y = H - (safeNum(p.stock, 0) / maxStock) * (H - 16) - 8;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(W, H);
  ctx.lineTo(0, H);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  // line
  ctx.beginPath();
  pts.forEach((p, i) => {
    const x = (i / (pts.length - 1)) * W;
    const y = H - (safeNum(p.stock, 0) / maxStock) * (H - 16) - 8;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#34d399";
  ctx.lineWidth = 2;
  ctx.shadowColor = "rgba(52,211,153,0.55)";
  ctx.shadowBlur = 10;
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function drawDonut(canvas, bots, real) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const size = 168;

  canvas.width = size * dpr;
  canvas.height = size * dpr;
  canvas.style.width = `${size}px`;
  canvas.style.height = `${size}px`;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const cx = size / 2;
  const cy = size / 2;
  const outer = 66;
  const inner = 46;
  const total = safeNum(bots, 0) + safeNum(real, 0);

  ctx.clearRect(0, 0, size, size);
  if (total <= 0) {
    ctx.beginPath();
    ctx.arc(cx, cy, (outer + inner) / 2, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(30,41,59,0.85)";
    ctx.lineWidth = outer - inner;
    ctx.stroke();
    return;
  }

  const start = -Math.PI / 2;
  const botAngle = (safeNum(bots, 0) / total) * Math.PI * 2;

  // bots
  ctx.beginPath();
  ctx.arc(cx, cy, (outer + inner) / 2, start, start + botAngle);
  ctx.strokeStyle = "#f87171";
  ctx.lineWidth = outer - inner;
  ctx.shadowColor = "rgba(248,113,113,0.55)";
  ctx.shadowBlur = 10;
  ctx.stroke();
  ctx.shadowBlur = 0;

  // real
  ctx.beginPath();
  ctx.arc(cx, cy, (outer + inner) / 2, start + botAngle, start + Math.PI * 2);
  ctx.strokeStyle = "#34d399";
  ctx.lineWidth = outer - inner;
  ctx.shadowColor = "rgba(52,211,153,0.45)";
  ctx.shadowBlur = 8;
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function drawBarChart(canvas, bars) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const parent = canvas.parentElement;
  const W = Math.max(260, (parent?.clientWidth || 360) - 8);
  const H = 160;

  canvas.width = W * dpr;
  canvas.height = H * dpr;
  canvas.style.width = `${W}px`;
  canvas.style.height = `${H}px`;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const data = Array.isArray(bars) ? bars.slice(-20) : [];
  if (data.length === 0) return;

  const maxVal = Math.max(
    1,
    ...data.map((d) => safeNum(d.bots, 0) + safeNum(d.real, 0))
  );

  const slot = W / data.length;
  const barW = slot * 0.72;
  const gap = slot - barW;

  data.forEach((d, i) => {
    const x = i * slot + gap / 2;
    const botH = (safeNum(d.bots, 0) / maxVal) * (H - 16);
    const realH = (safeNum(d.real, 0) / maxVal) * (H - 16);

    if (botH > 0) {
      const gBot = ctx.createLinearGradient(0, H - botH, 0, H);
      gBot.addColorStop(0, "#f87171");
      gBot.addColorStop(1, "rgba(248,113,113,0.15)");
      ctx.fillStyle = gBot;
      ctx.fillRect(x, H - botH, barW / 2 - 1, botH);
    }

    if (realH > 0) {
      const gReal = ctx.createLinearGradient(0, H - realH, 0, H);
      gReal.addColorStop(0, "#34d399");
      gReal.addColorStop(1, "rgba(52,211,153,0.14)");
      ctx.fillStyle = gReal;
      ctx.fillRect(x + barW / 2 + 1, H - realH, barW / 2 - 1, realH);
    }
  });
}

const DEFAULT_CONFIG = {
  bot_count: 80,
  real_buyer_count: 20,
  requests_per_second: 15.0,
  initial_stock: 100,
};

export default function DeltaDashboardPage() {
  const [config, setConfig] = useState(DEFAULT_CONFIG);
  const [simRunning, setSimRunning] = useState(false);
  const [statusLabel, setStatusLabel] = useState("SIMULATION IDLE");
  const [telemetry, setTelemetry] = useState({
    stock_remaining: 100,
    bots_blocked: 0,
    real_processed: 0,
    out_of_stock_hits: 0,
    active_rate_locks: 0,
    block_rate_pct: 0.0,
    total_requests: 0,
    stock_decay_log: [],
    event_log: [],
  });
  const [error, setError] = useState("");

  const [barHistory, setBarHistory] = useState([]);
  const prevBotsRef = useRef(0);
  const prevRealRef = useRef(0);
  const knownEventCountRef = useRef(0);
  const pollTimerRef = useRef(null);

  const decayCanvasRef = useRef(null);
  const donutCanvasRef = useRef(null);
  const barCanvasRef = useRef(null);

  const apiBase = useMemo(() => getApiBaseUrl(), []);

  const botPct = useMemo(() => {
    const bots = safeNum(telemetry.bots_blocked, 0);
    const real = safeNum(telemetry.real_processed, 0);
    const total = bots + real;
    if (total <= 0) return 0;
    return Math.round((bots / total) * 100);
  }, [telemetry.bots_blocked, telemetry.real_processed]);

  const stockPct = useMemo(() => {
    const pct =
      (safeNum(telemetry.stock_remaining, 0) / Math.max(1, config.initial_stock)) *
      100;
    return clamp(pct, 0, 100);
  }, [telemetry.stock_remaining, config.initial_stock]);

  const stockBarStyle = useMemo(() => {
    const pct = stockPct;
    const background =
      pct > 50
        ? "linear-gradient(90deg, #34d399, #38bdf8)"
        : pct > 20
          ? "linear-gradient(90deg, #fbbf24, #fb7185)"
          : "linear-gradient(90deg, #f87171, #fb7185)";
    const glow =
      pct > 50 ? "rgba(52,211,153,0.35)" : pct > 20 ? "rgba(251,191,36,0.35)" : "rgba(248,113,113,0.35)";
    return { width: `${pct}%`, background, boxShadow: `0 0 18px ${glow}` };
  }, [stockPct]);

  const pollOnce = async () => {
    try {
      const d = await getTelemetry();

      const next = {
        stock_remaining: safeNum(d.stock_remaining, 0),
        bots_blocked: safeNum(d.bots_blocked, 0),
        real_processed: safeNum(d.real_processed, 0),
        out_of_stock_hits: safeNum(d.out_of_stock_hits, 0),
        active_rate_locks: safeNum(d.active_rate_locks, 0),
        block_rate_pct: safeNum(d.block_rate_pct, 0.0),
        total_requests: safeNum(d.total_requests, 0),
        stock_decay_log: Array.isArray(d.stock_decay_log) ? d.stock_decay_log : [],
        event_log: Array.isArray(d.event_log) ? d.event_log : [],
      };

      // rolling bar history by tick delta (blocked vs processed)
      const deltaBots = next.bots_blocked - prevBotsRef.current;
      const deltaReal = next.real_processed - prevRealRef.current;
      if (deltaBots > 0 || deltaReal > 0) {
        setBarHistory((prev) => {
          const merged = [...prev, { bots: deltaBots, real: deltaReal }];
          return merged.length > 40 ? merged.slice(-40) : merged;
        });
        prevBotsRef.current = next.bots_blocked;
        prevRealRef.current = next.real_processed;
      }

      setTelemetry(next);
      setError("");

      // event stream count tracking
      if (next.event_log.length < knownEventCountRef.current) {
        knownEventCountRef.current = 0;
      }
    } catch (e) {
      setError(e?.message || "Telemetry poll failed");
    }
  };

  useEffect(() => {
    // initial poll + interval
    pollOnce();
    pollTimerRef.current = window.setInterval(pollOnce, 1000);
    return () => {
      if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    drawDecayChart(decayCanvasRef.current, telemetry.stock_decay_log, config.initial_stock);
    drawDonut(donutCanvasRef.current, telemetry.bots_blocked, telemetry.real_processed);
    drawBarChart(barCanvasRef.current, barHistory);
  }, [
    telemetry.stock_decay_log,
    telemetry.bots_blocked,
    telemetry.real_processed,
    config.initial_stock,
    barHistory,
  ]);

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      const el = document.getElementById("delta-clock");
      if (el) el.textContent = `${now.toTimeString().slice(0, 8)} LOCAL`;
    };
    updateClock();
    const t = window.setInterval(updateClock, 1000);
    return () => window.clearInterval(t);
  }, []);

  const handleStart = async () => {
    setError("");
    try {
      const payload = {
        bot_count: safeNum(config.bot_count, DEFAULT_CONFIG.bot_count),
        real_buyer_count: safeNum(config.real_buyer_count, DEFAULT_CONFIG.real_buyer_count),
        requests_per_second: safeNum(config.requests_per_second, DEFAULT_CONFIG.requests_per_second),
        initial_stock: safeNum(config.initial_stock, DEFAULT_CONFIG.initial_stock),
      };
      await startSimulation(payload);
      setSimRunning(true);
      setStatusLabel("SIMULATION LIVE");
      prevBotsRef.current = 0;
      prevRealRef.current = 0;
      knownEventCountRef.current = 0;
      setBarHistory([]);
      await pollOnce();
    } catch (e) {
      setError(e?.message || "Failed to start simulation");
    }
  };

  const handleStop = async () => {
    setError("");
    try {
      await stopSimulation();
      setSimRunning(false);
      setStatusLabel("SIMULATION STOPPED");
      await pollOnce();
    } catch (e) {
      setError(e?.message || "Failed to stop simulation");
    }
  };

  const handleReset = async () => {
    setError("");
    try {
      const payload = {
        bot_count: safeNum(config.bot_count, DEFAULT_CONFIG.bot_count),
        real_buyer_count: safeNum(config.real_buyer_count, DEFAULT_CONFIG.real_buyer_count),
        requests_per_second: safeNum(config.requests_per_second, DEFAULT_CONFIG.requests_per_second),
        initial_stock: safeNum(config.initial_stock, DEFAULT_CONFIG.initial_stock),
      };
      await resetSimulation(payload);
      setSimRunning(false);
      setStatusLabel("SIMULATION IDLE");
      prevBotsRef.current = 0;
      prevRealRef.current = 0;
      knownEventCountRef.current = 0;
      setBarHistory([]);
      await pollOnce();
    } catch (e) {
      setError(e?.message || "Failed to reset simulation");
    }
  };

  return (
    <div className="delta-root">
      <header className="delta-header">
        <div className="delta-container delta-header__inner">
          <div className="delta-title">
            <div className="delta-title__h1">
              PROJECT DELTA <span className="delta-title__sep">//</span> VALKEY INFRASTRUCTURE DECK
            </div>
            <div className="delta-badges">
              <span className="delta-badge delta-badge--t1">Track 1 · Rate Limit</span>
              <span className="delta-badge delta-badge--t2">Track 2 · Atomic Stock</span>
            </div>
          </div>

          <div className="delta-header__meta">
            <div className="delta-status mono">
              <span className={simRunning ? "delta-dot delta-dot--live" : "delta-dot delta-dot--idle"} />
              <span className="delta-status__label">{statusLabel}</span>
            </div>
            <div className="delta-chips mono">
              <span className="delta-chip">
                Stock <span className="delta-chip__value delta-chip__value--ok">{safeNum(telemetry.stock_remaining, 0)}</span>
              </span>
              <span className="delta-chip">
                Block rate{" "}
                <span className="delta-chip__value delta-chip__value--bad">{formatPct(telemetry.block_rate_pct)}</span>
              </span>
            </div>
            <div id="delta-clock" className="delta-clock mono" />
          </div>
        </div>
      </header>

      <main className="delta-container delta-main">
        <section className="delta-card">
          <div className="delta-card__head">
            <div>
              <div className="delta-card__title">Simulation Control Panel</div>
              <div className="delta-card__sub">POST /api/v1/simulation/start · stop · reset</div>
            </div>
            <div className="delta-actions">
              <button className="delta-btn delta-btn--primary" onClick={handleStart} disabled={simRunning}>
                Start simulation
              </button>
              <button className="delta-btn delta-btn--danger" onClick={handleStop} disabled={!simRunning}>
                Stop
              </button>
              <button className="delta-btn delta-btn--ghost" onClick={handleReset}>
                Reset state
              </button>
            </div>
          </div>

          <div className="delta-grid delta-grid--controls">
            <div className="delta-field">
              <div className="delta-field__row">
                <div className="delta-field__label">Bots</div>
                <div className="delta-field__value mono delta-text--bad">{config.bot_count}</div>
              </div>
              <input
                type="range"
                min={10}
                max={300}
                value={config.bot_count}
                onChange={(e) => setConfig((p) => ({ ...p, bot_count: Number(e.target.value) }))}
              />
            </div>

            <div className="delta-field">
              <div className="delta-field__row">
                <div className="delta-field__label">Real buyers</div>
                <div className="delta-field__value mono delta-text--ok">{config.real_buyer_count}</div>
              </div>
              <input
                type="range"
                min={5}
                max={100}
                value={config.real_buyer_count}
                onChange={(e) => setConfig((p) => ({ ...p, real_buyer_count: Number(e.target.value) }))}
              />
            </div>

            <div className="delta-field">
              <div className="delta-field__row">
                <div className="delta-field__label">Target RPS</div>
                <div className="delta-field__value mono delta-text--warn">{config.requests_per_second}</div>
              </div>
              <input
                type="range"
                min={1}
                max={60}
                value={config.requests_per_second}
                onChange={(e) => setConfig((p) => ({ ...p, requests_per_second: Number(e.target.value) }))}
              />
            </div>

            <div className="delta-field">
              <div className="delta-field__row">
                <div className="delta-field__label">Initial stock</div>
                <div className="delta-field__value mono delta-text--info">{config.initial_stock}</div>
              </div>
              <input
                type="range"
                min={10}
                max={500}
                step={10}
                value={config.initial_stock}
                onChange={(e) => setConfig((p) => ({ ...p, initial_stock: Number(e.target.value) }))}
              />
            </div>
          </div>

          {error ? (
            <div className="delta-alert mono" role="alert">
              {error}
            </div>
          ) : (
            <div className="delta-foot mono">
              API base: <span className="delta-foot__value">{apiBase}</span>
            </div>
          )}
        </section>

        <section className="delta-section">
          <div className="delta-section__head">
            <div className="delta-section__title">Analytics</div>
            <div className="delta-section__sub mono">GET /api/v1/telemetry · keys normalized</div>
          </div>

          <div className="delta-grid delta-grid--metrics">
            <div className="delta-card delta-card--metric">
              <div className="delta-metric__label">Remaining stock</div>
              <div className="delta-metric__value delta-text--ok">
                {safeNum(telemetry.stock_remaining, 0)}
              </div>
              <div className="delta-progress">
                <div className="delta-progress__fill" style={stockBarStyle} />
              </div>
              <div className="delta-metric__hint mono">of {config.initial_stock} units</div>
            </div>

            <div className="delta-card delta-card--metric">
              <div className="delta-metric__label">Fraud / bot mitigation</div>
              <div className="delta-metric__value delta-text--bad">
                {safeNum(telemetry.bots_blocked, 0)}
              </div>
              <div className="delta-metric__hint">bots blocked</div>
            </div>

            <div className="delta-card delta-card--metric">
              <div className="delta-metric__label">Mitigation rate</div>
              <div className="delta-metric__value delta-text--warn">
                {formatPct(telemetry.block_rate_pct)}
              </div>
              <div className="delta-metric__hint">of total requests</div>
            </div>

            <div className="delta-card delta-card--metric">
              <div className="delta-metric__label">Live operations</div>
              <div className="delta-metric__value delta-text--ok">
                {safeNum(telemetry.real_processed, 0)}
              </div>
              <div className="delta-metric__hint">real orders processed</div>
            </div>

            <div className="delta-card delta-card--metric">
              <div className="delta-metric__label">Active rate locks</div>
              <div className="delta-metric__value">
                {safeNum(telemetry.active_rate_locks, 0)}
              </div>
              <div className="delta-metric__hint">IPs in saturated window</div>
            </div>
          </div>
        </section>

        <section className="delta-grid delta-grid--charts">
          <div className="delta-card delta-card--chart">
            <div className="delta-card__head delta-card__head--compact">
              <div>
                <div className="delta-card__title">Stock decay curve</div>
                <div className="delta-card__sub mono">telemetry:stock_decay_log</div>
              </div>
              <span className="delta-live mono">LIVE</span>
            </div>
            <div className="delta-canvasWrap">
              <canvas ref={decayCanvasRef} />
            </div>
          </div>

          <div className="delta-card delta-card--chart">
            <div className="delta-card__head delta-card__head--compact">
              <div>
                <div className="delta-card__title">Traffic split</div>
                <div className="delta-card__sub mono">bots vs real</div>
              </div>
            </div>
            <div className="delta-donut">
              <canvas ref={donutCanvasRef} />
              <div className="delta-donut__center">
                <div className="delta-donut__pct">{botPct}%</div>
                <div className="delta-donut__lbl mono">bot traffic</div>
              </div>
            </div>
            <div className="delta-donut__stats">
              <div>
                <div className="delta-mini mono delta-text--bad">BOTS</div>
                <div className="delta-miniVal">{safeNum(telemetry.bots_blocked, 0)}</div>
              </div>
              <div>
                <div className="delta-mini mono delta-text--ok">REAL</div>
                <div className="delta-miniVal">{safeNum(telemetry.real_processed, 0)}</div>
              </div>
            </div>
          </div>

          <div className="delta-card delta-card--chart">
            <div className="delta-card__head delta-card__head--compact">
              <div>
                <div className="delta-card__title">Blocked vs processed</div>
                <div className="delta-card__sub mono">rolling 20-tick histogram</div>
              </div>
            </div>
            <div className="delta-canvasWrap">
              <canvas ref={barCanvasRef} />
            </div>
          </div>
        </section>

        <section className="delta-grid delta-grid--bottom">
          <div className="delta-card delta-card--audit">
            <div className="delta-card__head delta-card__head--compact">
              <div>
                <div className="delta-card__title">Live event audit stream</div>
                <div className="delta-card__sub mono">telemetry:event_log (last 50)</div>
              </div>
              <div className="delta-auditMeta mono">
                <span className="delta-kv">
                  total <span className="delta-kv__v">{safeNum(telemetry.total_requests, 0)}</span>
                </span>
                <span className="delta-kv">
                  oos <span className="delta-kv__v">{safeNum(telemetry.out_of_stock_hits, 0)}</span>
                </span>
              </div>
            </div>

            <div className="delta-audit">
              <div className="delta-audit__head mono">
                <span>TIME</span>
                <span>VERDICT</span>
                <span>ACTOR</span>
                <span>DETAIL</span>
              </div>
              <div className="delta-audit__body mono" id="delta-audit-body">
                {(telemetry.event_log || []).map((ev, idx) => {
                  const ts = new Date(ev.ts).toTimeString().slice(0, 8);
                  return (
                    <div className="delta-audit__row" key={`${ev.ts}-${idx}`}>
                      <span className="delta-audit__ts">{ts}</span>
                      <span className={pillClassForType(ev.type)}>[{ev.type}]</span>
                      <span className="delta-audit__actor" title={ev.actor}>
                        {ev.actor}
                      </span>
                      <span className="delta-audit__detail" title={ev.detail}>
                        {ev.detail}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="delta-card delta-card--side">
            <div className="delta-card__title">Keyspace map</div>
            <div className="delta-card__sub mono">data types aligned to `valkey_client.py`</div>
            <div className="delta-keyspace mono">
              <div className="delta-key">
                <span className="delta-key__k delta-text--info">inventory:stock</span>
                <span className="delta-key__t">HASH · HINCRBY</span>
              </div>
              <div className="delta-key">
                <span className="delta-key__k delta-text--warn">rate_limit:&#123;ip&#125;</span>
                <span className="delta-key__t">ZSET · ZADD/ZCARD</span>
              </div>
              <div className="delta-key">
                <span className="delta-key__k delta-text--ok">telemetry:events</span>
                <span className="delta-key__t">LIST · RPUSH/LTRIM</span>
              </div>
              <div className="delta-key">
                <span className="delta-key__k delta-text--bad">telemetry:stock_decay_log</span>
                <span className="delta-key__t">LIST · time series</span>
              </div>
            </div>
            <div className="delta-divider" />
            <div className="delta-note mono">
              This page is a thin client: it only calls FastAPI routes and renders telemetry snapshots safely (no undefined crashes).
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

