"use client";

import { useId, useState } from "react";
import { ArrowDownRight, ArrowUpRight, ChevronRight, CircleHelp, Layers3, ShieldAlert, TrendingUp } from "lucide-react";
import type { AnalysisDimension, AnalysisMetric, MarketAnalysis } from "@/lib/research/types";
import styles from "./DimensionExplorer.module.css";

type DimensionKey = "trend" | "breadth" | "risk";
type DetailView = "metrics" | "contributions" | "evidence";
const DIMENSIONS = [
  { key: "trend", name: "趋势", english: "Trend", description: "均线结构、斜率、MACD与周期收益", icon: TrendingUp },
  { key: "breadth", name: "市场广度", english: "Breadth", description: "当前成分证券参与程度", icon: Layers3 },
  { key: "risk", name: "风险", english: "Risk", description: "拥挤、波动与回撤压力", icon: ShieldAlert },
] as const;
const REASONS: Record<string, string> = {
  b0_constituent_adjustment_and_source_verification_pending: "完整成分行情及拆股调整口径尚未通过验证，暂不提供指数广度评分。",
  not_requested_no_constituent_download: "当前广度数据链路尚未就绪，本次仅计算趋势与风险，没有下载成分股行情。",
  history_quality_not_passed: "行情质量未通过", insufficient_250_contiguous_sessions: "不足250个连续有效交易日",
  required_indicator_unavailable: "必要指标不可用", expected_target_date_mismatch: "期待交易日不匹配",
  latest_complete_date_mismatch: "最新完整行情未到目标日", quality_version_unverified_or_mismatched: "质量规则版本未确认",
};
const METRICS: Record<string, { label: string; explanation: string }> = {
  close: { label: "收盘", explanation: "完整交易日的指数收盘值" },
  ma20: { label: "MA20", explanation: "近20个交易日平均收盘" },
  ma60: { label: "MA60", explanation: "近60个交易日平均收盘" },
  ma120: { label: "MA120", explanation: "近120个交易日平均收盘" },
  slope_ma20_5_pct: { label: "MA20五日斜率", explanation: "MA20相对5个交易日前的变化" },
  slope_ma60_5_pct: { label: "MA60五日斜率", explanation: "MA60相对5个交易日前的变化" },
  slope_ma120_5_pct: { label: "MA120五日斜率", explanation: "MA120相对5个交易日前的变化" },
  return5_pct: { label: "5日收益", explanation: "指数5个交易日价格变化，不含分红" },
  return20_pct: { label: "20日收益", explanation: "指数20个交易日价格变化，不含分红" },
  return60_pct: { label: "60日收益", explanation: "指数60个交易日价格变化，不含分红" },
  macd_dif: { label: "MACD DIF", explanation: "快慢均线之差，单位为指数点" },
  macd_dea: { label: "MACD DEA", explanation: "DIF的平滑值，单位为指数点" },
  macd_histogram: { label: "MACD柱体", explanation: "2 ×（DIF − DEA）" },
  dif_close_pct: { label: "DIF / 收盘价", explanation: "相对价格的动能观察，不额外计分" },
  rsi14_wilder: { label: "RSI14 · Wilder", explanation: "近期上涨与下跌力度的相对关系" },
  atr14_wilder: { label: "ATR14 · Wilder", explanation: "平均真实波幅，单位为指数点" },
  atr14_pct: { label: "ATR / 价格", explanation: "平均真实波幅相对当前价格的比例" },
  hv20_pct: { label: "20日年化波动", explanation: "由20日对数收益计算的历史波动" },
  hv60_pct: { label: "60日年化波动（观察）", explanation: "较长周期的波动背景，不额外计分" },
  deviation_ma20_pct: { label: "偏离MA20", explanation: "当前收盘相对MA20的位置" },
  drawdown120_pct: { label: "距120日高点回撤", explanation: "距近120日收盘高点的回撤，不是未来损失" },
};
const GROUPS: Record<string, string> = { structure: "均线结构", slope: "均线斜率", macd: "MACD确认", returns: "周期收益", heat: "上行拥挤", volatility: "波动", drawdown: "回撤" };
const HIGHLIGHTS: Record<DimensionKey, string[]> = {
  trend: ["close", "ma20", "ma60", "ma120"],
  risk: ["rsi14_wilder", "atr14_pct", "hv20_pct", "drawdown120_pct"],
  breadth: [],
};

