"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";

type NodeId = "client" | "api" | "engine" | "vectors" | "postgres" | "async";

type NodeStatus =
  | "idle"
  | "warming"
  | "encoding"
  | "querying"
  | "syncing"
  | "degraded"
  | "stale"
  | "delivered";

type ScenarioId = "semantic" | "compare" | "mutation" | "coldstart";
type SyncMode = "inprocess" | "celery";

interface NodeMeta {
  id: NodeId;
  title: string;
  subtitle: string;
  meta: string;
  x: number;
  y: number;
}

interface EdgeDef {
  id: string;
  from: NodeId;
  to: NodeId;
  path: string;
  dashed?: boolean;
}

interface LogEntry {
  id: string;
  ts: string;
  stage: string;
  status: "info" | "ok" | "warn" | "error";
  latencyMs: number;
  payload: Record<string, unknown>;
}

interface SimStep {
  delayMs: number;
  edge?: { from: NodeId; to: NodeId; color: string; label: string };
  nodeStates: Partial<Record<NodeId, NodeStatus>>;
  log?: Omit<LogEntry, "id" | "ts">;
}

interface ScenarioMeta {
  id: ScenarioId;
  label: string;
  shortDesc: string;
  endpoint: string;
}

const NODES: NodeMeta[] = [
  {
    id: "client",
    title: "Client / Storefront",
    subtitle: "EN & AR queries, CRUD",
    meta: "HTTP JSON",
    x: 90,
    y: 165,
  },
  {
    id: "api",
    title: "DRF API (web:8000)",
    subtitle: "product/views.py",
    meta: "/api/* • validated",
    x: 320,
    y: 165,
  },
  {
    id: "engine",
    title: "NLP Engine (RLock)",
    subtitle: "multilingual-e5-small",
    meta: "384-dim cosine",
    x: 560,
    y: 80,
  },
  {
    id: "vectors",
    title: "Vector Store",
    subtitle: "product_vectors.txt",
    meta: "10,553 vectors • RAM",
    x: 790,
    y: 80,
  },
  {
    id: "postgres",
    title: "PostgreSQL 15",
    subtitle: "db:5432 • Product",
    meta: "price + icontains SQL",
    x: 560,
    y: 250,
  },
  {
    id: "async",
    title: "Signals / Celery",
    subtitle: "on_commit • redis:6379",
    meta: "add / remove tasks",
    x: 790,
    y: 250,
  },
];

const EDGES: EdgeDef[] = [
  { id: "client-api", from: "client", to: "api", path: "M 170 165 L 240 165" },
  { id: "api-engine", from: "api", to: "engine", path: "M 400 148 Q 445 80 480 80" },
  { id: "engine-vectors", from: "engine", to: "vectors", path: "M 640 80 L 710 80" },
  { id: "api-postgres", from: "api", to: "postgres", path: "M 400 182 Q 445 250 480 250" },
  { id: "postgres-async", from: "postgres", to: "async", path: "M 640 250 L 710 250" },
  { id: "async-engine", from: "async", to: "engine", path: "M 755 208 Q 700 162 615 122" },
  { id: "async-vectors", from: "async", to: "vectors", path: "M 790 208 L 790 122", dashed: true },
];

const SCENARIOS: ScenarioMeta[] = [
  {
    id: "semantic",
    label: "Semantic Search (AR)",
    shortDesc: "Cross-lingual E5 encode, 2k over-fetch, Postgres price filter & rank re-sort.",
    endpoint: "GET /api/help-me-to-serach?keyword=هاتف ذكي&k=3&max_price=900",
  },
  {
    id: "compare",
    label: "Lexical vs. Semantic",
    shortDesc: "Shows SQL icontains missing synonym/Arabic terms where dense retrieval hits.",
    endpoint: "GET /api/normal-search vs. /api/help-me-to-serach",
  },
  {
    id: "mutation",
    label: "Product Write & Sync",
    shortDesc: "POST /api/products/ via transaction.on_commit; toggle in-process vs. Celery.",
    endpoint: "POST /api/products/",
  },
  {
    id: "coldstart",
    label: "Cold-Start & Retry",
    shortDesc: "Daemon warmup loading E5 weights returns [] gracefully before switching Ready.",
    endpoint: "ProductConfig.ready() → setup_engine()",
  },
];

