"use client";

import { useCallback, useEffect, useState } from "react";
import { Database, RefreshCw, ShieldAlert } from "lucide-react";
import Panel from "@/components/Panel";
import { researchApi } from "@/lib/research/api";
import type { HistoryCapabilities, HistoryProvenance, HistoryQuality, QualityResult, SourceAttempt } from "@/lib/research/types";

const QUALITY_LABELS = { pass: "规则内检查通过", degraded: "数据已降级", unavailable: "数据不可用" };
const ISSUE_LABELS: Record<string, string> = {
  missing_sessions: "缺失交易日", conflicting_duplicates: "同日价格冲突", invalid_ohlc: "非法OHLC",
  unexpected_sessions: "非预期交易日", stale_history: "行情未更新至期待日期", invalid_dates: "日期无法识别",
  extreme_return_pending_review: "极端涨跌待复核", repeated_close_pending_review: "连续同价待复核",
  cross_source_difference_pending_review: "跨源价格分歧待复核",
};

function stamp(value?: string) {
  if (!value) return "未提供";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value;
  return `${new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "medium", hour12: false }).format(parsed)} 北京时间`;
}

export function DataQualitySummary({ quality, provenance, source, cached, attempts }: {
  quality?: HistoryQuality; provenance?: HistoryProvenance; source?: string; cached?: boolean; attempts?: SourceAttempt[];
}) {
  if (!quality) return <div className="mt-3 border-t border-line pt-2 text-[11px] leading-5 text-faint">来源 {source ?? "Yahoo Finance / 新浪备用（旧路径）"} · 未进行2.0完整性审计</div>;
  const actualSource = provenance?.source_refs[0];
  const dates = Array.from(new Set([...quality.missing_sessions, ...quality.conflicting_duplicate_dates, ...quality.invalid_ohlc_dates]));
  return (
    <details className="mt-3 border-t border-line pt-2 text-xs leading-6">
      <summary className="cursor-pointer text-muted-foreground"><span className={quality.status === "pass" ? "text-foreground" : "text-warn"}>{QUALITY_LABELS[quality.status]}</span><span className="ml-2">{actualSource?.source ?? source ?? "来源未知"} · {cached ? "缓存" : "本次读取"}</span></summary>
      <div className="mt-2 space-y-2 break-words text-muted-foreground">
        <div>最近完整日 {quality.last_complete_trade_date ?? "无"} / 期待完整日 {quality.expected_trade_date ?? "无"}<br />采集 {stamp(actualSource?.fetched_at)}<br />计算 {stamp(provenance?.computed_at)}</div>
        <div>有效 {quality.complete_valid_sessions}/{quality.expected_sessions} · 覆盖 {quality.coverage == null ? "未知" : `${quality.coverage.toFixed(2)}%`}<br />末端连续 {quality.tail_contiguous_sessions} 日 · MA120预热{quality.ma120_sufficient ? "足够" : "不足"}</div>
        {!!quality.issues.length && <div className="text-warn">{quality.issues.map((issue) => ISSUE_LABELS[issue] ?? issue).join("；")}</div>}
        <div>缺失 {quality.missing_sessions.length} 日；冲突 {quality.conflicting_duplicate_dates.length} 日；OHLC异常 {quality.invalid_ohlc_dates.length} 日；排除未完成 {quality.excluded_incomplete_dates.length} 日；去重 {quality.exact_duplicate_count} 行。</div>
        {!!dates.length && <div className="max-h-24 overflow-y-auto text-warn">相关日期：{dates.join("、")}</div>}
        {!!attempts?.length && <div>来源尝试：{attempts.map((attempt) => <div key={attempt.source}>{attempt.source}：{attempt.status}{attempt.error ? ` · ${attempt.error}` : ""}</div>)}</div>}
        <div>日历库 {quality.calendar.package_version} · 官方核对年份 {quality.calendar.official_verified_years?.join("、") || "尚未核对"}<br />{quality.calendar.mapping_note}</div>
        <div>{actualSource?.volume_semantics ?? "指数成交量不等于成分股总量，不能推断净流入。"}</div>
        {provenance && <>
          <div>价格口径 {actualSource?.price_basis ?? "price_index"} · {provenance.persistence_status === "stored_mysql" ? "已归档MySQL" : "仅内存，未持久化"}</div>
          <div className="break-all font-mono text-[10px]">批次 {provenance.batch_id ?? "未归档"}<br />数据版本 {provenance.data_hash}<br />质量版本 {provenance.quality_version}<br />配置摘要 {provenance.config_hash}</div>
          <details><summary className="cursor-pointer">查看本次计算参数</summary><pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-hover p-2 text-[11px]">{JSON.stringify(provenance.params, null, 2)}</pre></details>
        </>}
        <p className="text-faint">规则内通过不等于价格已独立核验；Yahoo仍未验证，此处不提供预测评分。</p>
      </div>
    </details>
  );
}

