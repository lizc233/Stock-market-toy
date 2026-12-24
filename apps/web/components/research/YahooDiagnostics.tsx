"use client";

import { useState } from "react";
import Panel from "@/components/Panel";
import { researchApi } from "@/lib/research/api";

type Diagnostics = {
  scope: string; max_concurrent_library_calls: number; minimum_library_call_interval_seconds: number;
  additional_application_retries: number; global_cooldown: boolean;
  events: Array<{ request_id: string; consumer: string; symbol: string; category: string; elapsed_seconds: number; started_at: string; rows?: number }>;
};
export default function YahooDiagnostics() {
  const [data, setData] = useState<Diagnostics | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true); setError("");
    try { setData(await researchApi<Diagnostics>("/sources/yahoo")); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "诊断读取失败"); }
    finally { setBusy(false); }
  }
  return <Panel title="Yahoo请求诊断" sub="只读当前进程最近200次库调用，不触发行情下载，也不代表全部HTTP请求" action={<button className="btn btn-secondary h-8" onClick={() => void load()} disabled={busy}>{busy ? "读取中…" : "读取请求记录"}</button>}>
    <div className="space-y-3 p-4 text-xs leading-6 text-muted-foreground"><p>串行准入、调用间隔、短缓存和失败冷却共同约束三个业务入口。空数据不等于限流；收到数据仍需质量审计。yfinance内部Cookie/Crumb请求和重试不等于这里的一次库调用。</p>
      {error && <p role="alert" className="text-warn">{error}</p>}
      {data && <><p>并发上限 {data.max_concurrent_library_calls} · 库调用间隔至少 {data.minimum_library_call_interval_seconds} 秒 · 应用额外重试 {data.additional_application_retries} 次 · 全局冷却 {data.global_cooldown ? "中" : "未激活"}</p><div className="max-h-72 overflow-auto"><table className="data-table"><thead><tr><th>标的 / 入口</th><th>分类</th><th>耗时 / 行数</th></tr></thead><tbody>{data.events.slice().reverse().map(event => <tr key={event.request_id}><td>{event.symbol}<div className="text-faint">{event.consumer}</div></td><td>{event.category}</td><td>{event.elapsed_seconds}s / {event.rows ?? "—"}</td></tr>)}</tbody></table>{!data.events.length && <p>当前进程尚无记录；不会为生成诊断而自动请求数据源。</p>}</div></>}
      <p className="text-faint">不记录Cookie、Crumb、代理密码或原始异常文本。记录随进程重启清空，当前不替代持久化行情证据。硬取消和完整供应商SLA尚未实现。</p>
    </div>
  </Panel>;
}