const STATUS_STYLE: Record<
  NodeStatus,
  { badge: string; ring: string; dot: string; label: string }
> = {
  idle: {
    badge: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
    ring: "stroke-slate-300 dark:stroke-slate-700",
    dot: "bg-slate-400",
    label: "Idle",
  },
  warming: {
    badge: "bg-amber-100 text-amber-800 dark:bg-amber-950/80 dark:text-amber-300",
    ring: "stroke-amber-500",
    dot: "bg-amber-500 animate-pulse",
    label: "Warming Up",
  },
  encoding: {
    badge: "bg-violet-100 text-violet-800 dark:bg-violet-950/80 dark:text-violet-300",
    ring: "stroke-violet-500",
    dot: "bg-violet-500 animate-pulse",
    label: "Encoding",
  },
  querying: {
    badge: "bg-sky-100 text-sky-800 dark:bg-sky-950/80 dark:text-sky-300",
    ring: "stroke-sky-500",
    dot: "bg-sky-500 animate-pulse",
    label: "Querying",
  },
  syncing: {
    badge: "bg-indigo-100 text-indigo-800 dark:bg-indigo-950/80 dark:text-indigo-300",
    ring: "stroke-indigo-500",
    dot: "bg-indigo-500 animate-pulse",
    label: "Syncing",
  },
  degraded: {
    badge: "bg-orange-100 text-orange-800 dark:bg-orange-950/80 dark:text-orange-300",
    ring: "stroke-orange-500",
    dot: "bg-orange-500",
    label: "Degraded",
  },
  stale: {
    badge: "bg-rose-100 text-rose-800 dark:bg-rose-950/80 dark:text-rose-300",
    ring: "stroke-rose-500",
    dot: "bg-rose-500 animate-ping",
    label: "Stale RAM",
  },
  delivered: {
    badge: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300",
    ring: "stroke-emerald-500",
    dot: "bg-emerald-500",
    label: "Delivered",
  },
};

const IDLE_STATES: Record<NodeId, NodeStatus> = {
  client: "idle",
  api: "idle",
  engine: "idle",
  vectors: "idle",
  postgres: "idle",
  async: "idle",
};

