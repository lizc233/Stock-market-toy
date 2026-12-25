"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronRight,
  Database,
  ExternalLink,
  Flame,
  Gauge,
  Globe2,
  GripVertical,
  Layers3,
  MessageSquareText,
  Newspaper,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  Trash2,
  X,
} from "lucide-react";
import Panel from "@/components/Panel";
import DataQuality, { DataQualitySummary } from "@/components/research/DataQuality";
import MarketDimensions from "@/components/research/MarketDimensions";
import YahooDiagnostics from "@/components/research/YahooDiagnostics";
import NasdaqProducts from "@/components/research/NasdaqProducts";
import HistoricalStudy from "@/components/research/HistoricalStudy";
import type { HistoryQuality, HistoryProvenance, SourceAttempt } from "@/lib/research/types";

type WatchlistItem = {
  id: number;
  group_id: number;
  symbol: string;
  name: string;
  market: string;
  asset_type: string;
  sort_order: number;
  notes: string;
};

type WatchlistGroup = {
  id: number;
  name: string;
  sort_order: number;
  item_count: number;
  items: WatchlistItem[];
};

type Health = {
  ok: boolean;
  mysql: {
    host: string;
    port: number;
    database: string;
    user: string;
    reachable: boolean;
  };
  error?: string;
};

type MarketSnapshot = {
  item_id: number;
  symbol: string;
  trade_date?: string;
  price?: number;
  change?: number;
  change_percent?: number;
  ma20?: number;
  ma30?: number;
  ma60?: number;
  return20?: number;
  return60?: number;
  volatility60?: number;
  max_drawdown120?: number;
  atr14_percent?: number;
  bollinger_state?: string;
  bollinger_position?: number;
  kdj_k?: number;
  kdj_d?: number;
  kdj_j?: number;
  kdj_state?: string;
  rsi6?: number;
  rsi14?: number;
  rsi24?: number;
  macd_state?: string;
  macd_dif?: number;
  macd_dea?: number;
  factor_scores?: Record<string, number>;
  volume_ratio?: number;
  score?: number;
  signal?: "偏多" | "中性" | "偏空" | "数据不足";
  temperature?: string;
  trend?: { phase: string };
  participation?: { state: string };
  risk?: { level: string; reasons: string[]; previous_high60: number; distance_to_high60?: number; current_drawdown120: number; deviation_ma20?: number };
  reasons?: string[];
  risks?: string[];
  sparkline?: Array<{ date: string; close: number }>;
  source?: string;
  fetched_at?: string;
  cached?: boolean;
  error?: string;
};

type MarketResponse = {
  group_id: number;
  generated_at: string;
  items: MarketSnapshot[];
};

type BreadthMetric = { above: number; valid: number; percent: number | null; coverage: number; change5_pp: number | null };
type MarketBreadth = {
  universe: string;
  name: string;
  trade_date: string;
  generated_at: string;
  total: number;
  received: number;
  reliable: boolean;
  state: string;
  cached: boolean;
  source: string;
  membership_note: string;
  ma20: BreadthMetric;
  ma60: BreadthMetric;
  advancers: number;
  decliners: number;
  unchanged: number;
  daily_valid: number;
  missing: string[];
};

type GlobalMarket = {
  key: string;
  name: string;
  symbol: string;
  group: "A股" | "海外" | "宏观";
  unit?: string;
  price: number;
  change_percent: number;
  return5?: number;
  return20?: number;
  above_ma20: boolean;
  state: string;
  trade_date: string;
  sparkline: number[];
  source?: string;
  quality?: HistoryQuality;
  provenance?: HistoryProvenance;
  attempts?: SourceAttempt[];
  cached?: boolean;
};

type BoardRow = {
  rank: number;
  kind: "industry" | "concept";
  name: string;
  code: string;
  price?: number;
  change_percent: number;
  turnover?: number;
  breadth?: number;
  advancers?: number;
  decliners?: number;
  leader?: string;
  leader_change?: number;
  net_inflow?: number;
};

type BoardLeader = {
  rank: number;
  code: string;
  name: string;
  price?: number;
  change_percent?: number;
  amount?: number;
  turnover?: number;
  pe?: number;
  pb?: number;
  validation_score: number;
  reasons: string[];
};

type BoardLeaderResponse = {
  generated_at: string;
  cached: boolean;
  kind: "industry" | "concept";
  name: string;
  code: string;
  source: string;
  method: string;
  leaders: BoardLeader[];
  warnings: string[];
  errors: string[];
};

type ThemeLifecycle = BoardRow & {
  stage: "潜伏" | "确认" | "加速" | "拥挤" | "衰退" | "观察" | "数据不足";
  stage_note: string;
  strength?: number;
  price_confirmed: boolean;
  return5?: number;
  return20?: number;
  activity_ratio?: number;
  evidence: string[];
  sparkline: number[];
};

type MarketRadar = {
  generated_at: string;
  cached: boolean;
  global_markets: GlobalMarket[];
  industries: BoardRow[];
  concepts: BoardRow[];
  themes: ThemeLifecycle[];
  sources: { global: string; industry: string; concept: string };
  errors: string[];
};

type NewsArticle = {
  source: string;
  title: string;
  summary: string;
  url: string;
  published_at: string | null;
  topics: string[];
  sentiment: "偏多" | "偏空" | "中性";
};

type TopicHeat = {
  topic: string;
  heat_score: number;
  heat_change?: number | null;
  news_count: number;
  source_count: number;
  discussion_count: number;
  sentiment: "偏多" | "偏空" | "中性";
  sentiment_score: number;
  top_headlines: string[];
};

type DiscussionItem = {
  rank: number;
  entity: string;
  source: string;
  sentiment_change: number;
  topics: string[];
};

type MarketIntelligence = {
  generated_at: string;
  cached: boolean;
  articles: NewsArticle[];
  topics: TopicHeat[];
  discussions: DiscussionItem[];
  sources: string[];
  errors: string[];
  ai: {
    configured: boolean;
    provider: string;
    model: string;
    missing_env?: string;
  };
};

type AiResult = {
  content: string;
  provider: string;
  model: string;
  generated_at: string;
  cached: boolean;
  analysis_reference?: { analysis_id?: string | null; as_of_trade_date?: string; status: string; is_current_target?: boolean };
};

const RESEARCH_PAGES = [{ key: "overview", label: "市场总览" }, { key: "themes", label: "主题与行业" }, { key: "watchlist", label: "自选与产品" }, { key: "ndx", label: "NDX研究" }, { key: "data", label: "数据与设置" }, { key: "all", label: "全部展开" }] as const;
type ResearchPage = typeof RESEARCH_PAGES[number]["key"];

const API_BASE = process.env.NEXT_PUBLIC_RESEARCH_API_URL ?? "http://127.0.0.1:8420";

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json" },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.detail ?? `请求失败：${response.status}`);
  }
  return response.json();
}

