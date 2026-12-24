"use client";

import { useEffect, useRef, useState } from "react";
import Panel from "@/components/Panel";
import { researchApi } from "@/lib/research/api";

type Product = {
  code: string; status: string; profile: Record<string, string> | null;
  nav: Array<{ date: string; unit_nav: number; age_calendar_days: number; subscription_status: string | null; redemption_status: string | null; raw: unknown }> | null;
  sources: Array<{ kind: string; url: string; status: string; fetched_at: string | null; sha256?: string; error?: string }>;
  premium_reason: string; warnings: string[];
};
type ProductSnapshot = {
  requested_at: string; contract_version: string; cache_hit: boolean;
  parameters: unknown; products: Product[]; limitations: string[];
};

export default function NasdaqProducts() {
  const [data, setData] = useState<ProductSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => { active.current?.abort(); active.current = null; }, []);

  async function load() {
    const controller = new AbortController();
    active.current?.abort(); active.current = controller;
    setBusy(true); setError(""); setData(null);
    const timer = setTimeout(() => controller.abort(), 60000);
    try {
      const result = await researchApi<ProductSnapshot>("/products/nasdaq-etfs", { signal: controller.signal });
      if (!controller.signal.aborted) setData(result);
    } catch (failure) {
      if (active.current === controller) setError(controller.signal.aborted ? "等待超时，请稍后重试。" : failure instanceof Error ? failure.message : "产品资料读取失败");
    } finally {
      clearTimeout(timer);
      if (active.current === controller) { setBusy(false); active.current = null; }
    }
  }

  return <Panel title="境内纳指ETF对比" sub="先看产品差异，再考虑是否参与 · 两个来源可行性样本"
    action={<button className="btn btn-secondary h-8" disabled={busy} onClick={() => void load()}>{busy ? "正在核对资料…" : "加载产品对比"}</button>}>
    <div className="space-y-5 p-4 sm:p-5" data-testid="nasdaq-products" aria-busy={busy}>
      {!data && !busy && !error && <div className="rounded-xl border border-border bg-muted/20 p-5 text-sm leading-7 text-muted-foreground">点击后读取513100、159941的基金资料及最近两条公开净值。不会因进入页面下载行情，也不调用AI。结果在服务进程内缓存10分钟。</div>}
      {busy && <p role="status" className="text-sm text-muted-foreground">按需读取公开资料，部分来源失败时会保留其余有效数据。</p>}
      {error && <p role="alert" className="rounded-lg border border-warn/30 p-4 text-sm text-warn">{error}</p>}
      {data && <>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"><span>请求时间（UTC） {data.requested_at}</span><span>{data.cache_hit ? "10分钟内缓存 · 来源时间见详情" : "本次读取 · 来源时间见详情"}</span></div>
        <div className="grid min-w-0 gap-4 lg:grid-cols-2">
          {data.products.map(product => {
            const nav = product.nav?.[0];
            const profile = product.profile;
            return <article key={product.code} data-product={product.code} className="min-w-0 rounded-2xl border border-border bg-muted/10 p-5">
              <div className="flex flex-wrap items-start justify-between gap-2"><div><p className="text-xs tracking-widest text-muted-foreground">{product.code}</p><h3 className="mt-1 text-xl font-semibold">{profile?.["基金简称"] ?? "基金资料暂不可用"}</h3></div><span className={`rounded-full border px-3 py-1 text-xs ${product.status === "received" ? "border-border text-muted-foreground" : "border-warn/30 text-warn"}`}>{product.status === "received" ? "两项来源已读取" : "部分或全部来源不可用"}</span></div>
              <p className="mt-2 text-xs leading-6 text-muted-foreground">{profile?.["基金全称"] ?? "未取得可核对的基金全称，不按代码推测产品信息。"}</p>
              <div className="mt-5 grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-border p-3"><p className="text-xs text-muted-foreground">来源单位净值</p><p className="mt-2 font-mono text-2xl">{nav ? nav.unit_nav.toFixed(4) : "—"}</p><p className="mt-2 text-xs leading-5 text-muted-foreground">{nav ? `${nav.date} · 距请求日${nav.age_calendar_days}个自然日` : "数据不可用"}</p></div>
                <div className="rounded-xl border border-border p-3"><p className="text-xs text-muted-foreground">实时溢折价</p><p className="mt-2 text-xl">未验证</p><p className="mt-2 text-xs leading-5 text-muted-foreground">价格 / IOPV / 汇率尚未接入</p></div>
              </div>
              <p className="mt-3 text-xs leading-6 text-warn">净值不是实时估值。币种、份额口径未独立核验，不能用两只基金的净值高低判断贵便宜。</p>
              <dl className="mt-5 space-y-3 text-sm leading-6">
                {["跟踪标的", "业绩比较基准", "管理费率", "托管费率", "销售服务费率"].map(label => <div key={label} className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-3 border-t border-border pt-3"><dt className="text-muted-foreground">{label}</dt><dd className="break-words">{profile?.[label] ?? "来源未提供 / 暂不可用"}</dd></div>)}
              </dl>
              <p className="mt-4 text-xs leading-6 text-muted-foreground">申购标记：{nav?.subscription_status ?? "未知"} · 赎回标记：{nav?.redemption_status ?? "未知"}。来源原文，需向交易渠道核实当前权限。</p>
              <details className="mt-5 border-t border-border pt-3 text-xs leading-6"><summary className="cursor-pointer font-medium">来源、缺口与原始证据</summary><div className="mt-3 space-y-3 break-words">
                {product.sources.map(source => <div key={source.kind}><a className="underline" href={source.url} target="_blank" rel="noreferrer">{source.kind === "profile" ? "公开基金资料" : "公开净值接口"} ↗</a><p>{source.status === "received" ? "已读取" : `不可用：${source.error ?? "未知原因"}`} · {source.fetched_at ?? "未取得数据"}</p>{source.sha256 && <p className="break-all text-muted-foreground">内容SHA256 {source.sha256}</p>}</div>)}
                {product.warnings.map(warning => <p key={warning} className="text-warn">{warning}</p>)}
                <p>{product.premium_reason}</p><p>净值发布时间、币种、份额、汇率、IOPV、买卖价差及费率生效日期：未知或未验证。</p>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-muted/30 p-3">{JSON.stringify({ profile, nav: product.nav }, null, 2)}</pre>
              </div></details>
            </article>;
          })}
        </div>
        <div className="rounded-xl border border-border p-4 text-xs leading-7 text-muted-foreground">{data.limitations.map(item => <p key={item}>{item}</p>)}<details className="mt-2"><summary className="cursor-pointer">契约与请求参数</summary><pre className="whitespace-pre-wrap break-all">{JSON.stringify({ version: data.contract_version, parameters: data.parameters }, null, 2)}</pre></details></div>
      </>}
    </div>
  </Panel>;
}