function buildSteps(scenario: ScenarioId, syncMode: SyncMode): SimStep[] {
  if (scenario === "semantic") {
    return [
      {
        delayMs: 750,
        edge: { from: "client", to: "api", color: "#0ea5e9", label: "GET /help-me-to-serach" },
        nodeStates: { client: "querying", api: "querying" },
        log: {
          stage: "HTTP Request",
          status: "info",
          latencyMs: 2,
          payload: {
            method: "GET",
            path: "/api/help-me-to-serach",
            params: { keyword: "هاتف ذكي", k: 3, max_price: 900 },
          },
        },
      },
      {
        delayMs: 950,
        edge: { from: "api", to: "engine", color: "#8b5cf6", label: "encode(query)" },
        nodeStates: { api: "querying", engine: "encoding" },
        log: {
          stage: "Engine.search_product",
          status: "info",
          latencyMs: 42,
          payload: {
            model: "intfloat/multilingual-e5-small",
            lock: "RLock snapshot acquired",
            dims: 384,
            overfetch_k: 6,
          },
        },
      },
      {
        delayMs: 850,
        edge: { from: "engine", to: "vectors", color: "#8b5cf6", label: "cosine_similarity" },
        nodeStates: { engine: "encoding", vectors: "querying" },
        log: {
          stage: "Matrix Scan",
          status: "ok",
          latencyMs: 14,
          payload: {
            vectors_scanned: 10553,
            top_2k_ids: [11916, 1916, 11918, 1915, 11915, 1917],
          },
        },
      },
      {
        delayMs: 900,
        edge: { from: "api", to: "postgres", color: "#f97316", label: "WHERE id IN & price<=900" },
        nodeStates: { vectors: "idle", engine: "delivered", postgres: "querying" },
        log: {
          stage: "PostgreSQL Filter",
          status: "info",
          latencyMs: 6,
          payload: {
            sql: "SELECT * FROM product_product WHERE id IN (11916,1916,11918,1915,11915,1917) AND price <= 900",
            filtered_out_ids: [11915, 1917],
          },
        },
      },
      {
        delayMs: 800,
        edge: { from: "api", to: "client", color: "#10b981", label: "200 OK ranked" },
        nodeStates: { postgres: "delivered", api: "delivered", client: "delivered" },
        log: {
          stage: "Ranked Response",
          status: "ok",
          latencyMs: 64,
          payload: {
            status: 200,
            order_preserved_by: "rank_map[p.id]",
            data: [
              { id: 11916, title: "كاميرا من Dell 617", category: "بقالة", brand: "Dell", price: 639.23 },
              { id: 1916, title: "Dell Book 275", category: "Electronics", brand: "Dell", price: 677.23 },
              { id: 11918, title: "كتاب من Philips 444", category: "كتب", brand: "Philips", price: 455.78 },
            ],
          },
        },
      },
    ];
  }

  if (scenario === "compare") {
    return [
      {
        delayMs: 800,
        edge: { from: "client", to: "api", color: "#0ea5e9", label: "normal-search" },
        nodeStates: { client: "querying", api: "querying" },
        log: {
          stage: "Lexical Path",
          status: "info",
          latencyMs: 1,
          payload: {
            endpoint: "/api/normal-search",
            keyword: "smart phone",
            note: "Exact substring lookup via SQL icontains",
          },
        },
      },
      {
        delayMs: 900,
        edge: { from: "api", to: "postgres", color: "#f97316", label: "ILIKE '%smart phone%'" },
        nodeStates: { postgres: "degraded", api: "degraded" },
        log: {
          stage: "SQL icontains Miss",
          status: "warn",
          latencyMs: 5,
          payload: {
            data: [],
            reason: "Missed 'Smartphone' (no space) and 'هاتف ذكي' (Arabic)",
          },
        },
      },
      {
        delayMs: 950,
        edge: { from: "api", to: "engine", color: "#8b5cf6", label: "semantic retry" },
        nodeStates: { postgres: "idle", api: "querying", engine: "encoding" },
        log: {
          stage: "Semantic Path",
          status: "info",
          latencyMs: 39,
          payload: {
            endpoint: "/api/help-me-to-serach",
            keyword: "smart phone",
            space: "shared EN/AR 384-dim embeddings",
          },
        },
      },
      {
        delayMs: 850,
        edge: { from: "engine", to: "vectors", color: "#8b5cf6", label: "top 2k cosine" },
        nodeStates: { vectors: "querying", engine: "delivered" },
        log: {
          stage: "Cross-Lingual Hit",
          status: "ok",
          latencyMs: 13,
          payload: {
            matched_languages: ["en", "ar"],
            top_matches: [
              { id: 1916, title: "Dell Book 275", lang: "en" },
              { id: 11915, title: "حاسوب محمول من Puma 585", lang: "ar" },
            ],
          },
        },
      },
      {
        delayMs: 750,
        edge: { from: "api", to: "client", color: "#10b981", label: "200 OK hits" },
        nodeStates: { vectors: "idle", api: "delivered", client: "delivered" },
        log: {
          stage: "Recall Comparison",
          status: "ok",
          latencyMs: 58,
          payload: {
            normal_search_hits: 0,
            semantic_search_hits: 2,
          },
        },
      },
    ];
  }

  if (scenario === "mutation") {
    const isCelery = syncMode === "celery";
    return [
      {
        delayMs: 750,
        edge: { from: "client", to: "api", color: "#0ea5e9", label: "POST /api/products/" },
        nodeStates: { client: "querying", api: "querying" },
        log: {
          stage: "Create Request",
          status: "info",
          latencyMs: 2,
          payload: {
            method: "POST",
            path: "/api/products/",
            body: { title: "Samsung Smartphone 512", category: "Electronics", brand: "Samsung", price: 699.99 },
          },
        },
      },
      {
        delayMs: 850,
        edge: { from: "api", to: "postgres", color: "#f97316", label: "INSERT & COMMIT" },
        nodeStates: { postgres: "syncing", api: "querying" },
        log: {
          stage: "DB Commit",
          status: "ok",
          latencyMs: 7,
          payload: { committed_id: 12468, hook: "transaction.on_commit registered" },
        },
      },
      {
        delayMs: 900,
        edge: { from: "postgres", to: "async", color: "#6366f1", label: "post_save signal" },
        nodeStates: { postgres: "delivered", async: "syncing" },
        log: {
          stage: "Signal Fired",
          status: "info",
          latencyMs: 1,
          payload: {
            signal: "handle_product_save",
            created: true,
            mode: isCelery ? "add_product.delay(12468) [standby]" : "add_product(12468) [active]",
          },
        },
      },
      isCelery
        ? {
            delayMs: 1000,
            edge: { from: "async", to: "vectors", color: "#f43f5e", label: "disk only (no RAM reload)" },
            nodeStates: { async: "syncing", vectors: "syncing", engine: "stale" },
            log: {
              stage: "RAM Desync Warning",
              status: "warn",
              latencyMs: 52,
              payload: {
                disk_file: "product_vectors.txt updated (10,554 rows)",
                web_process_ram: "STALE (10,553 rows) until restart",
                reason: "Why .delay() stays commented until FAISS / pgvector migration",
              },
            },
          }
        : {
            delayMs: 950,
            edge: { from: "async", to: "engine", color: "#6366f1", label: "RLock vstack + append" },
            nodeStates: { async: "delivered", engine: "syncing", vectors: "syncing" },
            log: {
              stage: "In-Process Vector Sync",
              status: "ok",
              latencyMs: 44,
              payload: {
                encoded: "Samsung Smartphone 512",
                disk_file: "product_vectors.txt (10,554 rows)",
                web_process_ram: "Engine.vectors_np (10,554, 384) synced",
              },
            },
          },
      {
        delayMs: 750,
        edge: { from: "api", to: "client", color: "#10b981", label: "201 Created" },
        nodeStates: {
          api: "delivered",
          client: "delivered",
          vectors: isCelery ? "delivered" : "delivered",
          engine: isCelery ? "stale" : "delivered",
          async: "delivered",
        },
        log: {
          stage: "HTTP 201 Created",
          status: isCelery ? "warn" : "ok",
          latencyMs: isCelery ? 62 : 54,
          payload: {
            status: 201,
            searchable_immediately: !isCelery,
            data: { id: 12468, title: "Samsung Smartphone 512", price: 699.99 },
          },
        },
      },
    ];
  }

  // coldstart
  return [
    {
      delayMs: 800,
      edge: { from: "engine", to: "vectors", color: "#f59e0b", label: "setup_engine()" },
      nodeStates: { engine: "warming", vectors: "warming" },
      log: {
        stage: "Daemon Warmup Started",
        status: "info",
        latencyMs: 0,
        payload: {
          thread: "engine-warmup (daemon=True)",
          model: "intfloat/multilingual-e5-small",
          vectors_file: "product_vectors.txt (37 MB)",
        },
      },
    },
    {
      delayMs: 900,
      edge: { from: "client", to: "api", color: "#0ea5e9", label: "early query" },
      nodeStates: { client: "querying", api: "querying", engine: "warming" },
      log: {
        stage: "Request During Warmup",
        status: "warn",
        latencyMs: 2,
        payload: {
          path: "/api/help-me-to-serach?keyword=laptop&k=3",
          engine_model_loaded: false,
        },
      },
    },
    {
      delayMs: 850,
      edge: { from: "api", to: "client", color: "#f97316", label: "200 [] degraded" },
      nodeStates: { client: "degraded", api: "degraded", engine: "warming", vectors: "warming" },
      log: {
        stage: "Graceful Empty Fallback",
        status: "warn",
        latencyMs: 3,
        payload: { status: 200, data: [], note: "No 500 crash while model loads" },
      },
    },
    {
      delayMs: 950,
      edge: { from: "vectors", to: "engine", color: "#10b981", label: "RLock atomic swap" },
      nodeStates: { engine: "delivered", vectors: "delivered" },
      log: {
        stage: "Engine Ready",
        status: "ok",
        latencyMs: 2840,
        payload: {
          is_ready: true,
          loaded_vectors: 10553,
          matrix_shape: [10553, 384],
        },
      },
    },
    {
      delayMs: 850,
      edge: { from: "client", to: "api", color: "#10b981", label: "retry query → 200" },
      nodeStates: { client: "delivered", api: "delivered", engine: "delivered", postgres: "delivered" },
      log: {
        stage: "Retry Succeeded",
        status: "ok",
        latencyMs: 56,
        payload: {
          status: 200,
          data: [{ id: 1916, title: "Dell Book 275", category: "Electronics", brand: "Dell", price: 677.23 }],
        },
      },
    },
  ];
}

