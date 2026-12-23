"use client";

import { useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import Panel from "@/components/Panel";
import { researchApi, ResearchApiError } from "@/lib/research/api";
import type { AnalysisDimension, AnalysisRun, HistoryCapabilities, MarketAnalysis } from "@/lib/research/types";

const REASONS: Record<string, string> = {
  b0_constituent_adjustment_and_source_verification_pending: "完整成分行情及拆股调整口径尚未通过验证，暂不提供指数广度评分。",
  not_requested_no_constituent_download: "本次未请求广度，没有下载成分股行情。",
  history_quality_not_passed: "行情质量未通过", insufficient_250_contiguous_sessions: "不足250个连续有效交易日",
  required_indicator_unavailable: "必要指标不可用", expected_target_date_mismatch: "期待交易日不匹配",
  latest_complete_date_mismatch: "最新完整行情未到目标日", quality_version_unverified_or_mismatched: "质量规则版本未确认",
};
const METRICS: Record<string, string> = { close: "收盘", ma20: "MA20", ma60: "MA60", ma120: "MA120", slope_ma20_5_pct: "MA20五日斜率", slope_ma60_5_pct: "MA60五日斜率", slope_ma120_5_pct: "MA120五日斜率", return5_pct: "5日收益", return20_pct: "20日收益", return60_pct: "60日收益", macd_dif: "MACD DIF", macd_dea: "MACD DEA", macd_histogram: "MACD柱体", dif_close_pct: "DIF / 收盘价", rsi14_wilder: "RSI14 · Wilder", atr14_wilder: "ATR14 · Wilder", atr14_pct: "ATR / 价格", hv20_pct: "20日年化波动", hv60_pct: "60日年化波动（观察）", deviation_ma20_pct: "偏离MA20", drawdown120_pct: "距120日高点回撤" };
const GROUPS: Record<string, string> = { structure: "均线结构", slope: "均线斜率", macd: "MACD确认", returns: "周期收益", heat: "上行拥挤", volatility: "波动", drawdown: "回撤" };
function number(value?: number | null) { return value == null || !Number.isFinite(value) ? "—" : value.toFixed(2); }
function timestamp(value?: string) { return value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) + " 北京时间" : "未知"; }

function DimensionCard({ title, subtitle, dimension, risk = false }: { title: string; subtitle: string; dimension?: AnalysisDimension; risk?: boolean }) {
  return <article className="min-w-0 rounded-xl border border-line p-4">
    <h3 className="font-semibold">{title}</h3><p className="mt-1 text-xs text-faint">{subtitle}</p>
    <div className="mt-4 flex items-baseline gap-3"><strong className={`text-3xl tabular-nums ${risk && (dimension?.score ?? 0) >= 65 ? "text-warn" : "text-foreground"}`}>{number(dimension?.score)}</strong><span className="text-xs text-muted-foreground">{dimension?.score != null ? `${dimension.state ?? "规则评分"} / 100` : "暂不可用"}</span></div>
    <p className="mt-2 text-xs leading-5 text-faint">{risk ? "Risk越高表示观察风险越高，不代表未来亏损概率。" : "透明规则评分，未经预测能力验证。"}</p>
    {dimension?.reasons?.map(reason => <p key={reason} className="mt-2 break-words text-xs leading-5 text-warn">{REASONS[reason] ?? reason}</p>)}
    {!!dimension?.metrics && <details className="mt-4 text-xs"><summary className="cursor-pointer text-muted-foreground">展开原始指标与公式 · {title.split(" ")[0]}</summary><div className="mt-3 max-h-[36rem] space-y-3 overflow-y-auto pr-1">
      {Object.entries(dimension.metrics).sort(([left], [right]) => Object.keys(METRICS).indexOf(left) - Object.keys(METRICS).indexOf(right)).map(([key, metric]) => <div key={key} className="border-t border-line pt-2 leading-5"><div className="flex flex-wrap justify-between gap-1"><span>{METRICS[key] ?? key}</span><strong className="tabular-nums">{number(metric.value)}{metric.unit.includes("percent") ? "%" : ""}</strong></div><p className="text-faint">所需 {metric.required_sessions} 日 / 连续有效 {metric.contiguous_valid_sessions} 日{metric.provisional_seed ? " · 递推预热不足，仅观察" : ""}</p><p className="text-faint">窗口起始 {metric.window_start ?? "不足"}</p><code className="block break-words text-[10px] text-faint">{metric.formula}</code></div>)}
      <p className="break-words font-mono text-[10px] text-faint">{dimension.formula}</p>
      {dimension.components?.map(group => <div className="border-t border-line pt-2" key={group.name}><p>{GROUPS[group.name] ?? group.name} · 权重 {number(group.weight * 100)}% · 贡献 {number(group.contribution_points)} 分</p><p className="break-words font-mono text-[10px] text-faint">{group.formula}</p><pre className="whitespace-pre-wrap break-all text-[10px] text-faint">{JSON.stringify(group.terms, null, 2)}</pre></div>)}
      {dimension.macd_observations && <div className="border-t border-line pt-2"><p>MACD观察（不增加权重）</p><p className="text-faint">数值变化 {dimension.macd_observations.histogram_change_direction === "up" ? "上升" : dimension.macd_observations.histogram_change_direction === "down" ? "下降" : "持平"}，连续 {dimension.macd_observations.same_direction_sessions ?? 0} 日{dimension.macd_observations.negative_bar_narrowing ? " · 负柱收窄" : ""}</p><p className="text-faint">{dimension.macd_observations.note}</p>{dimension.macd_observations.histogram_changes?.map(item => <div key={item.trade_date}>{item.trade_date} · 柱体差值 {number(item.delta)}</div>)}</div>}
      <p className="break-all text-faint">算法 {dimension.algorithm_version ?? "未计算"}</p>
    </div></details>}
  </article>;
}

