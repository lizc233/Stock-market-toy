import type { Metadata } from "next";
import ResearchDashboard from "@/components/research/ResearchDashboard";

export const metadata: Metadata = {
  title: "A 股轻量投研台",
  description: "本地运行的 A 股、ETF 动态自选与按需 AI 分析系统。",
};

export default function ResearchPage() {
  return <ResearchDashboard />;
}