export default function ArchitectureSimulator() {
  const [scenario, setScenario] = useState<ScenarioId>("semantic");
  const [syncMode, setSyncMode] = useState<SyncMode>("inprocess");
  const [speed, setSpeed] = useState<number>(1);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [stepIdx, setStepIdx] = useState<number>(-1);
  const [nodeStates, setNodeStates] = useState<Record<NodeId, NodeStatus>>(IDLE_STATES);
  const [activeEdge, setActiveEdge] = useState<SimStep["edge"] | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const steps = useMemo(() => buildSteps(scenario, syncMode), [scenario, syncMode]);
  const currentMeta = useMemo(
    () => SCENARIOS.find((s) => s.id === scenario) ?? SCENARIOS[0],
    [scenario]
  );

  const clearTimer = () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const reset = useCallback(() => {
    clearTimer();
    setIsPlaying(false);
    setStepIdx(-1);
    setNodeStates(IDLE_STATES);
    setActiveEdge(null);
    setLogs([]);
  }, []);

  const runScenario = useCallback(
    (nextScenario?: ScenarioId, nextSync?: SyncMode) => {
      clearTimer();
      if (nextScenario) setScenario(nextScenario);
      if (nextSync) setSyncMode(nextSync);
      setNodeStates(IDLE_STATES);
      setActiveEdge(null);
      setLogs([]);
      setStepIdx(0);
      setIsPlaying(true);
    },
    []
  );

  useEffect(() => {
    if (!isPlaying || stepIdx < 0) return;
    if (stepIdx >= steps.length) {
      setIsPlaying(false);
      setActiveEdge(null);
      return;
    }

    const current = steps[stepIdx];
    setNodeStates((prev) => ({ ...prev, ...current.nodeStates }));
    setActiveEdge(current.edge ?? null);

    if (current.log) {
      const now = new Date();
      const ts = now.toTimeString().slice(0, 8);
      setLogs((prev) => [
        ...prev,
        { id: `${scenario}-${stepIdx}-${now.getTime()}`, ts, ...current.log! },
      ]);
    }

    timerRef.current = setTimeout(() => {
      setStepIdx((i) => i + 1);
    }, Math.max(300, Math.round(current.delayMs / speed)));

    return clearTimer;
  }, [isPlaying, stepIdx, steps, speed, scenario]);

  const activeEdgeDef = useMemo(() => {
    if (!activeEdge) return null;
    const direct = EDGES.find((e) => e.from === activeEdge.from && e.to === activeEdge.to);
    if (direct) return { path: direct.path, reverse: false };
    const rev = EDGES.find((e) => e.from === activeEdge.to && e.to === activeEdge.from);
    if (rev) return { path: rev.path, reverse: true };
    return null;
  }, [activeEdge]);

  return (
    <section className="w-full rounded-2xl border border-slate-200 bg-white p-4 text-slate-900 shadow-sm dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100 sm:p-6">
      {/* Header */}
      <div className="flex flex-col gap-3 border-b border-slate-200 pb-4 dark:border-slate-800 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-500" />
            <h2 className="text-lg font-semibold tracking-tight sm:text-xl">
              Hybrid Vector Search Engine — Live Architecture Simulator
            </h2>
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400 sm:text-sm">
            Traces the real Django/DRF, multilingual-e5-small, NumPy matrix, PostgreSQL, and signal/Celery topology.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs dark:border-slate-800 dark:bg-slate-900">
            {[0.75, 1, 1.5].map((spd) => (
              <button
                key={spd}
                type="button"
                onClick={() => setSpeed(spd)}
                className={`rounded-md px-2 py-1 font-medium transition ${
                  speed === spd
                    ? "bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white"
                    : "text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                }`}
              >
                {spd}x
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => runScenario()}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-slate-700 dark:bg-sky-500 dark:text-slate-950 dark:hover:bg-sky-400"
          >
            {isPlaying ? "Restart" : "Run Scenario"}
          </button>
          <button
            type="button"
            onClick={reset}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-900"
          >
            Reset
          </button>
        </div>
      </div>

      {/* Scenario Selector */}
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {SCENARIOS.map((s) => {
          const active = s.id === scenario;
          return (
            <button
              key={s.id}
              type="button"
              onClick={() => runScenario(s.id)}
              className={`rounded-xl border p-3 text-left transition ${
                active
                  ? "border-sky-500 bg-sky-50/70 dark:border-sky-400 dark:bg-sky-950/30"
                  : "border-slate-200 hover:border-slate-300 hover:bg-slate-50 dark:border-slate-800 dark:hover:border-slate-700 dark:hover:bg-slate-900/60"
              }`}
            >
              <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                {s.label}
              </div>
              <div className="mt-1 line-clamp-2 text-[11px] text-slate-500 dark:text-slate-400">
                {s.shortDesc}
              </div>
            </button>
          );
        })}
      </div>

      {/* Active Route Bar + Sync Toggle */}
      <div className="mt-3 flex flex-col gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs dark:border-slate-800 dark:bg-slate-900 sm:flex-row sm:items-center sm:justify-between">
        <code className="truncate font-mono text-[11px] text-sky-700 dark:text-sky-300">
          {currentMeta.endpoint}
        </code>
        {scenario === "mutation" && (
          <div className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-200 bg-white p-0.5 text-[11px] dark:border-slate-700 dark:bg-slate-950">
            <button
              type="button"
              onClick={() => runScenario("mutation", "inprocess")}
              className={`rounded px-2 py-0.5 font-medium transition ${
                syncMode === "inprocess"
                  ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              In-Process (Active)
            </button>
            <button
              type="button"
              onClick={() => runScenario("mutation", "celery")}
              className={`rounded px-2 py-0.5 font-medium transition ${
                syncMode === "celery"
                  ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              Celery .delay() (Standby)
            </button>
          </div>
        )}
      </div>

      {/* Main Split: Topology SVG + Event Log */}
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* SVG Topology */}
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-50/70 p-2 dark:border-slate-800 dark:bg-slate-900/50 lg:col-span-7">
          <svg
            viewBox="0 0 880 330"
            className="h-auto w-full min-w-[640px]"
            role="img"
            aria-label="Hybrid Vector Search Engine Architecture Diagram"
          >
            <defs>
              <marker
                id="arrow-head"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="currentColor" />
              </marker>
            </defs>

            {/* Static Edges */}
            {EDGES.map((edge) => {
              const isHighlighted =
                activeEdge &&
                ((activeEdge.from === edge.from && activeEdge.to === edge.to) ||
                  (activeEdge.from === edge.to && activeEdge.to === edge.from));
              return (
                <path
                  key={edge.id}
                  d={edge.path}
                  fill="none"
                  strokeWidth={isHighlighted ? 3 : 1.75}
                  strokeDasharray={edge.dashed ? "5 5" : undefined}
                  markerEnd="url(#arrow-head)"
                  className={
                    isHighlighted
                      ? "text-sky-500 stroke-sky-500 dark:text-sky-400 dark:stroke-sky-400 transition-colors"
                      : "text-slate-300 stroke-slate-300 dark:text-slate-700 dark:stroke-slate-700"
                  }
                />
              );
            })}

            {/* Animated Packet */}
            {activeEdge && activeEdgeDef && (
              <g>
                <circle r="7" fill={activeEdge.color} opacity="0.28">
                  <animateMotion
                    dur={`${Math.max(0.35, 0.7 / speed)}s`}
                    repeatCount="indefinite"
                    path={activeEdgeDef.path}
                    keyPoints={activeEdgeDef.reverse ? "1;0" : "0;1"}
                    keyTimes="0;1"
                  />
                </circle>
                <circle r="4" fill={activeEdge.color}>
                  <animateMotion
                    dur={`${Math.max(0.35, 0.7 / speed)}s`}
                    repeatCount="indefinite"
                    path={activeEdgeDef.path}
                    keyPoints={activeEdgeDef.reverse ? "1;0" : "0;1"}
                    keyTimes="0;1"
                  />
                </circle>
              </g>
            )}

            {/* Nodes */}
            {NODES.map((node) => {
              const state = nodeStates[node.id];
              const style = STATUS_STYLE[state];
              return (
                <g key={node.id} transform={`translate(${node.x - 80}, ${node.y - 42})`}>
                  <rect
                    width="160"
                    height="84"
                    rx="12"
                    strokeWidth={state === "idle" ? 1.5 : 2.5}
                    className={`fill-white dark:fill-slate-950 transition-all ${style.ring}`}
                  />
                  <foreignObject x="8" y="6" width="144" height="72">
                    <div className="flex h-full flex-col justify-between">
                      <div>
                        <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">
                          {node.title}
                        </div>
                        <div className="truncate text-[9.5px] text-slate-500 dark:text-slate-400">
                          {node.subtitle}
                        </div>
                      </div>
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-[9px] text-slate-400 dark:text-slate-500">
                          {node.meta}
                        </span>
                        <span
                          className={`inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[8.5px] font-semibold ${style.badge}`}
                        >
                          <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
                          {style.label}
                        </span>
                      </div>
                    </div>
                  </foreignObject>
                </g>
              );
            })}
          </svg>

          {/* Compact Legend */}
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 px-2 text-[10px] text-slate-500 dark:text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-slate-400" /> Active path
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 border-t border-dashed border-slate-400" /> Standby Celery disk path
            </span>
            {activeEdge && (
              <span className="ml-auto font-mono font-medium text-sky-600 dark:text-sky-400">
                ● {activeEdge.label}
              </span>
            )}
          </div>
        </div>

        {/* Live JSON Event Log */}
        <div className="flex flex-col rounded-xl border border-slate-200 bg-slate-950 text-slate-100 dark:border-slate-800 lg:col-span-5">
          <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
            <span className="font-mono text-[11px] font-semibold text-slate-300">
              Live Event Log <span className="font-normal text-slate-500">(simulated trace)</span>
            </span>
            <span className="font-mono text-[10px] text-slate-500">
              {logs.length}/{steps.length} events
            </span>
          </div>

          <div className="max-h-[310px] flex-1 space-y-2 overflow-y-auto p-3 font-mono text-[10.5px]">
            {logs.length === 0 ? (
              <div className="flex h-40 flex-col items-center justify-center text-center text-slate-500">
                <p>Select a scenario or click &ldquo;Run Scenario&rdquo; to inspect packets and real JSON payloads.</p>
              </div>
            ) : (
              logs.map((entry) => (
                <div
                  key={entry.id}
                  className="rounded-lg border border-slate-800 bg-slate-900/90 p-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`font-semibold ${
                        entry.status === "ok"
                          ? "text-emerald-400"
                          : entry.status === "warn"
                          ? "text-amber-400"
                          : entry.status === "error"
                          ? "text-rose-400"
                          : "text-sky-400"
                      }`}
                    >
                      {entry.stage}
                    </span>
                    <span className="text-[10px] text-slate-500">
                      {entry.ts} • {entry.latencyMs}ms
                    </span>
                  </div>
                  <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap break-words text-[10px] leading-relaxed text-slate-300">
                    {JSON.stringify(entry.payload, null, 2)}
                  </pre>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
