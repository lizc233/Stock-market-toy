"use client";

import { useEffect, useRef, useState } from "react";
import Panel from "@/components/Panel";
import { researchApi } from "@/lib/research/api";

type Outcome = { available: boolean; return_pct?: number; mae_pct?: number; mfe_pct?: number; max_drawdown_pct?: number; end_date?: string };
type Feature = { date: string; close: number; trend: number; risk: number; window_start: string; input_hash: string;
  metrics: Record<string, { value: number | null; formula: string; available: boolean }>; components: unknown; macd_observations: unknown };
type Distribution = { count: number; mean: number | null; median: number | null; positive_pct: number | null; std: number | null;
  min: number | null; max: number | null; p10: number | null; p90: number | null; mean_mae: number | null; mean_mfe: number | null; worst_mdd: number | null };
type Term = Distribution & { small_sample: boolean; nonoverlap_offsets: Array<Distribution & { offset: number }>; unavailable_count: number };
type HistoricalReport = {
  study_id: string; anchor: Feature; anchor_is_report_end: boolean; rolling: Feature[];
  metadata: { data_start: string; data_end: string; score_start: string; score_end: string; feature_count: number; source_sessions: number;
    parent_batch_id: string; parent_data_hash: string; source_refs: unknown; calendar: { official_verified_years?: number[] };
    manifest: unknown; formulas: unknown; quality: unknown; config: unknown };
  matches: Array<{ date: string; close: number; trend: number; risk: number; distance: number; outcomes: Record<string, Outcome> }>;
  match_distributions: Record<string, Distribution>;
  similarity: { past_feature_count: number; candidate_count: number; selected_count: number; minimum_separation_sessions: number; warning: string; weights: unknown; scales: unknown };
  summary: Record<string, { observation_count: number; episodes: number; years: string[]; horizons: Record<string, Term> }>;
  cases: Array<{ name: string; start: string; end: string; available: boolean; question: string; reason: string }>;
  warnings: string[];
};
type Run = { run_id: string; status: string; stage: string; completed: number; total: number; study_id?: string; error?: string };
const number = (value?: number | null, suffix = "") => value == null ? "—" : `${value.toFixed(2)}${suffix}`;

function Sparkline({ rows, field, label, color }: { rows: Feature[]; field: "trend" | "risk" | "close"; label: string; color: string }) {
  const values = rows.map(row => row[field]);
  const low = field === "close" ? Math.min(...values) : 0;
  const high = field === "close" ? Math.max(...values) : 100;
  const point = (value: number, index: number) => `${12 + index / Math.max(1, values.length - 1) * 296},${88 - (value - low) / (high - low || 1) * 70}`;
  return <div className="min-w-0 rounded-xl border border-line p-4"><div className="flex items-center justify-between gap-2"><h3 className="text-sm font-medium">{label}</h3><span className="font-mono text-lg">{number(values.at(-1))}</span></div>
    <svg viewBox="0 0 320 110" role="img" aria-label={`${label}，${rows[0]?.date}至${rows.at(-1)?.date}，${values.length}个交易日`} className="mt-2 w-full"><path d="M12 88H308" stroke="currentColor" opacity=".15" /><polyline fill="none" stroke={color} strokeWidth="2.5" points={values.map(point).join(" ")} /><text x="12" y="106" fill="currentColor" opacity=".6" fontSize="10">{number(low)}</text><text x="306" y="14" textAnchor="end" fill="currentColor" opacity=".6" fontSize="10">{number(high)}</text></svg>
    <p className="text-xs text-muted-foreground">{field === "close" ? "指数点 · 纵轴按区间缩放" : "规则分 · 纵轴固定0–100"}</p></div>;
}