function formatPercent(value?: number, signed = true) {
  if (value === undefined || value === null) return "—";
  return `${signed && value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function formatPrice(value?: number) {
  if (value === undefined || value === null) return "—";
  return value >= 100 ? value.toFixed(2) : value.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function formatAmount(value?: number) {
  if (value === undefined || value === null) return "—";
  if (Math.abs(value) >= 100_000_000) return `${(value / 100_000_000).toFixed(1)}亿`;
  if (Math.abs(value) >= 10_000) return `${(value / 10_000).toFixed(0)}万`;
  return value.toFixed(0);
}

function changeClass(value?: number) {
  if (!value) return "text-muted-foreground";
  return value > 0 ? "text-down" : "text-up";
}

function stageClass(stage: ThemeLifecycle["stage"]) {
  if (stage === "确认" || stage === "加速") return "is-down";
  if (stage === "拥挤" || stage === "衰退") return "is-up";
  if (stage === "潜伏") return "is-brand";
  return "";
}

function sentimentClass(sentiment: "偏多" | "偏空" | "中性") {
  if (sentiment === "偏多") return "is-down";
  if (sentiment === "偏空") return "is-up";
  return "";
}

function formatDateTime(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(parsed);
}

function MiniLine({ values, positive = true }: { values?: number[]; positive?: boolean }) {
  if (!values || values.length < 2) return <span className="text-faint">—</span>;
  const minimum = Math.min(...values);
  const maximum = Math.max(...values);
  const range = maximum - minimum || 1;
  const points = values
    .map((value, index) => `${(index / (values.length - 1)) * 120},${34 - ((value - minimum) / range) * 30}`)
    .join(" ");
  return (
    <svg viewBox="0 0 120 38" className="h-9 w-full min-w-24" role="img" aria-label="近30个交易日趋势">
      <polyline
        points={points}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
        className={positive ? "text-down" : "text-up"}
      />
    </svg>
  );
}

function Sparkline({ points, positive }: { points?: MarketSnapshot["sparkline"]; positive: boolean }) {
  if (!points || points.length < 2) return <span className="text-faint">—</span>;
  const values = points.map((point) => point.close);
  const minimum = Math.min(...values);
  const maximum = Math.max(...values);
  const range = maximum - minimum || 1;
  const line = values
    .map((value, index) => `${(index / (values.length - 1)) * 120},${38 - ((value - minimum) / range) * 34}`)
    .join(" ");
  return (
    <svg viewBox="0 0 120 42" className="h-10 w-28" role="img" aria-label="近 60 个交易日收盘趋势">
      <polyline
        points={line}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
        className={positive ? "text-down" : "text-up"}
      />
    </svg>
  );
}

function DataIssueBanner({ message, errors }: { message: string; errors?: string[] }) {
  return (
    <div className="relative w-fit max-w-full">
      <button
        type="button"
        className="group flex max-w-full items-center gap-2 rounded-xl border border-warn/40 bg-hover px-4 py-3 text-left text-warn"
        aria-label={`${message}，悬停或聚焦查看详情`}
      >
        <AlertTriangle className="size-4 shrink-0" />
        <span>{message}</span>
        {!!errors?.length && <span className="pill shrink-0">查看详情</span>}
        {!!errors?.length && (
          <span className="pointer-events-none absolute left-0 top-full z-50 mt-2 hidden w-[min(680px,calc(100vw-32px))] rounded-xl border border-line bg-card p-3 text-xs leading-5 text-muted-foreground shadow-2xl group-hover:block group-focus:block">
            <span className="mb-2 block font-semibold text-foreground">暂不可用的数据源</span>
            {errors.map((error, index) => (
              <span key={`${index}-${error}`} className="block break-words border-t border-line py-2 first:border-0 first:pt-0">
                {index + 1}. {error}
              </span>
            ))}
          </span>
        )}
      </button>
    </div>
  );
}

export default function ResearchDashboard() {
  const [groups, setGroups] = useState<WatchlistGroup[]>([]);
  const [activeGroupId, setActiveGroupId] = useState<number | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [groupName, setGroupName] = useState("");
  const [symbol, setSymbol] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [assetType, setAssetType] = useState("stock");
  const [draggedItemId, setDraggedItemId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [marketBusy, setMarketBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [marketMessage, setMarketMessage] = useState("");
  const [marketResponse, setMarketResponse] = useState<MarketResponse | null>(null);
  const [radar, setRadar] = useState<MarketRadar | null>(null);
  const [radarBusy, setRadarBusy] = useState(false);
  const [radarMessage, setRadarMessage] = useState("");
  const [intelligence, setIntelligence] = useState<MarketIntelligence | null>(null);
  const [intelligenceBusy, setIntelligenceBusy] = useState(false);
  const [intelligenceMessage, setIntelligenceMessage] = useState("");
  const [aiBusy, setAiBusy] = useState<string | null>(null);
  const [aiResult, setAiResult] = useState<(AiResult & { title: string }) | null>(null);
  const [selectedBoard, setSelectedBoard] = useState<BoardRow | null>(null);
  const [boardLeaders, setBoardLeaders] = useState<BoardLeaderResponse | null>(null);
  const [boardLeadersBusy, setBoardLeadersBusy] = useState(false);
  const [boardLeadersError, setBoardLeadersError] = useState("");
  const [breadths, setBreadths] = useState<Record<string, MarketBreadth>>({});
  const [breadthBusy, setBreadthBusy] = useState<string | null>(null);
  const [breadthError, setBreadthError] = useState("");
  const [page, setPage] = useState<ResearchPage>("overview");
  const [navigationReady, setNavigationReady] = useState(false);
  const loadedSections = useRef(new Set<string>());
  const visible = (...pages: ResearchPage[]) => page === "all" || pages.includes(page);

  useEffect(() => {
    const readLocation = () => {
      const key = window.location.hash.slice(1);
      setPage(RESEARCH_PAGES.find(item => item.key === key)?.key ?? "overview");
      setNavigationReady(true);
    };
    readLocation(); window.addEventListener("hashchange", readLocation);
    return () => window.removeEventListener("hashchange", readLocation);
  }, []);

  const activeGroup = useMemo(
    () => groups.find((group) => group.id === activeGroupId) ?? groups[0] ?? null,
    [activeGroupId, groups],
  );
  const symbolCount = groups.reduce((sum, group) => sum + group.items.length, 0);
  const snapshots = useMemo(
    () => new Map((marketResponse?.items ?? []).map((snapshot) => [snapshot.item_id, snapshot])),
    [marketResponse],
  );
  const validSnapshots = (marketResponse?.items ?? []).filter((snapshot) => !snapshot.error);
  const bullishCount = validSnapshots.filter((snapshot) => snapshot.signal === "偏多").length;
  const scoredSnapshots = validSnapshots.filter((snapshot) => snapshot.score != null);
  const averageScore = scoredSnapshots.length
    ? Math.round(scoredSnapshots.reduce((sum, snapshot) => sum + (snapshot.score ?? 0), 0) / scoredSnapshots.length)
    : null;

  const refreshRadar = useCallback(async (force = false) => {
    setRadarBusy(true);
    setRadarMessage("");
    try {
      const response = await api<MarketRadar>(`/api/research/market/radar?force=${force ? "true" : "false"}`);
      setRadar(response);
      if (response.errors.length) {
        setRadarMessage(`部分数据源暂不可用（${response.errors.length}项），页面已展示其余有效数据。`);
      }
    } catch (error) {
      setRadarMessage(error instanceof Error ? error.message : "市场雷达刷新失败");
    } finally {
      setRadarBusy(false);
    }
  }, []);

  const refreshIntelligence = useCallback(async (force = false) => {
    setIntelligenceBusy(true);
    setIntelligenceMessage("");
    try {
      const response = await api<MarketIntelligence>(
        `/api/research/market/intelligence?force=${force ? "true" : "false"}`,
      );
      setIntelligence(response);
      if (response.errors.length) {
        setIntelligenceMessage(`资讯聚合有 ${response.errors.length} 个来源或存储提示，其余数据仍可使用。`);
      }
    } catch (error) {
      setIntelligenceMessage(error instanceof Error ? error.message : "资讯聚合刷新失败");
    } finally {
      setIntelligenceBusy(false);
    }
  }, []);

  const generateAi = useCallback(async (mode: "market" | "theme", theme?: string) => {
    const busyKey = mode === "market" ? "market" : theme ?? "theme";
    setAiBusy(busyKey);
    setIntelligenceMessage("");
    try {
      const response = await api<AiResult>("/api/research/market/ai-analysis", {
        method: "POST",
        body: JSON.stringify({ mode, theme }),
      });
      setAiResult({ ...response, title: mode === "market" ? "AI 今日市场总结" : `AI 主题分析 · ${theme}` });
    } catch (error) {
      setIntelligenceMessage(error instanceof Error ? error.message : "AI分析失败");
    } finally {
      setAiBusy(null);
    }
  }, []);

  const openBoard = useCallback(async (board: BoardRow) => {
    setSelectedBoard(board);
    setBoardLeaders(null);
    setBoardLeadersError("");
    setBoardLeadersBusy(true);
    const query = new URLSearchParams({ kind: board.kind, name: board.name, code: board.code || "" });
    try {
      const response = await api<BoardLeaderResponse>(`/api/research/market/board-leaders?${query.toString()}`);
      setBoardLeaders(response);
      if (response.errors.length) setBoardLeadersError(response.errors.join("\n"));
    } catch (error) {
      setBoardLeadersError(error instanceof Error ? error.message : "板块成分股获取失败");
    } finally {
      setBoardLeadersBusy(false);
    }
  }, []);

  const loadBreadth = useCallback(async (universe: string) => {
    setBreadthBusy(universe);
    setBreadthError("");
    try {
      const response = await api<MarketBreadth>(`/api/research/market/breadth?universe=${universe}`);
      setBreadths((current) => ({ ...current, [universe]: response }));
    } catch (error) {
      setBreadthError(error instanceof Error ? error.message : "市场广度计算失败");
    } finally {
      setBreadthBusy(null);
    }
  }, []);

  const refreshMarket = useCallback(async (groupId: number, force = false) => {
    setMarketBusy(true);
    setMarketMessage("");
    try {
      const response = await api<MarketResponse>(
        `/api/research/market/snapshots?group_id=${groupId}&force=${force ? "true" : "false"}`,
      );
      setMarketResponse(response);
      const failed = response.items.filter((snapshot) => snapshot.error);
      if (failed.length) {
        setMarketMessage(`${failed.length} 个标的获取失败，详情见表格。`);
      }
    } catch (error) {
      setMarketMessage(error instanceof Error ? error.message : "行情刷新失败");
    } finally {
      setMarketBusy(false);
    }
  }, []);

  const refresh = useCallback(async () => {
    setBusy(true);
    setMessage("");
    try {
      const [nextHealth, nextGroups] = await Promise.all([
        api<Health>("/api/research/health"),
        api<WatchlistGroup[]>("/api/research/watchlists"),
      ]);
      setHealth(nextHealth);
      setGroups(nextGroups);
      setActiveGroupId((current) =>
        nextGroups.some((group) => group.id === current) ? current : nextGroups[0]?.id ?? null,
      );
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "无法连接研究服务");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!navigationReady) return;
    if (["overview", "themes", "all"].includes(page) && !loadedSections.current.has("radar")) {
      loadedSections.current.add("radar"); void refreshRadar();
    }
    if (["overview", "themes", "all"].includes(page) && !loadedSections.current.has("intelligence")) {
      loadedSections.current.add("intelligence"); void refreshIntelligence();
    }
  }, [page, navigationReady, refreshRadar, refreshIntelligence]);

  useEffect(() => {
    if (!navigationReady || !["watchlist", "all"].includes(page)) return;
    setMarketResponse(null);
    if (activeGroup?.id) void refreshMarket(activeGroup.id);
    else setMarketResponse(null);
  }, [activeGroup?.id, activeGroup?.items.length, refreshMarket, page, navigationReady]);

  useEffect(() => {
    if (!selectedBoard) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelectedBoard(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedBoard]);

  async function createGroup(event: FormEvent) {
    event.preventDefault();
    if (!groupName.trim()) return;
    setBusy(true);
    try {
      const group = await api<WatchlistGroup>("/api/research/watchlists", {
        method: "POST",
        body: JSON.stringify({ name: groupName }),
      });
      setGroupName("");
      await refresh();
      setActiveGroupId(group.id);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "创建分组失败");
      setBusy(false);
    }
  }

  async function addItem(event: FormEvent) {
    event.preventDefault();
    if (!activeGroup || !symbol.trim()) return;
    setBusy(true);
    try {
      await api(`/api/research/watchlists/${activeGroup.id}/items`, {
        method: "POST",
        body: JSON.stringify({
          symbol,
          name: companyName,
          market: "CN",
          asset_type: assetType,
        }),
      });
      setSymbol("");
      setCompanyName("");
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "添加标的失败");
      setBusy(false);
    }
  }

  async function removeItem(itemId: number) {
    setBusy(true);
    try {
      await api(`/api/research/watchlists/items/${itemId}`, { method: "DELETE" });
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "删除标的失败");
      setBusy(false);
    }
  }

  async function deleteActiveGroup() {
    if (!activeGroup || !window.confirm(`删除分组“${activeGroup.name}”及其中所有标的？`)) return;
    setBusy(true);
    try {
      await api(`/api/research/watchlists/${activeGroup.id}`, { method: "DELETE" });
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "删除分组失败");
      setBusy(false);
    }
  }

  async function dropOn(targetItemId: number) {
    if (!activeGroup || draggedItemId === null || draggedItemId === targetItemId) return;
    const itemIds = activeGroup.items.map((item) => item.id);
    const fromIndex = itemIds.indexOf(draggedItemId);
    const targetIndex = itemIds.indexOf(targetItemId);
    itemIds.splice(fromIndex, 1);
    itemIds.splice(targetIndex, 0, draggedItemId);
    setDraggedItemId(null);
    setGroups((current) =>
      current.map((group) =>
        group.id === activeGroup.id
          ? {
              ...group,
              items: itemIds.map((id) => group.items.find((item) => item.id === id)!),
            }
          : group,
      ),
    );
    try {
      await api(`/api/research/watchlists/${activeGroup.id}/order`, {
        method: "PUT",
        body: JSON.stringify({ item_ids: itemIds }),
      });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "排序保存失败");
      await refresh();
    }
  }

  return (
    <div className="min-h-dvh bg-page text-foreground">
      <header className="border-b border-line bg-side">
        <div className="mx-auto flex max-w-[1680px] items-center justify-between gap-4 px-5 py-4">
          <div>
            <div className="kicker">A-SHARE RESEARCH</div>
            <h1 className="mt-1 text-xl font-bold tracking-[-0.04em]">A 股轻量投研台</h1>
          </div>
          <button
            className="btn btn-secondary"
            onClick={() => {
              void refresh();
              if (visible("overview", "themes")) { void refreshRadar(true); void refreshIntelligence(true); }
              if (visible("watchlist") && activeGroup?.id) void refreshMarket(activeGroup.id, true);
            }}
            disabled={busy || radarBusy || intelligenceBusy || marketBusy}
          >
            <RefreshCw className={busy || radarBusy || intelligenceBusy || marketBusy ? "animate-spin" : ""} /> 刷新当前分区
          </button>
        </div>
        <nav aria-label="研究功能导航" className="mx-auto flex max-w-[1680px] flex-wrap gap-2 px-5 pb-4">
          {RESEARCH_PAGES.map(item => <a key={item.key} href={`#${item.key}`} aria-current={page === item.key ? "page" : undefined} className={`btn h-9 ${page === item.key ? "btn-primary" : "btn-secondary"}`}>{item.label}</a>)}
        </nav>
      </header>

      <main className="mx-auto flex max-w-[1680px] flex-col gap-3 p-3 lg:p-5">
        {visible("overview", "watchlist", "data") && <section className="bento">
          <div className="bento-tile">
            <div className="bento-head"><Database className="size-4" /> MySQL</div>
            <div className="bento-value">{health?.ok ? "已连接" : "未连接"}</div>
            <div className="bento-foot mono">{health?.mysql.database ?? "等待配置"}</div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><BarChart3 className="size-4" /> 自选分组</div>
            <div className="bento-value num">{groups.length}</div>
            <div className="bento-foot">可动态创建和删除</div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><Activity className="size-4" /> 关注标的</div>
            <div className="bento-value num">{symbolCount}</div>
            <div className="bento-foot">支持拖拽排序</div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><TrendingUp className="size-4" /> 自选旧技术状态</div>
            <div className="bento-value num">{averageScore ?? "—"}</div>
            <div className="bento-foot">当前自选组 · 转强 {bullishCount} / 有效 {validSnapshots.length}</div>
          </div>
        </section>}

        {message && (
          <div className="rounded-xl border border-down/40 bg-down-soft px-4 py-3 text-down">
            {message}
          </div>
        )}

        {marketMessage && (
          <div className="flex items-center gap-2 rounded-xl border border-warn/40 bg-hover px-4 py-3 text-warn">
            <AlertTriangle className="size-4" /> {marketMessage}
          </div>
        )}

        {radarMessage && (
          <DataIssueBanner message={radarMessage} errors={radar?.errors} />
        )}

        {intelligenceMessage && (
          <DataIssueBanner message={intelligenceMessage} errors={intelligence?.errors} />
        )}

        {visible("overview") && <Panel
          title="市场总览与全球关联"
          sub={radar ? `${radar.sources.global} · ${radar.cached ? "缓存数据" : "刚刚更新"}` : "正在读取全球与A股关联市场"}
          action={(
            <button className="btn btn-secondary h-8" onClick={() => void refreshRadar(true)} disabled={radarBusy}>
              <RefreshCw className={radarBusy ? "animate-spin" : ""} /> 刷新雷达
            </button>
          )}
        >
          <div className="grid gap-2 p-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
            {radar?.global_markets.map((market) => (
              <div key={market.key} className="rounded-xl border border-line bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 text-xs text-faint">
                      <Globe2 className="size-3.5" /> {market.group}
                    </div>
                    <div className="mt-1 font-semibold text-foreground">{market.name}</div>
                    <div className="mt-1 text-[10px] text-faint">{market.symbol}</div>
                  </div>
                  <span className={`pill ${market.above_ma20 ? "is-down" : "is-up"}`}>{market.state}</span>
                </div>
                <div className="mt-3 flex items-end justify-between gap-3">
                  <div>
                    <div className="num text-lg font-bold">{formatPrice(market.price)}{market.unit ?? ""}</div>
                    <div className={`num text-xs font-semibold ${changeClass(market.change_percent)}`}>
                      日 {formatPercent(market.change_percent)}
                    </div>
                  </div>
                  <div className="w-28"><MiniLine values={market.sparkline} positive={(market.return20 ?? 0) >= 0} /></div>
                </div>
                <div className="mt-2 flex gap-3 text-[11px] text-faint">
                  <span>5日 <b className={changeClass(market.return5)}>{formatPercent(market.return5)}</b></span>
                  <span>20日 <b className={changeClass(market.return20)}>{formatPercent(market.return20)}</b></span>
                  <span className="ml-auto">{market.trade_date}</span>
                </div>
                <DataQualitySummary quality={market.quality} provenance={market.provenance} source={market.source} cached={market.cached ?? radar.cached} attempts={market.attempts} />
              </div>
            ))}
            {!radarBusy && !radar?.global_markets.length && (
              <div className="col-span-full px-4 py-10 text-center text-sm text-faint">全球市场数据暂不可用，可稍后单独刷新。</div>
            )}
            {radarBusy && !radar && (
              <div className="col-span-full px-4 py-10 text-center text-sm text-faint">首次加载可能需要十几秒，后续使用30分钟缓存。</div>
            )}
          </div>
        </Panel>}

        {visible("overview") && <Panel title="研究主线速览" sub="价格和新闻只是观察线索；盈利、估值及持续性仍需核查"><div className="grid gap-3 p-4 md:grid-cols-3">{intelligence?.topics.slice(0, 3).map(topic => <div key={topic.topic} className="rounded-xl border border-line p-3"><div className="font-semibold">{topic.topic}</div><p className="mt-2 text-xs leading-6 text-muted-foreground">{topic.top_headlines?.[0] ?? "尚无可核对标题"}</p><a href="#themes" className="mt-2 inline-block text-xs text-brand-ink">查看主题证据与反证核查 →</a></div>)}<p className="text-xs leading-6 text-faint">想判断主线能否持续：先看信息日期和一手来源，再核查订单、盈利传导和反证。当前热度不代表景气度或资金净流入。</p></div></Panel>}
        {visible("data") && <DataQuality />}
        {visible("data") && <YahooDiagnostics />}
        {visible("ndx") && <MarketDimensions />}
        {visible("ndx") && <HistoricalStudy />}

        {visible("data") && <>
        <p className="rounded-xl border border-warn/40 p-4 text-sm leading-6 text-warn">下面为旧版广度观察工具，未通过新NDX三维的数据口径与完整性验收，不进入AI证据，不可与新Breadth评分视为同一结果。完整新广度仍受阻。</p>
        <Panel title="成分股趋势广度" sub="按需计算 · 缓存1小时 · 成分股收盘价严格高于各自MA20/60的等权占比">
          <div className="grid gap-3 p-3 lg:grid-cols-2">
            {([['nasdaq100', '纳斯达克100'], ['csi300', '沪深300']] as const).map(([key, name]) => {
              const breadth = breadths[key];
              return (
                <div key={key} className="rounded-xl border border-line bg-card p-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="font-bold">{name} <span className="pill ml-2">{breadth?.state ?? "尚未计算"}</span></div>
                    <button className="btn btn-secondary h-8" disabled={breadthBusy !== null} onClick={() => void loadBreadth(key)}>
                      <RefreshCw className={breadthBusy === key ? "animate-spin" : ""} />{breadthBusy === key ? "计算中…" : "计算广度"}
                    </button>
                  </div>
                  {breadth ? (
                    <>
                      <div className="mt-4 grid grid-cols-2 gap-4">
                        {([20, 60] as const).map((period) => {
                          const metric = breadth[`ma${period}`];
                          return <div key={period}>
                            <div className="text-xs text-faint">站上MA{period}</div>
                            <div className="num mt-1 text-2xl font-bold">{metric.percent == null ? "—" : `${metric.percent.toFixed(1)}%`}</div>
                            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-hover"><div className="h-full bg-current text-brand-ink" style={{ width: `${metric.percent ?? 0}%` }} /></div>
                            <div className="mt-2 text-xs text-faint">{metric.above}/{metric.valid} 只 · 覆盖 {metric.coverage.toFixed(0)}%</div>
                            <div className="mt-1 text-xs text-muted-foreground">5日变化 {metric.change5_pp == null ? "数据不足" : `${metric.change5_pp > 0 ? "+" : ""}${metric.change5_pp.toFixed(1)} 个百分点`}</div>
                          </div>;
                        })}
                      </div>
                      <div className="mt-4 text-xs leading-6 text-muted-foreground">同日有效涨跌样本 {breadth.daily_valid} 只：涨 {breadth.advancers} / 跌 {breadth.decliners} / 平 {breadth.unchanged}<br />行情日期 {breadth.trade_date} · 名单共 {breadth.total} 只 · {breadth.cached ? "缓存" : "本次计算"}</div>
                      {!breadth.reliable && <div className="mt-2 text-xs text-warn">MA20有效覆盖不足80%，暂不判断整体强弱。</div>}
                      {!!breadth.missing.length && <details className="mt-2 text-xs text-warn"><summary>缺失同日收盘价 {breadth.missing.length} 只</summary><div className="mt-1 break-words">{breadth.missing.join("、")}</div></details>}
                      <div className="mt-3 text-[11px] leading-5 text-faint">{breadth.source}<br />{breadth.membership_note}</div>
                    </>
                  ) : <p className="mt-4 text-sm leading-6 text-faint">点击后获取当前成分名单和近半年日线，首次可能需要约1至2分钟。纳斯达克100与上方纳斯达克综合指数为不同统计范围。</p>}
                </div>
              );
            })}
          </div>
          {breadthError && <div className="px-4 pb-4 text-sm text-warn">{breadthError}</div>}
          <div className="border-t border-line px-4 py-3 text-xs leading-5 text-faint">站上MA20比例≥65%标为广泛走强，≤35%标为参与偏弱，其余为分化。广度增强表示上涨扩散，不能保证随后上涨。只在点击时计算，无AI调用。</div>
        </Panel>
        </>}

        {visible("themes") && <>
        <Panel title="主题证据与反证核查" sub="区分市场线索与投资假设：不把讨论热度当作盈利改善"><div className="grid gap-3 p-4 lg:grid-cols-2">{intelligence?.topics.slice(0, 4).map(topic => {
          const articles = intelligence.articles.filter(article => article.topics.includes(topic.topic)).slice(0, 2);
          return <article key={topic.topic} className="rounded-xl border border-line p-4 text-xs leading-6"><h3 className="text-sm font-semibold">{topic.topic}</h3><p className="mt-2 text-faint">已采集线索（不等于一手事实已核实）</p>{articles.map(article => <div className="mt-2" key={article.title}>{article.url ? <a href={article.url} target="_blank" rel="noreferrer" className="text-brand-ink">{article.title} ↗</a> : <span>{article.title}</span>}<p className="text-faint">{article.source} · {article.published_at ? formatDateTime(article.published_at) : "发布时间未知，不能视为新事件"}</p></div>)}{!articles.length && <p>暂无可引用新闻，不能推断驱动。</p>}<p className="mt-3 text-muted-foreground">待核查假设：报道中的订单、需求或政策，是否已经传导到收入、利润或现金流？当前未接入可验证财报/估值，不输出已兑现结论。</p><p className="mt-2 text-warn">反证清单：盈利未兑现、政策未落地、竞争压价、市场表现弱于基准。以上为核查方向，不代表这些事件已发生。</p><p className="mt-2 text-faint">下一步：打开原文核实日期和事实；记录观察依据，关注后续公告，而非只看当天热榜。</p></article>;
        })}{!intelligence?.topics.length && <p className="text-sm text-faint">资讯尚未加载或不可用；不生成没有来源的主题结论。</p>}</div></Panel>
        <div className="grid gap-3 xl:grid-cols-2">
          {([
            ["A股行业强弱", radar?.industries ?? [], radar?.sources.industry],
            ["A股概念强弱", radar?.concepts ?? [], radar?.sources.concept],
          ] as const).map(([title, rows, source]) => (
            <Panel key={title} title={title} sub={`${source ?? "等待数据"} · 按当日涨跌排序`}>
              <div className="max-h-[440px] overflow-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th className="w-12">排名</th>
                      <th>板块</th>
                      <th className="is-num">涨跌</th>
                      <th className="is-num">上涨广度</th>
                      <th>领涨</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={`${row.kind}-${row.code || row.name}`}>
                        <td className="num text-faint">{row.rank}</td>
                        <td>
                          <button
                            type="button"
                            className="group flex min-w-36 items-center gap-2 text-left"
                            onClick={() => void openBoard(row)}
                            title={`查看${row.name}的市场验证头部股`}
                          >
                            <span>
                              <span className="block font-semibold text-foreground group-hover:text-brand-ink">{row.name}</span>
                              <span className="mono mt-1 block text-[11px] text-faint">{row.code || row.kind}</span>
                            </span>
                            <ChevronRight className="size-4 text-faint transition-transform group-hover:translate-x-0.5 group-hover:text-brand-ink" />
                          </button>
                        </td>
                        <td className={`is-num font-semibold ${changeClass(row.change_percent)}`}>{formatPercent(row.change_percent)}</td>
                        <td className="is-num">
                          {row.breadth != null ? (
                            <div>
                              <div className="font-semibold">{row.breadth.toFixed(0)}%</div>
                              <div className="mt-1 text-[11px] text-faint">{row.advancers ?? 0}涨 / {row.decliners ?? 0}跌</div>
                            </div>
                          ) : <span className="text-faint">—</span>}
                        </td>
                        <td>
                          <div className="max-w-32 truncate text-sm" title={row.leader}>{row.leader || "—"}</div>
                          {row.leader_change !== undefined && (
                            <div className={`mt-1 text-[11px] ${changeClass(row.leader_change)}`}>{formatPercent(row.leader_change)}</div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!rows.length && !radarBusy && <div className="px-4 py-12 text-center text-sm text-faint">板块数据暂不可用</div>}
              </div>
            </Panel>
          ))}
        </div>

        <Panel
          title="主题生命周期与价格确认"
          sub="强势行业2个 + 强势概念4个 · 描述市场状态，不代表买卖建议"
          action={<span className="pill is-brand"><Layers3 className="size-3" /> 透明规则</span>}
        >
          <div className="grid gap-3 p-3 md:grid-cols-2 xl:grid-cols-3">
            {radar?.themes.map((theme) => (
              <div key={`${theme.kind}-${theme.code || theme.name}`} className="rounded-xl border border-line bg-card p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-[11px] font-bold uppercase tracking-[0.06em] text-faint">
                      {theme.kind === "industry" ? "行业" : "概念"}
                    </div>
                    <div className="mt-1 text-base font-bold text-foreground">{theme.name}</div>
                  </div>
                  <span className={`pill ${stageClass(theme.stage)}`}>{theme.stage}</span>
                </div>
                <div className="mt-3 grid grid-cols-[1fr_112px] items-end gap-3">
                  <div>
                    <div className="flex items-center gap-2 text-sm">
                      {theme.price_confirmed ? <CheckCircle2 className="size-4 text-down" /> : <ShieldAlert className="size-4 text-warn" />}
                      <span className="font-semibold">{theme.price_confirmed ? "价格已确认" : "价格待确认"}</span>
                    </div>
                    <div className="mt-2 text-xs leading-5 text-muted-foreground">{theme.stage_note}</div>
                  </div>
                  <MiniLine values={theme.sparkline} positive={(theme.return20 ?? theme.change_percent) >= 0} />
                </div>
                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg bg-hover p-2 text-center">
                  <div><div className="text-[10px] text-faint">强度</div><div className="num mt-1 font-bold">{theme.strength?.toFixed(0) ?? "—"}</div></div>
                  <div><div className="text-[10px] text-faint">5日</div><div className={`num mt-1 font-bold ${changeClass(theme.return5)}`}>{formatPercent(theme.return5)}</div></div>
                  <div><div className="text-[10px] text-faint">20日</div><div className={`num mt-1 font-bold ${changeClass(theme.return20)}`}>{formatPercent(theme.return20)}</div></div>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {theme.evidence.slice(0, 4).map((item) => <span key={item} className="pill">{item}</span>)}
                </div>
              </div>
            ))}
            {!radarBusy && !radar?.themes.length && (
              <div className="col-span-full px-4 py-12 text-center text-sm text-faint">需要先取得板块快照，才能生成主题生命周期。</div>
            )}
          </div>
          <div className="flex items-center gap-2 border-t border-line px-4 py-3 text-xs text-faint">
            <Gauge className="size-4" /> 生命周期依据5日/20日涨跌、MA20、上涨广度和近5日活跃度，不使用机器学习，也不是上涨概率。
          </div>
        </Panel>

        <Panel
          title="公开资讯与主题热度"
          sub={intelligence
            ? `${intelligence.sources.join(" / ") || "公开来源"} · ${intelligence.cached ? "缓存数据" : "刚刚更新"}`
            : "财联社、新浪、同花顺与公开微博舆情榜"}
          action={(
            <div className="flex gap-2">
              <button
                className="btn btn-primary h-8"
                onClick={() => void generateAi("market")}
                disabled={aiBusy !== null || !intelligence?.ai.configured}
                title={intelligence?.ai.configured
                  ? `使用 ${intelligence.ai.provider} / ${intelligence.ai.model}`
                  : `需在后端配置 ${intelligence?.ai.missing_env ?? "AI API密钥"}`}
              >
                <Sparkles className={aiBusy === "market" ? "animate-spin" : ""} /> 生成今日总结
              </button>
              <button className="btn btn-secondary h-8" onClick={() => void refreshIntelligence(true)} disabled={intelligenceBusy}>
                <RefreshCw className={intelligenceBusy ? "animate-spin" : ""} /> 更新资讯
              </button>
            </div>
          )}
        >
          <div className="grid gap-3 p-3 xl:grid-cols-[minmax(0,1.2fr)_minmax(320px,0.8fr)]">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {intelligence?.topics.slice(0, 9).map((topic) => (
                <div key={topic.topic} className="rounded-xl border border-line bg-card p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-1.5 text-[11px] text-faint"><Flame className="size-3.5" /> 主题热度</div>
                      <div className="mt-1 font-bold text-foreground">{topic.topic}</div>
                    </div>
                    <span className={`pill ${sentimentClass(topic.sentiment)}`}>{topic.sentiment}</span>
                  </div>
                  <div className="mt-3 flex items-end justify-between gap-2">
                    <div className="num text-2xl font-bold">{topic.heat_score.toFixed(0)}</div>
                    <div className="text-right text-[11px] text-faint">
                      {topic.heat_change == null ? "积累历史基线中" : `较7日基线 ${formatPercent(topic.heat_change)}`}
                    </div>
                  </div>
                  <div className="mt-2 flex gap-3 text-[11px] text-muted-foreground">
                    <span>{topic.news_count}条资讯</span>
                    <span>{topic.source_count}个来源</span>
                    <span>{topic.discussion_count}项讨论</span>
                  </div>
                  <button
                    className="btn btn-ghost mt-3 h-8 w-full"
                    onClick={() => void generateAi("theme", topic.topic)}
                    disabled={aiBusy !== null || !intelligence.ai.configured}
                    title={intelligence.ai.configured ? "按当前数据分析主题" : `需配置 ${intelligence.ai.missing_env ?? "AI API密钥"}`}
                  >
                    <Sparkles className={aiBusy === topic.topic ? "animate-spin" : ""} /> AI分析主题
                  </button>
                </div>
              ))}
              {!intelligenceBusy && !intelligence?.topics.length && (
                <div className="col-span-full px-4 py-12 text-center text-sm text-faint">当前资讯尚未匹配到预设主题。</div>
              )}
            </div>

            <div className="rounded-xl border border-line bg-card">
              <div className="flex items-center gap-2 border-b border-line px-4 py-3 font-semibold">
                <MessageSquareText className="size-4" /> 公开讨论热榜
              </div>
              <div className="max-h-[390px] overflow-auto row-list">
                {intelligence?.discussions.slice(0, 15).map((item) => (
                  <div key={`${item.rank}-${item.entity}`} className="flex items-center gap-3 px-4 py-2.5">
                    <span className="num w-5 text-xs text-faint">{item.rank}</span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-semibold">{item.entity}</div>
                      <div className="mt-0.5 text-[11px] text-faint">{item.topics.join(" · ") || item.source}</div>
                    </div>
                    <span className={`num text-xs font-semibold ${changeClass(item.sentiment_change)}`}>
                      {item.sentiment_change > 0 ? "+" : ""}{item.sentiment_change.toFixed(2)}
                    </span>
                  </div>
                ))}
                {!intelligenceBusy && !intelligence?.discussions.length && (
                  <div className="px-4 py-12 text-center text-sm text-faint">讨论榜暂不可用</div>
                )}
              </div>
            </div>
          </div>
          {!intelligence?.ai.configured && intelligence && (
            <div className="flex items-center gap-2 border-t border-line px-4 py-3 text-xs text-faint">
              <Sparkles className="size-4" /> 新闻和热度不需要AI；如需生成总结，请在 <span className="mono">services/api/.env</span> 配置
              <span className="mono">{intelligence.ai.missing_env}</span>，并选择对应的 <span className="mono">QUANTAGENT_LLM_PROVIDER</span>。
            </div>
          )}
        </Panel>

        <div className="grid gap-3 xl:grid-cols-[minmax(0,1.3fr)_minmax(340px,0.7fr)]">
          <Panel title="最新公开资讯" sub="标题归一化去重 · 正文仅保留短摘要 · 数据保留30天">
            <div className="max-h-[520px] overflow-auto row-list">
              {intelligence?.articles.slice(0, 30).map((article) => (
                <article key={`${article.source}-${article.title}`} className="px-4 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="pill">{article.source}</span>
                        <span className={`pill ${sentimentClass(article.sentiment)}`}>{article.sentiment}</span>
                        {article.topics.slice(0, 3).map((topic) => <span key={topic} className="pill is-brand">{topic}</span>)}
                      </div>
                      <div className="mt-2 font-semibold leading-5 text-foreground">{article.title}</div>
                      <div className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{article.summary}</div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 text-[11px] text-faint">
                      {article.published_at ? formatDateTime(article.published_at) : "发布时间未知"}
                      {article.url && (
                        <a className="icon-btn" href={article.url} target="_blank" rel="noreferrer" title="打开原文">
                          <ExternalLink />
                        </a>
                      )}
                    </div>
                  </div>
                </article>
              ))}
              {!intelligenceBusy && !intelligence?.articles.length && (
                <div className="px-4 py-12 text-center text-sm text-faint">最新资讯暂不可用</div>
              )}
            </div>
          </Panel>

          <Panel title={aiResult?.title ?? "按需AI分析"} sub={aiResult
            ? `${aiResult.provider} / ${aiResult.model} · ${aiResult.cached ? "缓存结果" : "本次生成"}`
            : "只有点击按钮时才调用API"}
          >
            {aiResult ? (
              <div className="px-4 py-4 text-sm leading-7 text-muted-foreground"><p className="mb-3 text-xs text-faint">NDX依据：{aiResult.analysis_reference?.analysis_id ?? "没有可读新快照"} · 数据日期 {aiResult.analysis_reference?.as_of_trade_date ?? "未知"}{aiResult.analysis_reference?.is_current_target === false ? " · 旧日观察，不是当前行情" : ""}</p><div className="whitespace-pre-wrap">{aiResult.content}</div></div>
            ) : (
              <div className="flex min-h-64 flex-col items-center justify-center gap-3 px-6 text-center text-sm text-faint">
                <Sparkles className="size-8" />
                <div>点击“生成今日总结”，或在某个热度主题上点击“AI分析主题”。</div>
                <div>程序负责行情、热度和新闻；AI只负责整理支持证据、反证和观察条件。</div>
              </div>
            )}
          </Panel>
        </div>
        </>}

        {visible("watchlist") && <>
        <NasdaqProducts />
        <Panel title="境内产品研究核查" sub="产品资料样板见上方；实时估值、股息率与盈利数据仍待接入"><div className="grid gap-4 p-4 text-sm leading-7 md:grid-cols-2"><div><h3 className="font-semibold">纳指QDII ETF</h3><p className="text-muted-foreground">区分跟踪指数、场内价格和基金净值；核对净值/IOPV日期、美元人民币汇率、溢折价口径、费用与买卖价差。中国白天的市价不能简单与陈旧美元指数比较。</p></div><div><h3 className="font-semibold">银行与红利</h3><p className="text-muted-foreground">将PB与ROE、分红来源和持续性共同观察，核查净息差、不良与拨备。高股息或低PB不是低风险保证；以下旧技术分仅用于价格状态观察。</p></div></div></Panel>
        <div className="grid gap-3 xl:grid-cols-[280px_minmax(0,1fr)]">
          <Panel title="自选分组" sub="数据保存在本机 MySQL">
            <div className="p-3">
              <form className="flex gap-2" onSubmit={createGroup}>
                <input
                  className="form-input h-9 min-w-0 flex-1"
                  value={groupName}
                  onChange={(event) => setGroupName(event.target.value)}
                  placeholder="新分组名称"
                  maxLength={64}
                />
                <button className="btn btn-primary h-9" disabled={busy || !groupName.trim()}>
                  <Plus />
                </button>
              </form>
              <div className="mt-3 flex flex-col gap-1">
                {groups.map((group) => (
                  <button
                    key={group.id}
                    type="button"
                    onClick={() => setActiveGroupId(group.id)}
                    className={`flex items-center justify-between rounded-lg px-3 py-2 text-left transition-colors ${
                      group.id === activeGroup?.id ? "bg-brand-soft text-brand-ink" : "text-muted-foreground hover:bg-hover"
                    }`}
                  >
                    <span className="truncate font-semibold">{group.name}</span>
                    <span className="pill num">{group.items.length}</span>
                  </button>
                ))}
                {!groups.length && (
                  <div className="px-3 py-8 text-center text-sm text-faint">先创建一个自选分组</div>
                )}
              </div>
            </div>
          </Panel>

          <Panel
            title={activeGroup?.name ?? "动态自选"}
            sub={marketResponse ? `行情日期 ${validSnapshots[0]?.trade_date ?? "—"} · 缓存 10 分钟` : "输入代码即可添加"}
            action={activeGroup ? (
              <div className="flex gap-1">
                <button
                  className="btn btn-secondary h-8"
                  onClick={() => void refreshMarket(activeGroup.id, true)}
                  disabled={marketBusy || !activeGroup.items.length}
                >
                  <RefreshCw className={marketBusy ? "animate-spin" : ""} /> 刷新行情
                </button>
                <button className="btn btn-ghost h-8 text-down" onClick={() => void deleteActiveGroup()}>
                  <Trash2 /> 删除分组
                </button>
              </div>
            ) : undefined}
          >
            <div className="p-3">
              <form className="grid gap-2 md:grid-cols-[160px_minmax(180px,1fr)_130px_auto]" onSubmit={addItem}>
                <input
                  className="form-input h-10"
                  value={symbol}
                  onChange={(event) => setSymbol(event.target.value.toUpperCase())}
                  placeholder="600036.SS"
                  maxLength={32}
                  disabled={!activeGroup}
                />
                <input
                  className="form-input h-10"
                  value={companyName}
                  onChange={(event) => setCompanyName(event.target.value)}
                  placeholder="名称（可选）"
                  maxLength={120}
                  disabled={!activeGroup}
                />
                <select
                  className="form-input h-10"
                  value={assetType}
                  onChange={(event) => setAssetType(event.target.value)}
                  disabled={!activeGroup}
                >
                  <option value="stock">A 股</option>
                  <option value="etf">场内 ETF</option>
                  <option value="index">指数</option>
                </select>
                <button className="btn btn-primary h-10" disabled={busy || !activeGroup || !symbol.trim()}>
                  <Plus /> 加入自选
                </button>
              </form>

              <div className="mt-3 overflow-x-auto rounded-[14px] border border-line">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th className="w-10"><span className="sr-only">排序</span></th>
                      <th>标的</th>
                      <th className="is-num">最新/涨跌</th>
                      <th>60 日趋势</th>
                      <th className="is-num">20 日</th>
                      <th>技术指标</th>
                      <th className="is-num">波动/回撤</th>
                      <th>趋势 / 参与 / 风险</th>
                      <th className="w-16"><span className="sr-only">操作</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeGroup?.items.map((item) => {
                      const snapshot = snapshots.get(item.id);
                      return <tr
                        key={item.id}
                        draggable
                        onDragStart={() => setDraggedItemId(item.id)}
                        onDragOver={(event) => event.preventDefault()}
                        onDrop={() => void dropOn(item.id)}
                      >
                        <td className="text-faint"><GripVertical className="size-4 cursor-grab" /></td>
                        <td>
                          <div className="font-semibold text-foreground">{item.name || item.symbol}</div>
                          {item.name && <div className="mono text-xs text-faint">{item.symbol}</div>}
                          <div className="mt-1 text-[11px] text-faint">{snapshot?.source ?? item.asset_type}</div>
                        </td>
                        <td className="is-num">
                          {snapshot?.error ? (
                            <span className="text-xs text-down" title={snapshot.error}>获取失败</span>
                          ) : (
                            <>
                              <div className="font-semibold text-foreground">{formatPrice(snapshot?.price)}</div>
                              <div className={`mt-1 text-xs font-semibold ${changeClass(snapshot?.change_percent)}`}>
                                {formatPercent(snapshot?.change_percent)}
                              </div>
                            </>
                          )}
                        </td>
                        <td>
                          <Sparkline points={snapshot?.sparkline} positive={(snapshot?.return60 ?? 0) >= 0} />
                        </td>
                        <td className={`is-num font-semibold ${changeClass(snapshot?.return20)}`}>
                          {formatPercent(snapshot?.return20)}
                        </td>
                        <td className="min-w-40 text-xs text-muted-foreground">
                          {snapshot && !snapshot.error ? (
                            <div className="grid gap-0.5">
                              <div><span className="text-faint">BOLL</span> {snapshot.bollinger_state} · {snapshot.bollinger_position?.toFixed(0) ?? "—"}%</div>
                              <div><span className="text-faint">KDJ</span> {snapshot.kdj_state} · {snapshot.kdj_k?.toFixed(0) ?? "—"}/{snapshot.kdj_d?.toFixed(0) ?? "—"}/{snapshot.kdj_j?.toFixed(0) ?? "—"}</div>
                              <div><span className="text-faint">RSI</span> {snapshot.rsi6?.toFixed(0) ?? "—"}/{snapshot.rsi14?.toFixed(0) ?? "—"}/{snapshot.rsi24?.toFixed(0) ?? "—"}</div>
                              <div><span className="text-faint">MACD</span> {snapshot.macd_state}</div>
                              <div><span className="text-faint">MA20/30/60</span> {formatPrice(snapshot.ma20)} / {formatPrice(snapshot.ma30)} / {formatPrice(snapshot.ma60)}</div>
                            </div>
                          ) : <span className="text-faint">—</span>}
                        </td>
                        <td className="is-num text-xs text-muted-foreground">
                          <div>波动 {formatPercent(snapshot?.volatility60, false)}</div>
                          <div className="mt-1">回撤 {formatPercent(snapshot?.max_drawdown120)}</div>
                          <div className="mt-1">ATR {formatPercent(snapshot?.atr14_percent, false)}</div>
                          <div className="mt-1">当前回撤 {formatPercent(snapshot?.risk?.current_drawdown120)}</div>
                          <div className="mt-1" title="不含当日的前60日最高价">前高 {formatPrice(snapshot?.risk?.previous_high60)}</div>
                        </td>
                        <td>
                          {snapshot && !snapshot.error ? (
                            <div>
                              <span
                                className={`pill ${snapshot.signal === "偏多" ? "is-down" : snapshot.signal === "偏空" ? "is-up" : ""}`}
                                title={`因子贡献：${Object.entries(snapshot.factor_scores ?? {}).map(([name, value]) => `${name} ${value >= 0 ? "+" : ""}${value}`).join("，")}。不构成投资建议`}
                              >
                                趋势{snapshot.signal} · {snapshot.score ?? "—"}
                              </span>
                              <div className="mt-2 text-xs text-muted-foreground">{snapshot.participation?.state ?? "量能数据不足"} · {snapshot.temperature ?? "温度数据不足"}</div>
                              <div className="mt-1 text-xs text-muted-foreground">{snapshot.trend?.phase}</div>
                              <div className="mt-1 text-xs text-warn" title={snapshot.risk?.reasons.join("；")}>回撤风险 {snapshot.risk?.level ?? "数据不足"}</div>
                              <div className="mt-1 max-w-44 truncate text-[11px] text-faint" title={[...(snapshot.reasons ?? []), ...(snapshot.risks ?? [])].join("；")}>
                                {snapshot.reasons?.[0] ?? snapshot.risks?.[0] ?? "等待指标"}
                              </div>
                            </div>
                          ) : <span className="text-faint">—</span>}
                        </td>
                        <td>
                          <button
                            className="icon-btn text-down"
                            title="移除标的"
                            onClick={() => void removeItem(item.id)}
                            disabled={busy}
                          >
                            <Trash2 />
                          </button>
                        </td>
                      </tr>;
                    })}
                  </tbody>
                </table>
                {activeGroup && !activeGroup.items.length && (
                  <div className="px-4 py-12 text-center text-sm text-faint">这个分组还没有标的</div>
                )}
                {!activeGroup && (
                  <div className="px-4 py-12 text-center text-sm text-faint">创建分组后即可动态添加标的</div>
                )}
              </div>
            </div>
            <div className="border-t border-line px-4 py-3 text-xs leading-5 text-faint">趋势分仅由均线结构（70%）与MACD确认（30%）组成；RSI、KDJ、BOLL不再重复加分。超买与回撤风险单独展示。趋势确认至少需要65根日线，均线/MACD存在滞后；量能不等于市场广度。分数与阈值为透明观察规则，尚未经历史胜率验证。</div>
          </Panel>
        </div>
        </>}
      </main>
      {selectedBoard && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSelectedBoard(null);
          }}
        >
          <section className="w-full max-w-4xl overflow-hidden rounded-2xl border border-line bg-card shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="board-leaders-title">
            <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
              <div>
                <div className="text-[11px] uppercase tracking-[0.08em] text-faint">{selectedBoard.kind === "industry" ? "行业" : "概念"} · 市场验证</div>
                <h2 id="board-leaders-title" className="mt-1 text-xl font-bold text-foreground">{selectedBoard.name} · 头部股票</h2>
                <p className="mt-1 text-xs text-muted-foreground">按可观察的成交、涨跌与换手排序，不等同于基本面评级或买入建议。</p>
              </div>
              <button className="icon-btn" type="button" onClick={() => setSelectedBoard(null)} title="关闭"><X /></button>
            </header>
            <div className="max-h-[min(68vh,620px)] overflow-auto">
              {boardLeadersBusy && <div className="px-5 py-14 text-center text-sm text-faint">正在读取板块成分股…</div>}
              {!boardLeadersBusy && boardLeadersError && <div className="m-5 rounded-xl border border-warn/40 bg-hover p-4 text-sm whitespace-pre-wrap text-warn">{boardLeadersError}</div>}
              {!boardLeadersBusy && !boardLeadersError && boardLeaders && (
                <>
                  <div className="flex flex-wrap items-center gap-2 border-b border-line px-5 py-3 text-xs text-faint">
                    <span>{boardLeaders.source}</span><span>·</span><span>排序方法：{boardLeaders.method}</span>
                  </div>
                  {!!boardLeaders.warnings.length && (
                    <div className="border-b border-warn/30 bg-hover px-5 py-3 text-xs leading-5 text-warn">
                      {boardLeaders.warnings.join(" ")}
                    </div>
                  )}
                  <table className="data-table">
                    <thead><tr><th className="w-12">排名</th><th>股票</th><th className="is-num">涨跌</th><th className="is-num">成交额</th><th className="is-num">换手</th><th className="is-num">PE / PB</th><th className="is-num">验证分</th><th>依据</th></tr></thead>
                    <tbody>
                      {boardLeaders.leaders.map((leader) => (
                        <tr key={leader.code}>
                          <td className="num text-faint">{leader.rank}</td>
                          <td><div className="font-semibold text-foreground">{leader.name}</div><div className="mono mt-1 text-[11px] text-faint">{leader.code} · {formatPrice(leader.price)}</div></td>
                          <td className={`is-num font-semibold ${changeClass(leader.change_percent)}`}>{formatPercent(leader.change_percent)}</td>
                          <td className="is-num">{formatAmount(leader.amount)}</td>
                          <td className="is-num">{leader.turnover == null ? "—" : `${leader.turnover.toFixed(2)}%`}</td>
                          <td className="is-num text-xs text-muted-foreground">{leader.pe == null ? "—" : leader.pe.toFixed(1)} / {leader.pb == null ? "—" : leader.pb.toFixed(2)}</td>
                          <td className="is-num"><span className="pill is-brand">{leader.validation_score.toFixed(0)}</span></td>
                          <td><div className="flex max-w-48 flex-wrap gap-1">{leader.reasons.map((reason) => <span className="pill" key={reason}>{reason}</span>)}</div></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!boardLeaders.leaders.length && <div className="px-5 py-12 text-center text-sm text-faint">暂未取得可用成分股数据。</div>}
                </>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

