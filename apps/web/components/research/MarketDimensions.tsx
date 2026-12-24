"use client";

import { useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import Panel from "@/components/Panel";
import DimensionExplorer from "@/components/research/DimensionExplorer";
import { researchApi, ResearchApiError } from "@/lib/research/api";
import type { AnalysisRun, HistoryCapabilities, MarketAnalysis } from "@/lib/research/types";

function timestamp(value?: string) { return value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) + " 北京时间" : "未知"; }

export default function MarketDimensions() {
  const [capabilities, setCapabilities] = useState<HistoryCapabilities | null>(null);
  const [snapshot, setSnapshot] = useState<MarketAnalysis | null>(null);
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [archiveId, setArchiveId] = useState("");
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
        const result = await researchApi<{ snapshot?: MarketAnalysis; run_id?: string }>("/analysis/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ symbol: "^NDX", include_breadth: false }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) });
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
      <div className="flex flex-wrap items-center gap-2"><button className="btn btn-primary h-9" disabled={busy || !enabled} onClick={() => void execute()}><RefreshCw className={busy ? "animate-spin" : ""} />{busy ? "分析处理中…" : "运行NDX分析"}</button>{busy && <button className="btn btn-secondary h-9" onClick={() => { request.current?.abort(); setBusy(false); setNotice("已停止页面等待，后端任务可能继续运行；没有强制取消行情请求。"); }}>停止等待</button>}<span className="rounded-full border border-line px-3 py-1 text-xs text-muted-foreground">当前可运行：趋势与风险</span></div>
      <p className="text-xs leading-5 text-faint">仅点击运行才发起计算，不调用AI。当前完整成分行情未通过验证，不自动下载全部成分。</p>
      {capabilities && !enabled && <p className="text-sm text-warn">分析模块未开启。请停止旧服务后使用统一的 start.bat 启动，并核对数据库迁移及后端配置。</p>}
      <div className="rounded-xl border border-line p-4 text-sm leading-7" data-testid="breadth-availability">
        <p className="font-medium">市场广度暂不可运行，不是你的操作问题</p>
        <p className="text-muted-foreground">{capabilities?.analysis?.breadth_availability?.message ?? "广度算法已完成，但完整成分行情未通过验证，生产分析尚未接入成分采集。"}</p>
        <details className="mt-2 text-xs text-muted-foreground"><summary className="cursor-pointer">为什么只有趋势和风险？</summary>
          <p className="mt-2">趋势、风险使用指数自身日线；广度需要逐只成分证券的历史行情。取得NDX指数行情不代表已取得成分行情，指数成交量也不能替代成分广度。</p>
          <p>尚需完成：</p><ul className="list-disc pl-5">{(capabilities?.analysis?.breadth_availability?.requirements ?? ["核验对应日期的完整成分名单", "核验拆股调整及连续历史价格", "接通采集、质量审计和归档，再核算覆盖率"]).map(item => <li key={item}>{item}</li>)}</ul>
          <p>当前有效覆盖率未知，不显示为0%。反复运行分析不会修复来源，也不会开始全量下载；旧版广度不用于补齐新评分。</p>
        </details>
      </div>
      {busy && <p role="status" className="text-sm text-muted-foreground">{run ? `阶段 ${run.stage} · ${run.completed}/${run.total}` : "正在提交请求…"}</p>}
      {notice && <p role="status" className="break-words text-sm text-warn">{notice}</p>}
      {error && <p role="alert" className="break-words text-sm text-warn">本次分析未成功：{error}</p>}
      {snapshot && <><div className="rounded-lg border border-line p-3 text-xs leading-6 text-muted-foreground"><p>数据日期 {snapshot.metadata.as_of_trade_date} · 计算 {timestamp(snapshot.metadata.computed_at)}</p><p>来源 {snapshot.metadata.source_refs.map(source => source.source).join("、") || "未知"} · {snapshot.cached ? "缓存读取" : "本次结果"} · {snapshot.persistence_status === "stored_mysql" ? "已归档MySQL" : "仅内存，未归档"}</p>{snapshot.metadata.source_refs.map((source, index) => <p key={index}>采集 {timestamp(source.fetched_at)} · 价格口径 {source.price_basis}</p>)}{(snapshot.archive_view || snapshot.is_current_target === false) && <p className="text-warn">{snapshot.archive_note ?? "该结果未匹配当前期待交易日，不是最新行情。"}</p>}<p className="text-warn">{labels.join("；")}。不提供综合分或自动买卖建议。</p></div></>}
      <DimensionExplorer snapshot={snapshot} />
      <p className="text-xs leading-5 text-faint">80%覆盖率只是工程数据可用性门槛，不代表统计意义上的充分代表性。当前广度不可用；证券、发行人和多股本数量均不能从不完整结果推测。</p>
      {snapshot && <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">查看来源批次、版本与计算参数</summary><div className="mt-3 space-y-2 break-all"><p>分析ID {snapshot.analysis_id ?? "未归档"}</p><p>输入批次 {snapshot.metadata.input_batch_id ?? "未归档"}</p><p>输入哈希 {snapshot.metadata.input_hash}</p><p>配置哈希 {snapshot.metadata.config_hash}</p><p>质量版本 {snapshot.metadata.quality_version} · 状态 {snapshot.metadata.quality.status}</p><pre className="max-h-72 overflow-y-auto whitespace-pre-wrap break-all rounded-lg bg-hover p-3 text-[10px]">{JSON.stringify({ algorithms: snapshot.metadata.algorithm_manifest, params: snapshot.metadata.params }, null, 2)}</pre></div></details>}
      <div className="flex flex-wrap gap-2"><input className="form-input h-9 min-w-0 flex-1" aria-label="分析快照ID" placeholder="输入32位分析快照ID查看固定归档" maxLength={32} value={archiveId} onChange={event => setArchiveId(event.target.value)} /><button className="btn btn-secondary h-9" disabled={busy || !enabled || !/^[a-f0-9]{32}$/.test(archiveId)} onClick={() => void execute(true)}>查看分析归档</button></div>
    </div>
  </Panel>;
}