export default function HistoricalStudy() {
  const [report, setReport] = useState<HistoricalReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [tab, setTab] = useState("rolling");
  const [date, setDate] = useState("");
  const [horizon, setHorizon] = useState("20");
  const active = useRef<AbortController | null>(null);
  const initialRead = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    initialRead.current = controller;
    void researchApi<HistoricalReport>("/studies/ndx/latest", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) })
      .then(result => { if (!controller.signal.aborted && !active.current) { setReport(result); setDate(result.anchor.date); } })
      .catch(failure => { if (!controller.signal.aborted && !active.current && failure.status !== 404) setError(failure.message); });
    return () => { controller.abort(); active.current?.abort(); active.current = null; };
  }, []);

  async function operate(mode: "run" | "latest" | "date") {
    initialRead.current?.abort();
    active.current?.abort();
    const controller = new AbortController(); active.current = controller;
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(300000)]);
    setBusy(true); setError(""); setNotice(""); setRun(null);
    const prior = report;
    setReport(null);
    try {
      let path = "/studies/ndx/latest";
      if (mode === "run") {
        let state = await researchApi<Run>("/studies/ndx/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", signal });
        while (!["succeeded", "failed"].includes(state.status)) {
          if (signal.aborted) throw new Error("等待结束");
          setRun(state);
          await new Promise<void>(resolve => {
            const finish = () => { clearTimeout(timer); signal.removeEventListener("abort", finish); resolve(); };
            const timer = setTimeout(finish, 1500); signal.addEventListener("abort", finish, { once: true });
          });
          state = await researchApi<Run>(`/studies/ndx/runs/${state.run_id}`, { signal });
        }
        if (state.status === "failed" || !state.study_id) throw new Error(state.error ?? "研究生成失败");
        path = `/studies/ndx/reports/${state.study_id}`;
      } else if (mode === "date") {
        if (!prior) throw new Error("请先读取或生成研究");
        path = `/studies/ndx/reports/${prior.study_id}?anchor_date=${encodeURIComponent(date)}`;
      }
      const result = await researchApi<HistoricalReport>(path, { signal });
      if (!signal.aborted) { setReport(result); setDate(result.anchor.date); }
    } catch (failure) {
      if (!controller.signal.aborted) setError(signal.aborted ? "页面等待超时，后台可能继续运行；稍后读取已保存研究。" : failure instanceof Error ? failure.message : "历史研究失败");
    } finally {
      if (active.current === controller) { setBusy(false); active.current = null; }
    }
  }

  const first = report?.rolling[0], last = report?.rolling.at(-1);
  const baseline = report?.summary["全样本"].horizons[horizon];
  return <Panel title="历史市场研究" sub="滚动观察 · 相似情景 · 全样本对照 · 固定版本归档">
    <div className="space-y-5 p-4 sm:p-5" data-testid="historical-study">
      <div className="flex flex-wrap gap-2"><button className="btn btn-primary h-9" disabled={busy} onClick={() => void operate("run")}>生成 / 更新历史档案</button><button className="btn btn-secondary h-9" disabled={busy} onClick={() => void operate("latest")}>读取已保存研究</button>{busy && <button className="btn btn-secondary h-9" onClick={() => { active.current?.abort(); setBusy(false); setNotice("已停止页面等待，后台计算可能继续；稍后读取已保存研究。"); }}>停止等待</button>}</div>
      <p className="text-xs leading-6 text-muted-foreground">生成时只读取MySQL中已存合格NDX价格指数批次，不抓取新行情、不调用AI。研究包保存在本机output目录。最新报告指最近生成的档案，不保证匹配今天。</p>
      {busy && <p role="status" className="text-sm">{run ? `阶段 ${run.stage} · ${run.completed}/${run.total}` : "正在读取或提交…"}</p>}
      {notice && <p role="status" className="text-sm text-warn">{notice}</p>}
      {error && <p role="alert" className="break-words rounded-lg border border-warn/30 p-3 text-sm text-warn">{error}</p>}
      {!report && !busy && !error && <p className="rounded-xl border border-line p-5 text-sm leading-7 text-muted-foreground">尚未生成历史档案。先保留完整逐日指标和后续结果，再比较历史；经典事件不会由AI补写成既定结论。</p>}
      {report && <>
        <div className="rounded-xl border border-line bg-hover/30 p-4 text-sm leading-7"><p>行情 {report.metadata.data_start}—{report.metadata.data_end} · {report.metadata.source_sessions}个交易日</p><p>250日预热后，评分 {report.metadata.score_start}—{report.metadata.score_end} · {report.metadata.feature_count}日</p><p className="text-warn">当前观察日 {report.anchor.date} · 历史重建档案，非当时发布记录。官方日历已核对年份：{report.metadata.calendar.official_verified_years?.join("、") || "未提供"}，其他年份仍待核查。</p></div>
        <div className="flex flex-wrap items-center gap-2"><label className="text-xs" htmlFor="study-anchor">观察日期</label><input id="study-anchor" aria-label="历史观察日期" type="date" className="form-input h-9" min={report.metadata.score_start} max={report.metadata.score_end} value={date} onChange={event => setDate(event.target.value)} /><button className="btn btn-secondary h-9" disabled={busy || !date} onClick={() => void operate("date")}>切换观察日</button><span className="text-xs text-muted-foreground">检索只使用观察日以前的数据与已成熟结果；不可选无评分的休市日。</span></div>
        <div role="tablist" aria-label="历史研究视图" className="flex flex-wrap gap-2">{[["rolling", "滚动观察"], ["similar", "相似情景"], ["statistics", "分组与基准"], ["cases", "案例档案"]].map(([key, label]) => <button key={key} role="tab" aria-selected={tab === key} className={`btn h-9 ${tab === key ? "btn-primary" : "btn-secondary"}`} onClick={() => setTab(key)}>{label}</button>)}</div>
        {tab === "rolling" && first && last && <div className="space-y-4"><p className="text-sm leading-7">近{report.rolling.length}个已评分交易日：Trend变化 {number(last.trend - first.trend)}分，Risk变化 {number(last.risk - first.risk)}分，指数价格变化 {number((last.close / first.close - 1) * 100, "%")}。这是同期变化观察，不将反向变化自动解释为领先或背离信号。</p><div className="grid gap-3 md:grid-cols-3"><Sparkline rows={report.rolling} field="trend" label="Trend 趋势" color="#60a5fa" /><Sparkline rows={report.rolling} field="risk" label="Risk 风险" color="#f59e0b" /><Sparkline rows={report.rolling} field="close" label="NDX收盘" color="#34d399" /></div>
          <details className="text-xs leading-6"><summary className="cursor-pointer">逐日数值及完整原始指标</summary><div className="mt-3 overflow-x-auto"><table className="data-table"><thead><tr><th>日期</th><th>收盘</th><th>Trend</th><th>Risk</th><th>预热窗口始</th></tr></thead><tbody>{report.rolling.map(row => <tr key={row.date}><td>{row.date}</td><td>{number(row.close)}</td><td>{number(row.trend)}</td><td>{number(row.risk)}</td><td>{row.window_start}</td></tr>)}</tbody></table></div><p className="mt-2">档案保留所有计算指标、参数及源码版本；新指标须从原价格按新版本重算，不能覆盖原结果。</p><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(report.anchor, null, 2)}</pre></details></div>}
        {tab === "similar" && <div className="space-y-4"><p className="text-sm leading-7">此前{report.similarity.past_feature_count}个评分日中，{report.similarity.candidate_count}日已有完整60日后验窗口；按距离挑选并至少间隔60个交易日后，剩{report.matches.length}个样本。窗口分离仍不保证统计独立。</p><p className="text-sm text-warn">{report.matches.length < 10 ? "样本稀少，仅供观察，不能据此估计稳定胜率。" : "相似不等于未来重复。"} 上涨、下跌和震荡均按同一距离规则纳入，不为凑齐某种结果强行补选。</p>
          <div className="overflow-x-auto"><table className="data-table"><thead><tr><th>日期 / 距离↓</th><th>当日Trend / Risk</th><th>5日收益</th><th>20日收益</th><th>60日收益</th><th>60日最大回撤</th></tr></thead><tbody>{report.matches.map(match => <tr key={match.date}><td>{match.date}<div className="text-xs text-muted-foreground">{number(match.distance)}</div></td><td>{number(match.trend)} / {number(match.risk)}</td>{["5", "20", "60"].map(key => <td key={key}>{number(match.outcomes[key].return_pct, "%")}</td>)}<td>{number(match.outcomes["60"].max_drawdown_pct, "%")}</td></tr>)}</tbody></table></div>
          {!report.matches.length && <p className="text-sm text-muted-foreground">当前日期以前没有足够可比样本，不放宽成熟窗口条件来补齐。</p>}<p className="text-xs leading-6 text-muted-foreground">{report.similarity.warning}</p><details className="text-xs"><summary className="cursor-pointer">检索公式、权重与历史标准差</summary><p className="mt-2 leading-6">distance = sqrt(Σw×((历史特征−观察日特征)/历史标准差)² / Σ有效w)。标准差只用观察日前的特征；常数特征不参与。未使用未来收益排序。</p><pre className="mt-2 whitespace-pre-wrap break-all">{JSON.stringify(report.similarity, null, 2)}</pre><p className="mt-3">相似样本后验分布：</p><pre className="whitespace-pre-wrap break-all">{JSON.stringify(report.match_distributions ?? {}, null, 2)}</pre></details></div>}
        {tab === "statistics" && <div className="space-y-4"><div className="flex flex-wrap items-center gap-3"><label className="text-sm" htmlFor="study-horizon">未来窗口</label><select id="study-horizon" className="form-input h-9" value={horizon} onChange={event => setHorizon(event.target.value)}>{["5", "20", "60"].map(key => <option key={key} value={key}>{key}个交易日</option>)}</select></div>
          <p className="text-sm leading-7">全样本{baseline?.count ?? 0}日 · 平均 {number(baseline?.mean, "%")} · 中位数 {number(baseline?.median, "%")}。分组采用相同已成熟期限口径，重叠样本不能当独立实验；联合高低以50为界，只作分组，不改变页面35/65状态阈值。</p>
          <div className="overflow-x-auto"><table className="data-table"><thead><tr><th>分组</th><th>样本日 / 状态段</th><th>均值 / 中位数</th><th>正收益占比</th><th>平均MAE</th><th>非重叠各偏移n</th></tr></thead><tbody>{Object.entries(report.summary).map(([name, group]) => { const term = group.horizons[horizon]; const counts = term.nonoverlap_offsets.map(item => item.count); return <tr key={name}><td>{name}{term.small_sample && <div className="text-xs text-warn">样本稀少</div>}</td><td>{term.count} / {group.episodes}</td><td>{number(term.mean, "%")} / {number(term.median, "%")}</td><td>{number(term.positive_pct, "%")}</td><td>{number(term.mean_mae, "%")}</td><td>{Math.min(...counts)}—{Math.max(...counts)}</td></tr>; })}</tbody></table></div>
          <p className="text-xs leading-6 text-muted-foreground">MAE是相对T收盘的未来最低点不利幅度；最大回撤另按未来收盘路径峰谷计算。全样本是无条件NDX价格收益参考，不是可交易ETF收益。未提供稳健置信区间、年度匹配检验或真正样本外有效性结论。</p><details className="text-xs"><summary className="cursor-pointer">完整分布、缺失窗口与全部非重叠起点</summary><pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(report.summary, null, 2)}</pre></details></div>}
        {tab === "cases" && <div className="space-y-4"><p className="text-sm leading-7">案例必须能关联行情、指标和事件来源。当前档案可查看上面的逐日重建；经典事件区段的历史覆盖及背景资料尚未核验，不预写结论。</p>{report.cases.map(item => <article key={item.name} className="rounded-xl border border-line p-4 text-sm leading-7"><h3 className="font-medium">{item.name} · 待核验</h3><p className="text-xs text-muted-foreground">{item.start}—{item.end}</p><p>学习问题：{item.question}</p><p className="text-warn">{item.reason}</p><p className="text-xs text-muted-foreground">背景 / 关键事件 / Breadth：未提供；不得将当前成分名单回算为历史广度。</p></article>)}</div>}
        <details className="border-t border-line pt-3 text-xs leading-6"><summary className="cursor-pointer font-medium">来源、版本、数据资格与研究边界</summary><div className="mt-3 space-y-2 break-words">{report.warnings.map(warning => <p key={warning} className="text-warn">{warning}</p>)}<p className="break-all">研究ID {report.study_id}</p><p className="break-all">父批次 {report.metadata.parent_batch_id}</p><p>本页未接入历史新闻或宏观修订档案。数据覆盖短、缺少不同市场周期时，不声称长期有效。</p><pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(report.metadata, null, 2)}</pre></div></details>
      </>}
    </div>
  </Panel>;
}