export default function MarketDimensions() {
  const [capabilities, setCapabilities] = useState<HistoryCapabilities | null>(null);
  const [snapshot, setSnapshot] = useState<MarketAnalysis | null>(null);
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [archiveId, setArchiveId] = useState("");
  const [includeBreadth, setIncludeBreadth] = useState(false);
  const request = useRef<AbortController | null>(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    void (async () => {
      try {
        const status = await researchApi<HistoryCapabilities>("/capabilities", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) });
        if (!controller.signal.aborted) setCapabilities(status);
        if (status.analysis?.enabled) {
          try { const latest = await researchApi<MarketAnalysis>("/analysis/latest", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) }); if (!controller.signal.aborted && !request.current) setSnapshot(latest); }
          catch (failure) { if (!(failure instanceof ResearchApiError && failure.status === 404)) throw failure; }
        }
      } catch (failure) { if (!controller.signal.aborted && !request.current) setError(failure instanceof Error ? failure.message : "分析状态读取失败"); }
    })();
    return () => { mounted.current = false; controller.abort(); request.current?.abort(); };
  }, []);

  async function waitForRun(runId: string, signal: AbortSignal) {
    const stopAt = Date.now() + 330000;
    while (!signal.aborted && Date.now() < stopAt) {
      const state = await researchApi<AnalysisRun>(`/analysis/runs/${encodeURIComponent(runId)}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]) });
      if (signal.aborted) return;
      setRun(state);
      if (state.status === "failed") throw new Error(`${state.error?.message ?? "任务失败"}${state.error?.attempts?.length ? "；来源：" + state.error.attempts.map(item => `${item.source} ${item.status}`).join("、") : ""}`);
      if (["succeeded", "partial"].includes(state.status)) {
        if (!state.snapshot) throw new Error("任务结束但没有返回分析结果");
        setSnapshot(state.snapshot); return;
      }
      await new Promise<void>((resolve) => {
        const done = () => { clearTimeout(timer); signal.removeEventListener("abort", done); resolve(); };
        const timer = setTimeout(done, 1500); signal.addEventListener("abort", done, { once: true });
      });
    }
    if (!signal.aborted) throw new Error("页面等待已结束；后端任务可能仍在运行，可稍后读取最近结果。");
  }

  async function execute(archive = false) {
    request.current?.abort();
    const controller = new AbortController(); request.current = controller;
    setBusy(true); setError(""); setNotice(""); setSnapshot(null); setRun(null);
    try {
      if (archive) {
        const archived = await researchApi<MarketAnalysis>(`/analysis/snapshots/${encodeURIComponent(archiveId)}`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) });
        if (!controller.signal.aborted) setSnapshot(archived);
      } else {
        const result = await researchApi<{ snapshot?: MarketAnalysis; run_id?: string }>("/analysis/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ symbol: "^NDX", include_breadth: includeBreadth }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) });
        if (controller.signal.aborted) return;
        if (result.snapshot) setSnapshot(result.snapshot);
        else if (result.run_id) await waitForRun(result.run_id, controller.signal);
        else throw new Error("服务器未返回任务或分析结果");
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        if (failure instanceof ResearchApiError && failure.status === 409) setNotice("已有其他分析正在运行，请稍后重试。");
        else setError(failure instanceof Error ? failure.message : "市场分析失败");
      }
    } finally { if (mounted.current && request.current === controller) setBusy(false); }
  }

  const trend = snapshot?.trend.score, breadth = snapshot?.breadth.score, risk = snapshot?.risk.score;
  const labels: string[] = [];
  if (snapshot) {
    if (trend != null) labels.push(trend >= 65 ? "指数趋势偏强" : trend <= 35 ? "指数趋势偏弱" : "趋势处于过渡");
    if (breadth != null && trend != null) labels.push(breadth >= 65 ? "成分参与较广" : breadth <= 35 ? "成分参与偏弱" : "成分表现分化");
    if (risk != null) labels.push(risk >= 65 ? "观察风险偏高" : risk <= 35 ? "当前风险特征较低" : "风险特征中等");
    if (trend == null || breadth == null || risk == null) labels.push("联合判断不完整：缺少可用维度");
  }
  const enabled = capabilities?.analysis?.enabled;
  return <Panel title="NDX三维市场分析" sub="趋势 · 参与广度 · 风险独立观察，不合成买卖信号">
    <div className="space-y-4 p-4" data-testid="market-dimensions">
      <div className="flex flex-wrap items-center gap-2"><button className="btn btn-primary h-9" disabled={busy || !enabled} onClick={() => void execute()}><RefreshCw className={busy ? "animate-spin" : ""} />{busy ? "分析处理中…" : "运行NDX分析"}</button>{busy && <button className="btn btn-secondary h-9" onClick={() => { request.current?.abort(); setBusy(false); setNotice("已停止页面等待，后端任务可能继续运行；没有强制取消行情请求。"); }}>停止等待</button>}<label className="flex items-center gap-2 text-xs text-muted-foreground"><input type="checkbox" checked={includeBreadth} disabled={busy} onChange={event => setIncludeBreadth(event.target.checked)} />同时检查广度状态（来源仍受限）</label></div>
      <p className="text-xs leading-5 text-faint">仅点击运行才发起计算，不调用AI。当前完整成分行情未通过验证，不自动下载全部成分。</p>
      {capabilities && !enabled && <p className="text-sm text-warn">分析模块未开启。请使用已迁移的后端并通过 -MarketAnalysis 启动；原有研究功能仍可使用。</p>}
      {busy && <p role="status" className="text-sm text-muted-foreground">{run ? `阶段 ${run.stage} · ${run.completed}/${run.total}` : "正在提交请求…"}</p>}
      {notice && <p role="status" className="break-words text-sm text-warn">{notice}</p>}
      {error && <p role="alert" className="break-words text-sm text-warn">本次分析未成功：{error}</p>}
      {snapshot && <><div className="rounded-lg border border-line p-3 text-xs leading-6 text-muted-foreground"><p>数据日期 {snapshot.metadata.as_of_trade_date} · 计算 {timestamp(snapshot.metadata.computed_at)}</p><p>来源 {snapshot.metadata.source_refs.map(source => source.source).join("、") || "未知"} · {snapshot.cached ? "缓存读取" : "本次结果"} · {snapshot.persistence_status === "stored_mysql" ? "已归档MySQL" : "仅内存，未归档"}</p>{snapshot.metadata.source_refs.map((source, index) => <p key={index}>采集 {timestamp(source.fetched_at)} · 价格口径 {source.price_basis}</p>)}{(snapshot.archive_view || snapshot.is_current_target === false) && <p className="text-warn">{snapshot.archive_note ?? "该结果未匹配当前期待交易日，不是最新行情。"}</p>}<p className="text-warn">{labels.join("；")}。不提供综合分或自动买卖建议。</p></div></>}
      <div className="grid items-start gap-3 lg:grid-cols-3"><DimensionCard title="Trend 趋势" subtitle="均线结构、斜率、MACD与周期收益" dimension={snapshot?.trend} /><DimensionCard title="Breadth 广度" subtitle="当前成分证券参与程度" dimension={snapshot?.breadth} /><DimensionCard title="Risk 风险" subtitle="拥挤、波动与回撤压力" dimension={snapshot?.risk} risk /></div>
      <p className="text-xs leading-5 text-faint">80%覆盖率只是工程数据可用性门槛，不代表统计意义上的充分代表性。当前广度不可用；证券、发行人和多股本数量均不能从不完整结果推测。</p>
      {snapshot && <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">查看来源批次、版本与计算参数</summary><div className="mt-3 space-y-2 break-all"><p>分析ID {snapshot.analysis_id ?? "未归档"}</p><p>输入批次 {snapshot.metadata.input_batch_id ?? "未归档"}</p><p>输入哈希 {snapshot.metadata.input_hash}</p><p>配置哈希 {snapshot.metadata.config_hash}</p><p>质量版本 {snapshot.metadata.quality_version} · 状态 {snapshot.metadata.quality.status}</p><pre className="max-h-72 overflow-y-auto whitespace-pre-wrap break-all rounded-lg bg-hover p-3 text-[10px]">{JSON.stringify({ algorithms: snapshot.metadata.algorithm_manifest, params: snapshot.metadata.params }, null, 2)}</pre></div></details>}
      <div className="flex flex-wrap gap-2"><input className="form-input h-9 min-w-0 flex-1" aria-label="分析快照ID" placeholder="输入32位分析快照ID查看固定归档" maxLength={32} value={archiveId} onChange={event => setArchiveId(event.target.value)} /><button className="btn btn-secondary h-9" disabled={busy || !enabled || !/^[a-f0-9]{32}$/.test(archiveId)} onClick={() => void execute(true)}>查看分析归档</button></div>
    </div>
  </Panel>;
}