function format(value?: number | null, signed = false) {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${signed && value > 0 ? "+" : ""}${new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}`;
}

function valueLabel(metric: AnalysisMetric) {
  return `${format(metric.value)}${metric.value != null && metric.unit.includes("percent") ? "%" : ""}`;
}

function reasons(dimension?: AnalysisDimension) {
  return dimension?.reasons?.map(reason => REASONS[reason] ?? reason) ?? [];
}

function ScoreScale({ value, risk }: { value: number; risk: boolean }) {
  const position = Math.max(0, Math.min(100, value));
  return <div className={styles.scale}>
    <div className={styles.scaleTrack} role="meter" aria-label={risk ? "风险规则评分，越高风险特征越高，不是概率" : "趋势规则评分，不是上涨概率"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value}>
      <span className={styles.scaleLow} /><span className={styles.scaleMid} /><span className={risk ? styles.scaleHighRisk : styles.scaleHigh} />
      <span className={styles.scaleMarker} style={{ left: `${position}%` }} />
    </div>
    <div className={styles.scaleLabels}><span>{risk ? "低风险特征" : "偏弱"}</span><span>{risk ? "中等" : "过渡"}</span><span>{risk ? "高风险特征" : "偏强"}</span></div>
    <div className={styles.scaleNumbers}><span>0</span><span>35</span><span>65</span><span>100</span></div>
  </div>;
}

function MetricEvidence({ metric }: { metric: AnalysisMetric }) {
  return <dl className={styles.metricEvidence}>
    <div><dt>窗口起始</dt><dd>{metric.window_start ?? "不足"}</dd></div>
    <div><dt>连续有效 / 所需</dt><dd>{metric.contiguous_valid_sessions} / {metric.required_sessions} 交易日</dd></div>
    <div><dt>单位</dt><dd>{metric.unit}</dd></div>
    <div><dt>可用状态</dt><dd>{metric.available ? "指标窗口满足" : "窗口不足或指标不可用"}{metric.provisional_seed ? " · 递推预热不足，仅观察" : ""}</dd></div>
    <div className={styles.formulaRow}><dt>计算公式</dt><dd><code>{metric.formula}</code></dd></div>
  </dl>;
}

function ContributionChart({ dimension, risk }: { dimension?: AnalysisDimension; risk: boolean }) {
  if (!dimension?.components?.length) return <p className={styles.emptyText}>尚无可展示的评分贡献。数据不足时不会把缺失项算作零分。</p>;
  return <div className={styles.contributionChart}>
    <p className={styles.caption}>{risk ? "各组贡献共同构成Risk，满分100；条形不是亏损概率。" : "Trend以50分为基准，以下各组分别增加或减少分数。"}</p>
    {dimension.components.map(group => <div key={group.name} className={styles.contributionRow}>
      <div className={styles.contributionLabel}><span>{GROUPS[group.name] ?? group.name}</span><span>权重 {format(group.weight * 100)}%</span></div>
      <div className={styles.contributionTrack} aria-hidden="true">
        {!risk && <span className={styles.contributionZero} />}
        <span className={group.contribution_points < 0 ? styles.negativeBar : risk ? styles.riskBar : styles.positiveBar} style={risk ? { left: 0, width: `${Math.min(100, Math.max(0, group.contribution_points))}%` } : { left: `${group.contribution_points < 0 ? 50 - Math.min(50, Math.abs(group.contribution_points)) : 50}%`, width: `${Math.min(50, Math.abs(group.contribution_points))}%` }} />
      </div>
      <strong className={styles.contributionValue}>{format(group.contribution_points, !risk)}<small>分</small></strong>
    </div>)}
    <div className={styles.contributionFoot}><span>{risk ? "0分 → 100分" : "−50分 ← 基准50 → ＋50分"}</span><span>各维度独立，不计算综合买卖分</span></div>
  </div>;
}

function MacdObservation({ dimension }: { dimension?: AnalysisDimension }) {
  const observation = dimension?.macd_observations;
  if (!observation) return null;
  const changes = observation.histogram_changes ?? [];
  const maximum = Math.max(1, ...changes.map(item => Math.abs(item.delta ?? 0)));
  const direction = observation.histogram_change_direction === "up" ? "上升" : observation.histogram_change_direction === "down" ? "下降" : observation.histogram_change_direction === "flat" ? "持平" : "不可用";
  return <section className={styles.macdBox} aria-label="MACD观察（不增加权重）">
    <div className={styles.sectionHeading}><div><h5>MACD观察（不增加权重）</h5><p>柱体数值{direction}，连续 {observation.same_direction_sessions ?? 0} 日{observation.negative_bar_narrowing ? " · 负柱收窄" : ""}</p><p>最近5日柱体差值 · 指数点，条形表示相对幅度</p></div>{observation.histogram_change_direction === "down" ? <ArrowDownRight aria-hidden="true" /> : observation.histogram_change_direction === "up" ? <ArrowUpRight aria-hidden="true" /> : <CircleHelp aria-hidden="true" />}</div>
    <div className={styles.macdRows}>{changes.map(item => <div className={styles.macdRow} key={item.trade_date}><span>{item.trade_date}</span><div className={styles.macdTrack} aria-hidden="true"><span style={{ width: `${Math.abs(item.delta ?? 0) / maximum * 100}%` }} className={(item.delta ?? 0) < 0 ? styles.negativeBar : styles.positiveBar} /></div><strong>{format(item.delta, true)}</strong></div>)}</div>
    <p className={styles.caption}>{observation.note}</p>
  </section>;
}

export default function DimensionExplorer({ snapshot }: { snapshot: MarketAnalysis | null }) {
  const [selected, setSelected] = useState<DimensionKey>("trend");
  const [view, setView] = useState<DetailView>("metrics");
  const id = useId();
  const current = DIMENSIONS.find(item => item.key === selected)!;
  const dimension = snapshot?.[selected];
  const available = dimension?.score != null;
  const metrics = Object.entries(dimension?.metrics ?? {}).sort(([left], [right]) => Object.keys(METRICS).indexOf(left) - Object.keys(METRICS).indexOf(right));
  const chosen = HIGHLIGHTS[selected].filter(key => dimension?.metrics?.[key]);
  return <div className={styles.explorer} data-testid="dimension-explorer">
    <div className={styles.summaryGrid}>
      {DIMENSIONS.map(item => {
        const value = snapshot?.[item.key];
        const valid = value?.score != null;
        const Icon = item.icon;
        return <article key={item.key} className={`${styles.summaryCard} ${selected === item.key ? styles.selectedCard : ""}`} data-dimension={item.key}>
          <div className={styles.cardHeading}><div className={styles.cardTitle}><Icon className={styles.dimensionIcon} aria-hidden="true" /><h3>{item.english} {item.name}</h3></div><span className={styles.dimensionTag}>{item.key === "risk" ? "风险特征" : item.key === "breadth" ? "参与程度" : "价格方向"}</span></div>
          <p className={styles.cardDescription}>{item.description}</p>
          <div className={styles.scoreLine}><strong>{format(value?.score)}</strong><span>{valid ? <>{value?.state ?? "规则评分"}<small>满分100 · 非概率</small></> : <>{value?.status === "not_requested" ? "本次未请求" : "暂不可用"}<small>未取得有效评分，不按0分处理</small></>}</span></div>
          {valid ? <ScoreScale value={value!.score!} risk={item.key === "risk"} /> : <div className={styles.unavailable}><CircleHelp aria-hidden="true" /><p>{reasons(value)[0] ?? "等待数据。仅点击运行才开始计算。"}</p></div>}
          <p className={styles.cardNotice}>{item.key === "risk" ? "Risk越高表示观察风险越高，不代表未来亏损概率。" : "透明规则评分，未经预测能力验证。"}</p>
          <button type="button" className={styles.exploreButton} aria-expanded={selected === item.key} aria-controls={`${id}-detail`} onClick={() => setSelected(item.key)}>{selected === item.key ? "正在查看" : "查看指标与证据"} · {item.english}<ChevronRight aria-hidden="true" /></button>
        </article>;
      })}
    </div>

    <section className={styles.inspector} id={`${id}-detail`} aria-label={`${current.english}原始指标与公式`}>
      <div className={styles.inspectorHeader}><div><span className={styles.eyebrow}>独立维度 · {current.english}</span><h4>{current.name}，从结果看到依据</h4><p>{current.description}。先读数值，需要时再展开计算细节。</p></div><div className={styles.viewTabs} role="group" aria-label="详情显示方式">{([{ key: "metrics", label: "关键指标" }, { key: "contributions", label: "评分拆解" }, { key: "evidence", label: "口径与证据" }] as const).map(tab => <button key={tab.key} type="button" aria-pressed={view === tab.key} className={view === tab.key ? styles.activeView : ""} onClick={() => setView(tab.key)}>{tab.label}</button>)}</div></div>
      {!available && <div className={styles.inspectorWarning}><CircleHelp aria-hidden="true" /><div><strong>{selected === "breadth" ? "目前只能确认数据边界" : "当前维度未生成有效评分"}</strong>{reasons(dimension).map(reason => <p key={reason}>{reason}</p>)}{!dimension && <p>尚无结果，运行分析或读取固定归档后查看。</p>}{selected === "breadth" && <p>80%覆盖率只是工程数据可用性门槛，不代表统计意义上的充分代表性。当前没有可用广度，不推测证券、发行人和多股本数量。</p>}</div></div>}

      {view === "metrics" && <div className={styles.detailBody}>
        {!!chosen.length && <div className={styles.highlightGrid}>{chosen.map(key => {
          const metric = dimension!.metrics![key];
          return <div key={key} className={styles.highlight}><p>{METRICS[key]?.label ?? key}</p><strong>{valueLabel(metric)}</strong><span>{METRICS[key]?.explanation}</span>{(!metric.available || metric.provisional_seed) && <small>仅展示已有原始值，不能代替完整预热</small>}</div>;
        })}</div>}
        {!!metrics.length && <details className={styles.rawDetails}><summary><span>展开原始指标与公式 · {current.english}</span><small>全部 {metrics.length} 项</small></summary><div className={styles.metricGrid}>{metrics.map(([key, metric]) => <article className={styles.metricCard} key={key} data-metric={key}><div className={styles.metricHeading}><div><h5>{METRICS[key]?.label ?? key}</h5><p>{METRICS[key]?.explanation}</p></div><strong>{valueLabel(metric)}</strong></div><MetricEvidence metric={metric} /></article>)}</div></details>}
        {selected === "trend" && <MacdObservation dimension={dimension} />}
      </div>}

      {view === "contributions" && <div className={styles.detailBody}><ContributionChart dimension={dimension} risk={selected === "risk"} />{dimension?.formula && <div className={styles.mainFormula}><span>维度计算公式</span><code>{dimension.formula}</code></div>}{dimension?.components?.map(group => <details className={styles.groupDetails} key={group.name}><summary>{GROUPS[group.name] ?? group.name}<span>标准化 {format(group.normalized)} · 权重 {format(group.weight * 100)}% · 贡献 {format(group.contribution_points, selected === "trend")} 分</span></summary><code>{group.formula}</code><pre>{JSON.stringify(group.terms, null, 2)}</pre></details>)}</div>}

      {view === "evidence" && <div className={styles.detailBody}><div className={styles.evidenceBanner}><span>算法版本</span><strong>{dimension?.algorithm_version ?? "未计算"}</strong><p>{dimension?.notice ?? (selected === "risk" ? "Risk不是未来亏损概率。" : "规则评分未经预测能力验证。")}</p></div>{!!metrics.length && <div className={styles.metricGrid}>{metrics.map(([key, metric]) => <article className={styles.metricCard} key={key} data-metric={key}><h5>{METRICS[key]?.label ?? key} · {valueLabel(metric)}</h5><MetricEvidence metric={metric} /></article>)}</div>}{!metrics.length && <p className={styles.emptyText}>没有指标证据可供核对。缺失的窗口、公式和版本不会被自动补造。</p>}</div>}
    </section>
  </div>;
}