export default function DataQuality() {
  const [capabilities, setCapabilities] = useState<HistoryCapabilities | null>(null);
  const [symbol, setSymbol] = useState("^NDX");
  const [result, setResult] = useState<QualityResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [batchId, setBatchId] = useState("");
  const refreshCapabilities = useCallback(async () => {
    try { setCapabilities(await researchApi<HistoryCapabilities>("/capabilities")); setError(""); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "无法读取质量模块状态"); }
  }, []);
  useEffect(() => { void refreshCapabilities(); }, [refreshCapabilities]);

  async function queryQuality(archive = false) {
    setBusy(true); setError(""); setResult(null);
    try {
      const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
      const value = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
      const end = `${value("year")}-${value("month")}-${value("day")}`;
      const startDate = new Date(`${end}T12:00:00Z`);
      startDate.setUTCFullYear(startDate.getUTCFullYear() - 2);
      const params = new URLSearchParams({ symbol, start: startDate.toISOString().slice(0, 10), end });
      const response = await researchApi<QualityResult>(archive ? `/market/history/batches/${encodeURIComponent(batchId)}` : `/market/data-quality?${params}`);
      if (response.failure) throw new Error(`${response.archive_note}；${response.attempts.map((attempt) => `${attempt.source}: ${attempt.error ?? attempt.status}`).join("；")}`);
      setResult(response);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "质量查询失败"); }
    finally { setBusy(false); }
  }

  return (
    <Panel title="指数数据质量与来源" sub="按需查看NDX / IXIC · 无AI调用 · 历史归档与当前行情分开展示" action={<button className="btn btn-secondary h-8" onClick={() => void refreshCapabilities()}><RefreshCw />检查模块状态</button>}>
      <div className="space-y-4 p-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><ShieldAlert className="size-4" /><span>质量模块：{capabilities ? capabilities.enabled ? "已开启" : "未开启" : "读取中"}</span><Database className="ml-2 size-4" /><span>持久化：{capabilities?.persistence?.status ?? "未知"}</span></div>
        {capabilities && !capabilities.enabled && <p className="text-sm leading-6 text-faint">当前保留旧行情路径。启用质量模块需设置后端 RESEARCH_V2_ENABLED=true 并重启；归档需先显式迁移，再设置 RESEARCH_HISTORY_PERSISTENCE_ENABLED=true。页面不会修改配置或执行DDL。</p>}
        <div className="flex flex-wrap gap-2"><select aria-label="质量查询指数" className="form-input h-9" value={symbol} disabled={busy} onChange={(event) => { setSymbol(event.target.value); setResult(null); }}><option value="^NDX">纳斯达克100 · ^NDX</option><option value="^IXIC">纳斯达克综合指数 · ^IXIC</option></select><button className="btn btn-primary h-9" disabled={busy || !capabilities?.enabled} onClick={() => void queryQuality()}><RefreshCw className={busy ? "animate-spin" : ""} />{busy ? "读取中…" : "检查近2年数据质量"}</button></div>
        {capabilities?.persistence?.enabled && <div className="flex flex-wrap gap-2"><input className="form-input h-9 min-w-56 flex-1" aria-label="历史批次ID" placeholder="粘贴32位归档批次ID" maxLength={32} value={batchId} onChange={(event) => setBatchId(event.target.value)} /><button className="btn btn-secondary h-9" disabled={busy || !capabilities.enabled || !/^[a-f0-9]{32}$/.test(batchId)} onClick={() => void queryQuality(true)}>查看固定归档</button></div>}
        {error && <p role="alert" className="break-words text-sm text-warn">{error}</p>}
        {result && <div className="rounded-xl border border-line p-4"><div className="font-semibold">{result.instrument.name} · {result.instrument.symbol}</div>{result.archive_view && <p className="mt-2 text-sm text-warn">{result.archive_note}</p>}<p className="mt-2 text-xs text-muted-foreground">{result.provenance.requested_range.start} 至 {result.provenance.requested_range.end} · {result.cached ? "缓存读取" : "本次查询"} · 跨源核验 {result.cross_source.status === "matched_within_tolerance" ? "本批次容差内一致" : "未完成独立价格确认"}</p><DataQualitySummary quality={result.quality} provenance={result.provenance} cached={result.cached} attempts={result.attempts} /></div>}
        <p className="text-[11px] leading-5 text-faint">校验OHLC、冲突、交易日、未完成K线、缺口与预热。2026/2027官方日历已对照，其余历史年份有核验限制。价格指数不等同ETF或总回报。</p>
      </div>
    </Panel>
  );
}
