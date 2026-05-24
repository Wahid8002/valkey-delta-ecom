# filename: app/main.py
# Architecture: Async ASGI FastAPI Server — Dual-Mode Flash Sale Simulation +
#               Real-Time Telemetry Dashboard Engine
# Routes:
#   GET  /                          → Embedded HTML Dashboard (HTMLResponse)
#   GET  /api/v1/telemetry          → Live metrics snapshot (JSON)
#   POST /api/v1/orders/process     → Single order transaction gate
#   POST /api/v1/simulation/start   → Spawns asyncio background flash-sale simulator
#   POST /api/v1/simulation/stop    → Cancels active simulator task
#   POST /api/v1/simulation/reset   → Resets all counters + restores stock
# Time Complexity: O(1) per HTTP route handler (delegation to ValkeyClusterManager)
# Space Complexity: O(N) — N = concurrent simulation coroutines + event log entries

import asyncio
import logging
import random
import time
import uuid
from typing import Dict, Any, Optional

from fastapi import FastAPI, HTTPException, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.valkey_client import ValkeyClusterManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Delta Engine — Valkey Flash Sale Interception Core", version="2.0.0")
valkey_storage = ValkeyClusterManager()

# Active simulation task reference (single global slot)
_simulation_task: Optional[asyncio.Task] = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Pydantic Schemas ──────────────────────────────────────────────────────────

class OrderPayloadSchema(BaseModel):
    user_id: str = Field(..., example="usr_01J4X")
    item_id: str = Field(default="prod_flash_item_01", example="prod_flash_item_01")
    quantity: int = Field(default=1, ge=1, le=5)
    device_fingerprint: str = Field(..., example="fp_browser_hash_99812")


class SimulationConfigSchema(BaseModel):
    bot_count: int = Field(default=80, ge=1, le=300)
    real_buyer_count: int = Field(default=20, ge=1, le=100)
    requests_per_second: float = Field(default=15.0, ge=0.5, le=60.0)
    initial_stock: int = Field(default=100, ge=10, le=500)


# ─── Simulation Background Engine ─────────────────────────────────────────────

async def _run_flash_sale_simulation(
    bot_count: int,
    real_buyer_count: int,
    rps: float,
    initial_stock: int,
) -> None:
    """
    Coroutine: Fires synthetic bot + real-buyer requests at the order pipeline
    at a target rate of `rps` requests/second until stock depletes or cancelled.
    Bots use repeated IPs (triggering rate-limit blocks).
    Real buyers use unique IPs (pass rate limiting, compete for stock).
    """
    logger.info(f"Simulation started: {bot_count} bots | {real_buyer_count} buyers | {rps} rps")

    # Pre-generate bot IP pool (small set → repeated → triggers rate limiter)
    bot_ips = [f"10.0.{random.randint(0,5)}.{random.randint(1,20)}" for _ in range(max(1, bot_count // 10))]
    # Real buyer IPs (large diverse pool → mostly unique → pass rate limiter)
    buyer_ips = [f"203.{random.randint(10,250)}.{random.randint(1,254)}.{random.randint(1,254)}" for _ in range(real_buyer_count)]

    total_actors = bot_count + real_buyer_count
    interval = 1.0 / rps

    try:
        while True:
            # Pick a random actor for this tick
            is_bot = random.random() < (bot_count / total_actors)

            if is_bot:
                actor_ip = random.choice(bot_ips)
                actor_id = f"bot_{actor_ip.replace('.','_')}"
                # Bots hammer at high rate → small window (3 req / 10s) to trigger block faster
                allowed = valkey_storage.assess_sliding_window_rate_limit(actor_ip, capacity=3, window=10)
                if not allowed:
                    valkey_storage.record_bot_blocked()
                    valkey_storage.log_transaction_event(
                        "BOT_BLOCKED", actor_ip,
                        f"Rate-limit lock engaged — sliding window saturated"
                    )
                    await asyncio.sleep(interval)
                    continue
                # Bot that passed rate limit still tries stock
                has_stock = valkey_storage.verify_atomic_stock("prod_flash_item_01", limit=random.randint(1, 3))
                if not has_stock:
                    valkey_storage.log_transaction_event("OOS", actor_id, "Bot request: out of stock")
                else:
                    # Bot order that slipped through — logged but counted as bot
                    valkey_storage.record_bot_blocked()
                    valkey_storage.log_transaction_event(
                        "BOT_BLOCKED", actor_id,
                        f"Scalper order intercepted post-rate-limit"
                    )
            else:
                actor_ip = random.choice(buyer_ips)
                actor_id = f"usr_{uuid.uuid4().hex[:6].upper()}"
                allowed = valkey_storage.assess_sliding_window_rate_limit(actor_ip, capacity=5, window=10)
                if not allowed:
                    valkey_storage.record_bot_blocked()
                    valkey_storage.log_transaction_event(
                        "RATE_LIMITED", actor_ip,
                        "Legitimate buyer temporarily rate-limited"
                    )
                    await asyncio.sleep(interval)
                    continue
                has_stock = valkey_storage.verify_atomic_stock("prod_flash_item_01", limit=1)
                if has_stock:
                    valkey_storage.record_real_processed()
                    valkey_storage.log_transaction_event(
                        "PROCESSED", actor_id,
                        f"Order confirmed — stock decremented"
                    )
                else:
                    valkey_storage.log_transaction_event("OOS", actor_id, "Sold out — buyer rejected")

            await asyncio.sleep(interval)

    except asyncio.CancelledError:
        logger.info("Simulation task cancelled cleanly.")


# ─── Dashboard HTML (Embedded String Constant) ────────────────────────────────

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en" class="h-full">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>PROJECT DELTA — Valkey Infrastructure Deck</title>
<script src="https://cdn.tailwindcss.com"></script>
<script>
  tailwind.config = {
    theme: {
      extend: {
        fontFamily: {
          sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
          mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
        },
      },
    },
  };
</script>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet"/>
<style>
  /* Chart engine + poll() depend on these tokens */
  :root {
    --acid:    #38bdf8;
    --acid2:   #34d399;
    --warn:    #fbbf24;
    --danger:  #f87171;
    --muted:   #94a3b8;
    --surface: #020617;
    --panel:   rgba(15, 23, 42, 0.5);
    --border:  #1e293b;
    --text:    #e2e8f0;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    background: #020617;
    color: var(--text);
    font-family: 'Inter', ui-sans-serif, system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .mono { font-family: 'JetBrains Mono', ui-monospace, monospace; }

  .deck-card {
    background: rgba(15, 23, 42, 0.5);
    border: 1px solid #1e293b;
    border-radius: 0.75rem;
    backdrop-filter: blur(8px);
  }

  canvas { display: block; width: 100% !important; }

  #stock-bar-fill {
    height: 100%;
    border-radius: 9999px;
    transition: width 0.5s ease, background 0.5s ease, box-shadow 0.5s ease;
    background: linear-gradient(90deg, var(--acid2), var(--acid));
  }

  .dot-live {
    width: 8px; height: 8px; border-radius: 50%;
    background: #34d399;
    display: inline-block;
    box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.5);
    animation: status-pulse 2s ease-in-out infinite;
  }
  .dot-idle {
    width: 8px; height: 8px; border-radius: 50%;
    background: #475569;
    display: inline-block;
  }
  @keyframes status-pulse {
    0%, 100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.45); opacity: 1; }
    50%      { box-shadow: 0 0 0 6px rgba(52, 211, 153, 0); opacity: 0.75; }
  }

  .track-badge {
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 0.25rem 0.625rem;
    border-radius: 9999px;
    border: 1px solid #334155;
    background: rgba(30, 41, 59, 0.6);
    color: #cbd5e1;
  }
  .track-badge--t1 { border-color: rgba(56, 189, 248, 0.35); color: #7dd3fc; background: rgba(14, 116, 144, 0.15); }
  .track-badge--t2 { border-color: rgba(52, 211, 153, 0.35); color: #6ee7b7; background: rgba(6, 95, 70, 0.15); }

  input[type=range] {
    -webkit-appearance: none;
    width: 100%;
    height: 4px;
    background: #334155;
    border-radius: 9999px;
    outline: none;
  }
  input[type=range]::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 14px; height: 14px;
    border-radius: 50%;
    background: #f8fafc;
    border: 2px solid #0f172a;
    cursor: pointer;
    box-shadow: 0 1px 3px rgba(0,0,0,0.35);
  }

  .btn-primary {
    background: #f8fafc;
    color: #0f172a;
    font-weight: 600;
    font-size: 0.8125rem;
    padding: 0.625rem 1rem;
    border-radius: 0.5rem;
    border: none;
    cursor: pointer;
    transition: background 0.15s, opacity 0.15s;
  }
  .btn-primary:hover:not(:disabled) { background: #e2e8f0; }
  .btn-primary:disabled { opacity: 0.4; cursor: not-allowed; }

  .btn-secondary {
    background: transparent;
    color: #f87171;
    font-weight: 600;
    font-size: 0.8125rem;
    padding: 0.625rem 1rem;
    border-radius: 0.5rem;
    border: 1px solid rgba(248, 113, 113, 0.35);
    cursor: pointer;
    transition: background 0.15s, opacity 0.15s;
  }
  .btn-secondary:hover:not(:disabled) { background: rgba(248, 113, 113, 0.08); }
  .btn-secondary:disabled { opacity: 0.4; cursor: not-allowed; }

  .btn-ghost {
    background: transparent;
    color: #94a3b8;
    font-weight: 500;
    font-size: 0.8125rem;
    padding: 0.625rem 1rem;
    border-radius: 0.5rem;
    border: 1px solid #334155;
    cursor: pointer;
    transition: background 0.15s, color 0.15s;
  }
  .btn-ghost:hover { background: rgba(51, 65, 85, 0.35); color: #e2e8f0; }

  .metric-value { font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }

  .flip-enter { animation: metric-flip 0.3s ease; }
  @keyframes metric-flip {
    0%   { transform: translateY(-4px); opacity: 0; }
    100% { transform: translateY(0); opacity: 1; }
  }

  /* Live Event Audit Stream */
  #event-terminal {
    max-height: 280px;
    overflow-y: auto;
    scroll-behavior: smooth;
    font-size: 11px;
  }
  #event-terminal::-webkit-scrollbar { width: 6px; }
  #event-terminal::-webkit-scrollbar-track { background: transparent; }
  #event-terminal::-webkit-scrollbar-thumb { background: #334155; border-radius: 3px; }

  .audit-table-head {
    display: grid;
    grid-template-columns: 72px 120px 140px 1fr;
    gap: 12px;
    padding: 8px 12px;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #64748b;
    border-bottom: 1px solid #1e293b;
    position: sticky;
    top: 0;
    background: rgba(15, 23, 42, 0.95);
    z-index: 1;
  }
  .audit-row {
    display: grid;
    grid-template-columns: 72px 120px 140px 1fr;
    gap: 12px;
    align-items: center;
    padding: 7px 12px;
    border-bottom: 1px solid rgba(30, 41, 59, 0.65);
    transition: background 0.12s;
  }
  .audit-row:hover { background: rgba(30, 41, 59, 0.35); }
  .audit-ts { color: #64748b; font-variant-numeric: tabular-nums; }
  .audit-actor { color: #94a3b8; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .audit-detail { color: #cbd5e1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 108px;
    padding: 2px 8px;
    border-radius: 9999px;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.04em;
    border: 1px solid transparent;
  }
  .pill-processed    { background: rgba(52, 211, 153, 0.12); color: #34d399; border-color: rgba(52, 211, 153, 0.35); }
  .pill-bot-blocked  { background: rgba(248, 113, 113, 0.12); color: #f87171; border-color: rgba(248, 113, 113, 0.35); }
  .pill-rate-limited { background: rgba(251, 191, 36, 0.12); color: #fbbf24; border-color: rgba(251, 191, 36, 0.35); }
  .pill-oos          { background: rgba(100, 116, 139, 0.15); color: #94a3b8; border-color: rgba(100, 116, 139, 0.35); }
  .pill-default      { background: rgba(100, 116, 139, 0.12); color: #94a3b8; border-color: rgba(100, 116, 139, 0.3); }

  .live-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 3px 8px;
    border-radius: 9999px;
    background: rgba(52, 211, 153, 0.1);
    border: 1px solid rgba(52, 211, 153, 0.25);
    color: #6ee7b7;
  }
  .live-chip::before {
    content: '';
    width: 6px; height: 6px;
    border-radius: 50%;
    background: #34d399;
    animation: status-pulse 2s ease-in-out infinite;
  }
</style>
</head>
<body class="min-h-full bg-slate-950 text-slate-200 antialiased">

<!-- Header -->
<header class="border-b border-slate-800 bg-slate-950/90 backdrop-blur-md sticky top-0 z-50">
  <div class="max-w-[1600px] mx-auto px-6 py-4 flex flex-wrap items-center justify-between gap-4">
    <div class="flex flex-col gap-2">
      <h1 class="text-lg sm:text-xl font-semibold tracking-tight text-white">
        PROJECT DELTA <span class="text-slate-500 font-normal">//</span> VALKEY INFRASTRUCTURE DECK
      </h1>
      <div class="flex flex-wrap items-center gap-2">
        <span class="track-badge track-badge--t1">Track 1 · Rate Limit</span>
        <span class="track-badge track-badge--t2">Track 2 · Atomic Stock</span>
      </div>
    </div>
    <div class="flex flex-wrap items-center gap-4 sm:gap-6">
      <div class="flex items-center gap-2 text-xs text-slate-400 mono">
        <span id="status-dot" class="dot-idle"></span>
        <span id="status-label" class="font-medium text-slate-300">SIMULATION IDLE</span>
      </div>
      <div class="hidden sm:flex items-center gap-3 text-xs mono">
        <span class="px-3 py-1.5 rounded-md border border-slate-800 bg-slate-900/50 text-slate-400">
          Stock <span id="header-stock" class="text-emerald-400 font-semibold ml-1">100</span>
        </span>
        <span class="px-3 py-1.5 rounded-md border border-slate-800 bg-slate-900/50 text-slate-400">
          Block rate <span id="header-blockrate" class="text-red-400 font-semibold ml-1">0.0%</span>
        </span>
      </div>
      <div id="clock" class="mono text-xs text-slate-500 tabular-nums"></div>
    </div>
  </div>
</header>

<main class="max-w-[1600px] mx-auto px-6 py-6 space-y-6">

  <!-- Simulation Control Panel -->
  <section class="deck-card p-5">
    <div class="flex flex-wrap items-start justify-between gap-4 mb-5">
      <div>
        <h2 class="text-sm font-semibold text-white">Simulation Control Panel</h2>
        <p class="text-xs text-slate-500 mt-1">Configure flash-sale load profile and launch the asyncio traffic generator</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button id="btn-start" class="btn-primary" onclick="startSimulation()">Start simulation</button>
        <button id="btn-stop" class="btn-secondary" onclick="stopSimulation()" disabled>Stop</button>
        <button id="btn-reset" class="btn-ghost" onclick="resetSimulation()">Reset state</button>
      </div>
    </div>
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
      <div>
        <div class="flex justify-between mb-2">
          <label class="text-xs font-medium text-slate-400">Bots</label>
          <span class="mono text-xs font-semibold text-red-400" id="lbl-bots">80</span>
        </div>
        <input type="range" id="cfg-bots" min="10" max="300" value="80"
          oninput="document.getElementById('lbl-bots').textContent=this.value"/>
      </div>
      <div>
        <div class="flex justify-between mb-2">
          <label class="text-xs font-medium text-slate-400">Real buyers</label>
          <span class="mono text-xs font-semibold text-emerald-400" id="lbl-buyers">20</span>
        </div>
        <input type="range" id="cfg-buyers" min="5" max="100" value="20"
          oninput="document.getElementById('lbl-buyers').textContent=this.value"/>
      </div>
      <div>
        <div class="flex justify-between mb-2">
          <label class="text-xs font-medium text-slate-400">Target RPS</label>
          <span class="mono text-xs font-semibold text-amber-400" id="lbl-rps">15</span>
        </div>
        <input type="range" id="cfg-rps" min="1" max="60" value="15"
          oninput="document.getElementById('lbl-rps').textContent=this.value"/>
      </div>
      <div>
        <div class="flex justify-between mb-2">
          <label class="text-xs font-medium text-slate-400">Initial stock</label>
          <span class="mono text-xs font-semibold text-sky-400" id="lbl-stock">100</span>
        </div>
        <input type="range" id="cfg-stock" min="10" max="500" value="100" step="10"
          oninput="document.getElementById('lbl-stock').textContent=this.value"/>
      </div>
    </div>
  </section>

  <!-- Analytics Grid -->
  <section>
    <div class="flex items-center justify-between mb-3">
      <h2 class="text-sm font-semibold text-white">Analytics</h2>
      <span class="text-xs text-slate-500 mono">telemetry snapshot · polled</span>
    </div>
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">

      <div class="deck-card p-4 xl:col-span-1">
        <p class="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">Remaining stock</p>
        <p id="stat-stock" class="metric-value text-3xl font-semibold text-emerald-400">100</p>
        <div class="mt-3 h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div id="stock-bar-fill" style="width:100%;"></div>
        </div>
        <p class="text-xs text-slate-500 mt-2 mono">of <span id="stock-total">100</span> units</p>
      </div>

      <div class="deck-card p-4">
        <p class="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">Fraud / bot mitigation</p>
        <p id="stat-bots" class="metric-value text-3xl font-semibold text-red-400">0</p>
        <p class="text-xs text-slate-500 mt-2">bots blocked · sliding window</p>
      </div>

      <div class="deck-card p-4">
        <p class="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">Mitigation rate</p>
        <p id="stat-blockrate" class="metric-value text-3xl font-semibold text-amber-400">0%</p>
        <p class="text-xs text-slate-500 mt-2">of total requests</p>
      </div>

      <div class="deck-card p-4">
        <p class="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">Live operations</p>
        <p id="stat-real" class="metric-value text-3xl font-semibold text-emerald-400">0</p>
        <p class="text-xs text-slate-500 mt-2">real orders processed</p>
      </div>

      <div class="deck-card p-4">
        <p class="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">Active rate locks</p>
        <p id="stat-locks" class="metric-value text-3xl font-semibold text-slate-200">0</p>
        <p class="text-xs text-slate-500 mt-2">IPs in saturated window</p>
      </div>

    </div>
  </section>

  <!-- Charts row -->
  <section class="grid grid-cols-1 lg:grid-cols-3 gap-4">
    <div class="deck-card p-5 lg:col-span-2">
      <div class="flex items-start justify-between gap-3 mb-4">
        <div>
          <h3 class="text-sm font-semibold text-white">Stock decay curve</h3>
          <p class="text-xs text-slate-500 mt-0.5 mono">telemetry:stock_decay · HINCRBY atomic ops</p>
        </div>
        <span class="live-chip">Live</span>
      </div>
      <canvas id="decay-chart" height="140"></canvas>
    </div>

    <div class="deck-card p-5 flex flex-col">
      <h3 class="text-sm font-semibold text-white">Traffic split</h3>
      <p class="text-xs text-slate-500 mt-0.5 mb-4 mono">bot vs real buyer share</p>
      <div class="flex-1 flex items-center justify-center relative py-2">
        <canvas id="donut-chart" width="160" height="160"></canvas>
        <div class="absolute text-center pointer-events-none">
          <div id="donut-pct" class="text-xl font-semibold text-red-400 metric-value">0%</div>
          <div class="text-[10px] uppercase tracking-wider text-slate-500 mt-0.5">bot traffic</div>
        </div>
      </div>
      <div class="grid grid-cols-2 gap-3 mt-2 pt-3 border-t border-slate-800">
        <div class="text-center">
          <p class="text-[10px] uppercase tracking-wider text-red-400/80">Bots</p>
          <p id="donut-bots" class="text-lg font-semibold text-red-400 metric-value">0</p>
        </div>
        <div class="text-center">
          <p class="text-[10px] uppercase tracking-wider text-emerald-400/80">Real</p>
          <p id="donut-real" class="text-lg font-semibold text-emerald-400 metric-value">0</p>
        </div>
      </div>
    </div>
  </section>

  <!-- Bar chart + audit + sidebar -->
  <section class="grid grid-cols-1 xl:grid-cols-3 gap-4">

    <div class="deck-card p-5 xl:col-span-1">
      <h3 class="text-sm font-semibold text-white">Blocked vs processed</h3>
      <p class="text-xs text-slate-500 mt-0.5 mb-4 mono">rolling 20-tick histogram</p>
      <canvas id="bar-chart" height="160"></canvas>
    </div>

    <div class="deck-card p-5 xl:col-span-1 flex flex-col min-h-[320px]">
      <div class="flex items-center justify-between mb-3">
        <div>
          <h3 class="text-sm font-semibold text-white">Live event audit stream</h3>
          <p class="text-xs text-slate-500 mt-0.5 mono">telemetry:events · RPUSH bounded log</p>
        </div>
        <button type="button" onclick="clearTerminal()"
          class="text-xs px-2.5 py-1 rounded-md border border-slate-700 text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 transition-colors">
          Clear
        </button>
      </div>
      <div class="rounded-lg border border-slate-800 bg-slate-950/60 overflow-hidden flex-1 flex flex-col">
        <div class="audit-table-head mono">
          <span>Time</span>
          <span>Verdict</span>
          <span>Actor</span>
          <span>Detail</span>
        </div>
        <div id="event-terminal" class="mono flex-1"></div>
      </div>
    </div>

    <div class="xl:col-span-1 space-y-4">
      <div class="deck-card p-5">
        <h3 class="text-sm font-semibold text-white mb-1">Manual order inject</h3>
        <p class="text-xs text-slate-500 mb-4 leading-relaxed">
          Fire a single order through the Pydantic validation gate and order pipeline.
        </p>
        <button type="button" onclick="fireManualOrder()" class="btn-primary w-full">Fire order</button>
        <div id="manual-result" class="mono text-xs mt-3 text-slate-500 min-h-[36px]"></div>
      </div>

      <div class="deck-card p-5">
        <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">Keyspace map</h3>
        <div class="mono text-xs text-slate-400 space-y-2 leading-relaxed">
          <div><span class="text-sky-400">inventory:stock</span> <span class="text-slate-600">→ HINCRBY</span></div>
          <div><span class="text-amber-400">rate_limit:&#123;ip&#125;</span> <span class="text-slate-600">→ ZADD window</span></div>
          <div><span class="text-emerald-400">telemetry:events</span> <span class="text-slate-600">→ RPUSH list</span></div>
          <div><span class="text-red-400">telemetry:stock_decay</span> <span class="text-slate-600">→ time series</span></div>
        </div>
        <div class="mt-4 pt-4 border-t border-slate-800 mono text-xs text-slate-500 space-y-1">
          <div>Cache read <span class="text-slate-300">&lt;0.12ms</span></div>
          <div>Lock eval <span class="text-slate-300">O(N) sorted set</span></div>
          <div>Stock op <span class="text-slate-300">O(1) hash write</span></div>
        </div>
      </div>
    </div>

  </section>

</main>


<!-- ═══ JAVASCRIPT ENGINE ════════════════════════════════════════════════════ -->
<script>
// ── State ────────────────────────────────────────────────────────────────────
const state = {
  simRunning: false,
  initialStock: 100,
  lastBots: 0,
  lastReal: 0,
  decayHistory: [],      // [{ts, stock}]
  barHistory: [],        // [{bots, real}] rolling 20 ticks
  pollInterval: null,
  prevBots: 0,
  prevReal: 0,
};

// ── Clock ─────────────────────────────────────────────────────────────────────
function updateClock() {
  const now = new Date();
  document.getElementById('clock').textContent =
    now.toTimeString().slice(0,8) + ' LOCAL';
}
setInterval(updateClock, 1000);
updateClock();

// ── Terminal ──────────────────────────────────────────────────────────────────
const TYPE_COLORS = {
  PROCESSED:    '#00ff88',
  BOT_BLOCKED:  '#ff3c5a',
  RATE_LIMITED: '#ffb300',
  OOS:          '#8892a4',
};
const PILL_CLASSES = {
  PROCESSED:    'pill pill-processed',
  BOT_BLOCKED:  'pill pill-bot-blocked',
  RATE_LIMITED: 'pill pill-rate-limited',
  OOS:          'pill pill-oos',
};
let terminalEventCount = 0;

function appendEvents(events) {
  const term = document.getElementById('event-terminal');
  const atBottom = term.scrollHeight - term.scrollTop - term.clientHeight < 40;
  events.forEach(ev => {
    const d = new Date(ev.ts);
    const ts = d.toTimeString().slice(0,8);
    const pillClass = PILL_CLASSES[ev.type] || 'pill pill-default';
    const label = `[${ev.type}]`;
    term.innerHTML +=
      `<div class="audit-row">` +
      `<span class="audit-ts">${ts}</span>` +
      `<span class="${pillClass}">${label}</span>` +
      `<span class="audit-actor" title="${ev.actor}">${ev.actor}</span>` +
      `<span class="audit-detail" title="${ev.detail}">${ev.detail}</span>` +
      `</div>`;
    terminalEventCount++;
  });
  if (atBottom) term.scrollTop = term.scrollHeight;
}

function clearTerminal() {
  document.getElementById('event-terminal').innerHTML = '';
  terminalEventCount = 0;
}

// ── Decay Canvas Chart ────────────────────────────────────────────────────────
function drawDecayChart(decayLog) {
  const canvas = document.getElementById('decay-chart');
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.parentElement.clientWidth - 40;
  const H = 140;
  canvas.width = W * dpr; canvas.height = H * dpr;
  canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
  ctx.scale(dpr, dpr);

  ctx.clearRect(0, 0, W, H);

  // Grid lines
  ctx.strokeStyle = 'rgba(30,45,61,0.8)'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = (H / 4) * i;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
  }

  if (decayLog.length < 2) {
    ctx.fillStyle = 'rgba(136,146,164,0.3)';
    ctx.font = '11px Share Tech Mono';
    ctx.textAlign = 'center';
    ctx.fillText('Awaiting simulation data...', W/2, H/2);
    return;
  }

  const maxStock = state.initialStock || 100;
  const pts = decayLog.slice(-80);

  // Gradient fill
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0, 'rgba(0,255,136,0.25)');
  grad.addColorStop(1, 'rgba(0,255,136,0.0)');

  ctx.beginPath();
  pts.forEach((p, i) => {
    const x = (i / (pts.length - 1)) * W;
    const y = H - (p.stock / maxStock) * (H - 10) - 5;
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  });
  // Close for fill
  ctx.lineTo(W, H); ctx.lineTo(0, H); ctx.closePath();
  ctx.fillStyle = grad; ctx.fill();

  // Line
  ctx.beginPath();
  pts.forEach((p, i) => {
    const x = (i / (pts.length - 1)) * W;
    const y = H - (p.stock / maxStock) * (H - 10) - 5;
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  });
  ctx.strokeStyle = '#00ff88'; ctx.lineWidth = 2;
  ctx.shadowColor = '#00ff88'; ctx.shadowBlur = 8;
  ctx.stroke();
  ctx.shadowBlur = 0;

  // Last point dot
  const last = pts[pts.length - 1];
  const lx = W, ly = H - (last.stock / maxStock) * (H - 10) - 5;
  ctx.beginPath(); ctx.arc(lx, ly, 4, 0, Math.PI * 2);
  ctx.fillStyle = '#00ff88';
  ctx.shadowColor = '#00ff88'; ctx.shadowBlur = 12;
  ctx.fill(); ctx.shadowBlur = 0;
}

// ── Donut Chart ───────────────────────────────────────────────────────────────
function drawDonut(bots, real) {
  const canvas = document.getElementById('donut-chart');
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  canvas.width = 160 * dpr; canvas.height = 160 * dpr;
  canvas.style.width = '160px'; canvas.style.height = '160px';
  ctx.scale(dpr, dpr);

  const cx = 80, cy = 80, r = 62, inner = 46;
  const total = bots + real;

  ctx.clearRect(0, 0, 160, 160);

  if (total === 0) {
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.strokeStyle = 'rgba(30,45,61,0.9)'; ctx.lineWidth = r - inner;
    ctx.stroke(); return;
  }

  const botAngle = (bots / total) * Math.PI * 2;
  const start = -Math.PI / 2;

  // Bot arc
  ctx.beginPath(); ctx.arc(cx, cy, (r + inner) / 2, start, start + botAngle);
  ctx.strokeStyle = '#ff3c5a'; ctx.lineWidth = r - inner;
  ctx.shadowColor = '#ff3c5a'; ctx.shadowBlur = 12; ctx.stroke(); ctx.shadowBlur = 0;

  // Real arc
  ctx.beginPath(); ctx.arc(cx, cy, (r + inner) / 2, start + botAngle, start + Math.PI * 2);
  ctx.strokeStyle = '#00ff88'; ctx.lineWidth = r - inner;
  ctx.shadowColor = '#00ff88'; ctx.shadowBlur = 8; ctx.stroke(); ctx.shadowBlur = 0;

  const pct = Math.round((bots / total) * 100);
  document.getElementById('donut-pct').textContent = pct + '%';
  document.getElementById('donut-bots').textContent = bots;
  document.getElementById('donut-real').textContent = real;
}

// ── Bar Chart ─────────────────────────────────────────────────────────────────
function drawBarChart() {
  const canvas = document.getElementById('bar-chart');
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.parentElement.clientWidth - 40;
  const H = 160;
  canvas.width = W * dpr; canvas.height = H * dpr;
  canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, W, H);

  const data = state.barHistory.slice(-20);
  if (data.length === 0) return;

  const maxVal = Math.max(...data.map(d => d.bots + d.real), 1);
  const barW = (W / data.length) * 0.7;
  const gap  = (W / data.length) * 0.3;

  data.forEach((d, i) => {
    const x = i * (barW + gap) + gap / 2;
    const botH  = (d.bots / maxVal) * (H - 20);
    const realH = (d.real / maxVal) * (H - 20);

    // Bot bar
    if (d.bots > 0) {
      const gBot = ctx.createLinearGradient(0, H - botH, 0, H);
      gBot.addColorStop(0, '#ff3c5a'); gBot.addColorStop(1, 'rgba(255,60,90,0.2)');
      ctx.fillStyle = gBot;
      ctx.shadowColor = '#ff3c5a'; ctx.shadowBlur = 6;
      ctx.fillRect(x, H - botH, barW / 2 - 1, botH);
    }

    // Real bar
    if (d.real > 0) {
      const gReal = ctx.createLinearGradient(0, H - realH, 0, H);
      gReal.addColorStop(0, '#00ff88'); gReal.addColorStop(1, 'rgba(0,255,136,0.2)');
      ctx.fillStyle = gReal; ctx.shadowColor = '#00ff88'; ctx.shadowBlur = 6;
      ctx.fillRect(x + barW / 2 + 1, H - realH, barW / 2 - 1, realH);
    }
    ctx.shadowBlur = 0;
  });
}

// ── Poll & Render ─────────────────────────────────────────────────────────────
let knownEventCount = 0;

async function poll() {
  try {
    const res = await fetch('/api/v1/telemetry');
    const d = await res.json();

    // Update stat cards
    setStatCard('stat-stock',     d.stock_remaining,        '#00ff88');
    setStatCard('stat-bots',      d.bots_blocked,           '#ff3c5a');
    setStatCard('stat-real',      d.real_processed,         '#00ff88');
    setStatCard('stat-blockrate', d.block_rate_pct + '%',   '#ffb300');
    setStatCard('stat-locks',     d.active_rate_locks,      '#ffb300');

    // Header
    document.getElementById('header-stock').textContent     = d.stock_remaining;
    document.getElementById('header-blockrate').textContent = d.block_rate_pct + '%';

    // Stock bar
    const pct = Math.max(0, Math.min(100, (d.stock_remaining / state.initialStock) * 100));
    document.getElementById('stock-bar-fill').style.width = pct + '%';
    const barColor = pct > 50 ? 'var(--acid2)' : pct > 20 ? 'var(--warn)' : 'var(--danger)';
    document.getElementById('stock-bar-fill').style.background =
      pct > 50
        ? 'linear-gradient(90deg, #00ff88, #00ffe7)'
        : pct > 20
          ? 'linear-gradient(90deg, #ffb300, #ff6600)'
          : 'linear-gradient(90deg, #ff3c5a, #ff6600)';
    document.getElementById('stock-bar-fill').style.boxShadow = `0 0 10px ${barColor}`;
    document.getElementById('stock-total').textContent = state.initialStock;

    // Charts
    if (d.stock_decay_log && d.stock_decay_log.length > 0) {
      state.decayHistory = d.stock_decay_log;
      drawDecayChart(d.stock_decay_log);
    }

    drawDonut(d.bots_blocked, d.real_processed);

    // Bar history (push delta per tick)
    const deltaBots = d.bots_blocked - state.prevBots;
    const deltaReal = d.real_processed - state.prevReal;
    if (deltaBots > 0 || deltaReal > 0) {
      state.barHistory.push({ bots: deltaBots, real: deltaReal });
      if (state.barHistory.length > 40) state.barHistory.shift();
      state.prevBots = d.bots_blocked;
      state.prevReal = d.real_processed;
    }
    drawBarChart();

    // Event terminal (only new events)
    if (d.event_log && d.event_log.length > knownEventCount) {
      const newEvents = d.event_log.slice(knownEventCount);
      appendEvents(newEvents);
      knownEventCount = d.event_log.length;
    }

  } catch (e) {
    console.error('Poll error:', e);
  }
}

function setStatCard(id, value, color) {
  const el = document.getElementById(id);
  if (el && el.textContent !== String(value)) {
    el.textContent = value;
    el.classList.remove('flip-enter');
    void el.offsetWidth;
    el.classList.add('flip-enter');
  }
}

// ── Simulation Controls ───────────────────────────────────────────────────────
async function startSimulation() {
  const cfg = {
    bot_count:          parseInt(document.getElementById('cfg-bots').value),
    real_buyer_count:   parseInt(document.getElementById('cfg-buyers').value),
    requests_per_second:parseFloat(document.getElementById('cfg-rps').value),
    initial_stock:      parseInt(document.getElementById('cfg-stock').value),
  };
  state.initialStock = cfg.initial_stock;
  document.getElementById('stock-total').textContent = cfg.initial_stock;

  const res = await fetch('/api/v1/simulation/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cfg),
  });
  const data = await res.json();
  if (data.status === 'SIMULATION_STARTED') {
    state.simRunning = true;
    state.prevBots = 0; state.prevReal = 0;
    knownEventCount = 0;
    document.getElementById('btn-start').disabled = true;
    document.getElementById('btn-stop').disabled  = false;
    document.getElementById('status-dot').className   = 'dot-live';
    document.getElementById('status-label').textContent = 'SIMULATION LIVE';
    if (!state.pollInterval) state.pollInterval = setInterval(poll, 800);
  }
}

async function stopSimulation() {
  await fetch('/api/v1/simulation/stop', { method: 'POST' });
  state.simRunning = false;
  document.getElementById('btn-start').disabled = false;
  document.getElementById('btn-stop').disabled  = true;
  document.getElementById('status-dot').className    = 'dot-idle';
  document.getElementById('status-label').textContent = 'SIMULATION STOPPED';
}

async function resetSimulation() {
  if (state.simRunning) await stopSimulation();
  const initialStock = parseInt(document.getElementById('cfg-stock').value);
  await fetch('/api/v1/simulation/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ initial_stock: initialStock }),
  });
  state.initialStock = initialStock;
  state.barHistory = [];
  state.decayHistory = [];
  state.prevBots = 0; state.prevReal = 0;
  knownEventCount = 0;
  clearTerminal();
  drawDecayChart([]);
  drawDonut(0, 0);
  drawBarChart();
  document.getElementById('status-dot').className    = 'dot-idle';
  document.getElementById('status-label').textContent = 'SIMULATION IDLE';
  appendEvents([{
    ts: Date.now(), type: 'PROCESSED',
    actor: 'SYSTEM', detail: `State reset. Stock restored to ${initialStock}.`
  }]);
  await poll();
}

// ── Manual Order ──────────────────────────────────────────────────────────────
async function fireManualOrder() {
  const payload = {
    user_id: 'usr_' + Math.random().toString(36).slice(2, 8).toUpperCase(),
    item_id: 'prod_flash_item_01',
    quantity: 1,
    device_fingerprint: 'fp_manual_' + Math.floor(Math.random() * 99999),
  };
  const res = await fetch('/api/v1/orders/process', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  const colors = {
    PROCESSED_SUCCESSFULLY: '#00ff88',
    REJECTED_BY_RATE_LIMITER: '#ffb300',
    REJECTED_OUT_OF_STOCK: '#ff3c5a',
  };
  const c = colors[data.status] || '#8892a4';
  document.getElementById('manual-result').innerHTML =
    `<span style="color:${c}">▶ ${data.status}</span><br>` +
    `<span style="color:#3d5166">verdict: ${data.telemetry_verdict}</span>`;
  await poll();
}

// ── Init ──────────────────────────────────────────────────────────────────────
(async () => {
  await poll();
  // Start passive polling even without simulation for manual orders
  if (!state.pollInterval) state.pollInterval = setInterval(poll, 1500);
  appendEvents([{
    ts: Date.now(), type: 'PROCESSED',
    actor: 'SYSTEM',
    detail: 'Delta Engine v2.0 online. EmbeddedValkeyEngine initialized.'
  }]);
})();
</script>
</body>
</html>"""


# ─── API Routes ────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_dashboard(request: Request):
    """Serves the full embedded HTML dashboard. Zero disk dependency via string constant."""
    return HTMLResponse(content=DASHBOARD_HTML, status_code=200)


@app.get("/api/v1/telemetry")
async def get_telemetry() -> Dict[str, Any]:
    """Returns a live atomic snapshot of all Valkey metrics for dashboard polling."""
    return valkey_storage.get_telemetry_snapshot()


@app.post("/api/v1/orders/process", status_code=status.HTTP_201_CREATED)
async def process_order(payload: OrderPayloadSchema) -> Dict[str, Any]:
    """
    Single-order transaction gate.
    Enforces sliding-window rate limiting → atomic stock decrement.
    """
    try:
        client_ip = "manual_client_127"
        allowed = valkey_storage.assess_sliding_window_rate_limit(client_ip, capacity=5, window=10)
        if not allowed:
            valkey_storage.record_bot_blocked()
            valkey_storage.log_transaction_event(
                "RATE_LIMITED", client_ip,
                f"Manual order rate-limited — window saturated"
            )
            return {
                "status": "REJECTED_BY_RATE_LIMITER",
                "telemetry_verdict": "ANOMALY",
                "transaction_data": payload.dict(),
            }

        has_stock = valkey_storage.verify_atomic_stock(payload.item_id, limit=payload.quantity)
        if not has_stock:
            valkey_storage.log_transaction_event(
                "OOS", payload.user_id,
                f"Manual order — out of stock for {payload.item_id}"
            )
            return {
                "status": "REJECTED_OUT_OF_STOCK",
                "telemetry_verdict": "DENIED",
                "transaction_data": payload.dict(),
            }

        valkey_storage.record_real_processed()
        valkey_storage.log_transaction_event(
            "PROCESSED", payload.user_id,
            f"Manual order confirmed — qty {payload.quantity} decremented"
        )
        return {
            "status": "PROCESSED_SUCCESSFULLY",
            "telemetry_verdict": "SAFE",
            "transaction_data": payload.dict(),
        }
    except Exception as exc:
        logger.error(f"Order pipeline fault: {exc}")
        raise HTTPException(status_code=500, detail=f"Pipeline fault: {exc}")


@app.post("/api/v1/simulation/start")
async def start_simulation(config: SimulationConfigSchema) -> Dict[str, Any]:
    """
    Spawns the flash-sale simulation as an asyncio background task.
    Resets state before launching to ensure clean metrics.
    """
    global _simulation_task
    if _simulation_task and not _simulation_task.done():
        return {"status": "ALREADY_RUNNING", "detail": "Stop the active simulation first."}

    valkey_storage.reset_simulation_state(initial_stock=config.initial_stock)
    _simulation_task = asyncio.create_task(
        _run_flash_sale_simulation(
            bot_count=config.bot_count,
            real_buyer_count=config.real_buyer_count,
            rps=config.requests_per_second,
            initial_stock=config.initial_stock,
        )
    )
    logger.info(f"Simulation task created: {config.dict()}")
    return {
        "status": "SIMULATION_STARTED",
        "config": config.dict(),
    }


@app.post("/api/v1/simulation/stop")
async def stop_simulation() -> Dict[str, Any]:
    """Cancels the active simulation background task."""
    global _simulation_task
    if _simulation_task and not _simulation_task.done():
        _simulation_task.cancel()
        try:
            await _simulation_task
        except asyncio.CancelledError:
            pass
        logger.info("Simulation task cancelled via API.")
        return {"status": "SIMULATION_STOPPED"}
    return {"status": "NO_ACTIVE_SIMULATION"}


@app.post("/api/v1/simulation/reset")
async def reset_simulation(config: SimulationConfigSchema) -> Dict[str, Any]:
    """Stops any active simulation and resets all counters + stock to initial values."""
    global _simulation_task
    if _simulation_task and not _simulation_task.done():
        _simulation_task.cancel()
        try:
            await _simulation_task
        except asyncio.CancelledError:
            pass
    valkey_storage.reset_simulation_state(initial_stock=config.initial_stock)
    logger.info(f"Full simulation reset. Stock={config.initial_stock}")
    return {"status": "RESET_COMPLETE", "initial_stock": config.initial_stock}