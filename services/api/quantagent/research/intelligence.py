from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable

import pandas as pd

from quantagent.research.database import ResearchRepository


TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "人工智能": ("人工智能", "AI", "大模型", "AGI", "智能体", "生成式", "DeepSeek", "Seed"),
    "算力芯片": ("算力", "GPU", "国产卡", "服务器", "数据中心", "英伟达", "光模块", "液冷"),
    "半导体": ("半导体", "芯片", "晶圆", "光刻", "存储", "集成电路", "士兰微"),
    "机器人": ("机器人", "人形机器人", "具身智能", "减速器", "伺服"),
    "新能源车": ("新能源车", "新能源汽车", "电动车", "比亚迪", "锂电", "动力电池", "充电桩"),
    "银行金融": ("银行", "保险", "券商", "证券", "净息差", "降息", "金融"),
    "高股息": ("高股息", "红利", "分红", "央企", "中特估"),
    "消费白酒": ("消费", "白酒", "食品饮料", "家电", "乳业", "零售"),
    "创新药": ("创新药", "医药", "生物医药", "临床", "FDA", "药品"),
    "黄金有色": ("黄金", "金价", "有色", "铜", "铝", "稀土", "贵金属"),
    "能源电力": ("原油", "油价", "煤炭", "电力", "储能", "光伏", "风电", "核电"),
    "数字货币": ("比特币", "BTC", "加密货币", "数字货币", "稳定币", "区块链"),
}

POSITIVE_WORDS = ("上涨", "增长", "突破", "利好", "超预期", "中标", "增持", "回购", "改善", "反转", "新高", "投产")
NEGATIVE_WORDS = ("下跌", "暴跌", "利空", "不及预期", "减持", "亏损", "处罚", "下调", "风险", "违约", "终止")


def _clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _published_at(value: Any) -> datetime | None:
    if value is None or str(value).strip().lower() in {"", "nat", "none", "nan"}:
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and not re.search(r"\d{4}[-/年]\d{1,2}", value)):
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    if getattr(parsed, "tzinfo", None) is not None:
        parsed = parsed.tz_convert("Asia/Shanghai").tz_localize(None)
    return parsed.to_pydatetime().replace(microsecond=0)


def extract_topics(text: str) -> list[str]:
    upper_text = text.upper()
    matches = []
    for topic, keywords in TOPIC_KEYWORDS.items():
        if any(keyword.upper() in upper_text for keyword in keywords):
            matches.append(topic)
    return matches


def classify_sentiment(text: str) -> tuple[str, float]:
    positive = sum(text.count(word) for word in POSITIVE_WORDS)
    negative = sum(text.count(word) for word in NEGATIVE_WORDS)
    if positive > negative:
        return "偏多", min(1.0, 0.25 + (positive - negative) * 0.2)
    if negative > positive:
        return "偏空", max(-1.0, -0.25 - (negative - positive) * 0.2)
    return "中性", 0.0


def normalize_news_frame(frame: pd.DataFrame, source: str) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        raw_title = row.get("标题")
        body = _clean_text(row.get("内容") or row.get("摘要"))
        title = _clean_text(raw_title) if pd.notna(raw_title) else ""
        if not title and body:
            bracket = re.match(r"【([^】]+)】", body)
            title = bracket.group(1) if bracket else body[:80]
        if not title:
            continue
        summary = body or title
        text = f"{title} {summary}"
        topics = extract_topics(text)
        sentiment, sentiment_score = classify_sentiment(text)
        published = next((parsed for field in ("发布时间", "时间", "发布日期") if (parsed := _published_at(row.get(field))) is not None), None)
        normalized_title = re.sub(r"[^\w\u4e00-\u9fff]", "", title).lower()
        content_hash = hashlib.sha256(normalized_title.encode("utf-8")).hexdigest()
        articles.append(
            {
                "content_hash": content_hash,
                "source": source,
                "title": title[:500],
                "summary": summary[:1200],
                "url": _clean_text(row.get("链接"))[:1000],
                "published_at": published,
                "published_at_status": "known" if published is not None else "unknown",
                "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "topics": topics,
                "sentiment": sentiment,
                "sentiment_score": sentiment_score,
            }
        )
    return articles


def normalize_discussions(frame: pd.DataFrame, source: str = "微博舆情榜") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rank, (_, row) in enumerate(frame.iterrows(), 1):
        entity = _clean_text(row.get("name") or row.get("名称"))
        if not entity:
            continue
        rate = row.get("rate")
        try:
            rate_value = float(rate)
        except (TypeError, ValueError):
            rate_value = 0.0
        rows.append(
            {
                "rank": rank,
                "entity": entity,
                "source": source,
                "sentiment_change": round(rate_value, 2),
                "topics": extract_topics(entity),
            }
        )
    return rows


def aggregate_topic_heat(
    articles: list[dict[str, Any]],
    discussions: list[dict[str, Any]],
    baselines: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    baselines = baselines or {}
    topic_articles: dict[str, list[dict[str, Any]]] = defaultdict(list)
    topic_discussions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for article in articles:
        for topic in article["topics"]:
            topic_articles[topic].append(article)
    for item in discussions:
        for topic in item["topics"]:
            topic_discussions[topic].append(item)

    results = []
    for topic in TOPIC_KEYWORDS:
        news = topic_articles[topic]
        discussion = topic_discussions[topic]
        if not news and not discussion:
            continue
        sources = {
            source.strip()
            for item in news
            for source in item["source"].split("/")
            if source.strip()
        }
        sentiment_values = [item["sentiment_score"] for item in news]
        sentiment_values += [item["sentiment_change"] for item in discussion]
        sentiment_score = sum(sentiment_values) / len(sentiment_values) if sentiment_values else 0.0
        heat_score = min(100.0, 12 + len(news) * 7 + len(sources) * 6 + len(discussion) * 4)
        baseline = baselines.get(topic)
        heat_change = None if not baseline else (heat_score / baseline - 1) * 100
        if sentiment_score >= 0.15:
            sentiment = "偏多"
        elif sentiment_score <= -0.15:
            sentiment = "偏空"
        else:
            sentiment = "中性"
        results.append(
            {
                "topic": topic,
                "heat_score": round(heat_score, 2),
                "heat_change": round(heat_change, 2) if heat_change is not None else None,
                "news_count": len(news),
                "source_count": len(sources),
                "discussion_count": len(discussion),
                "sentiment": sentiment,
                "sentiment_score": round(sentiment_score, 3),
                "top_headlines": [item["title"] for item in news[:3]],
            }
        )
    return sorted(results, key=lambda item: item["heat_score"], reverse=True)


@dataclass
class IntelligenceCache:
    created_at: float
    expires_at: float
    value: dict[str, Any]


class MarketIntelligenceService:
    def __init__(self, ttl_seconds: int = 1800) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: IntelligenceCache | None = None
        self._ai_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def snapshot(self, repository: ResearchRepository, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            cache = self._cache
            force_is_too_soon = cache and now - cache.created_at < 60
            if cache and cache.expires_at > now and (not force or force_is_too_soon):
                return {**cache.value, "cached": True}

        errors: list[str] = []
        articles = self._load_news(errors)
        discussions = self._load_discussions(errors)
        today = date.today()
        initial_topics = aggregate_topic_heat(articles, discussions)
        try:
            baselines = repository.topic_heat_baselines(
                [item["topic"] for item in initial_topics], today
            )
        except Exception as exc:
            baselines = {}
            errors.append(f"热度历史：{type(exc).__name__}: {exc}")
        topics = aggregate_topic_heat(articles, discussions, baselines)
        unknown_dates = sum(item["published_at"] is None for item in articles)
        if unknown_dates:
            errors.append(f"{unknown_dates}条资讯发布时间未知，仅作抓取观察，不按最新事件或已归档新闻解释")
        try:
            repository.save_news_articles(articles)
            repository.save_topic_heat(today, topics)
        except Exception as exc:
            errors.append(f"资讯入库：{type(exc).__name__}: {exc}")

        value = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "articles": [self._serialize_article(item) for item in articles[:40]],
            "topics": topics,
            "discussions": discussions[:20],
            "sources": sorted(
                {
                    source.strip()
                    for item in articles
                    for source in item["source"].split("/")
                    if source.strip()
                }
            ),
            "errors": errors,
        }
        with self._lock:
            self._cache = IntelligenceCache(now, now + self.ttl_seconds, value)
        return {**value, "cached": False}

    @staticmethod
    def _serialize_article(item: dict[str, Any]) -> dict[str, Any]:
        return {
            **{key: value for key, value in item.items() if key not in {"content_hash", "sentiment_score"}},
            "published_at": item["published_at"].isoformat(timespec="seconds") if item["published_at"] is not None else None,
        }

    @staticmethod
    def _load_news(errors: list[str]) -> list[dict[str, Any]]:
        import akshare as ak

        sources: list[tuple[str, Callable[[], pd.DataFrame]]] = [
            ("财联社", lambda: ak.stock_news_global_cls(symbol="重点")),
            ("新浪财经", ak.stock_news_global_sina),
            ("同花顺", ak.stock_news_global_ths),
        ]
        by_hash: dict[str, dict[str, Any]] = {}
        for source, loader in sources:
            try:
                for article in normalize_news_frame(loader(), source):
                    existing = by_hash.get(article["content_hash"])
                    if existing is None:
                        by_hash[article["content_hash"]] = article
                    elif source not in existing["source"]:
                        existing["source"] = f"{existing['source']} / {source}"
            except Exception as exc:
                errors.append(f"{source}：{type(exc).__name__}: {exc}")
        return sorted(by_hash.values(), key=lambda item: item["published_at"] or datetime.min, reverse=True)

    @staticmethod
    def _load_discussions(errors: list[str]) -> list[dict[str, Any]]:
        import akshare as ak

        try:
            return normalize_discussions(ak.alternative_weibo_stock_report_js("CNHOUR24"))
        except Exception as exc:
            errors.append(f"微博舆情榜：{type(exc).__name__}: {exc}")
            return []

    @staticmethod
    def ai_status() -> dict[str, Any]:
        from quantagent.default_config import DEFAULT_CONFIG
        from quantagent.llm_clients.api_key_env import get_api_key_env

        provider = DEFAULT_CONFIG["llm_provider"]
        key_env = get_api_key_env(provider)
        configured = key_env is None or bool(os.getenv(key_env))
        return {
            "configured": configured,
            "provider": provider,
            "model": DEFAULT_CONFIG["quick_think_llm"],
            "missing_env": None if configured else key_env,
        }

    def generate_ai_analysis(
        self,
        mode: str,
        radar: dict[str, Any],
        intelligence: dict[str, Any],
        theme: str | None = None,
    ) -> dict[str, Any]:
        status = self.ai_status()
        if not status["configured"]:
            raise RuntimeError(f"AI未配置：请在 services/api/.env 设置 {status['missing_env']}")
        breadth_version = tuple((key, value.get("generated_at")) for key, value in sorted(radar.get("market_breadth", {}).items()))
        analysis_hash = hashlib.sha256(json.dumps(radar.get("verified_analysis"), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        cache_key = f"v3:{mode}:{theme or 'market'}:{radar.get('generated_at')}:{intelligence.get('generated_at')}:{breadth_version}:{analysis_hash}"
        cached = self._ai_cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < 6 * 3600:
            return {**cached[1], "cached": True}

        from quantagent.default_config import DEFAULT_CONFIG
        from quantagent.llm_clients.base_client import normalize_content
        from quantagent.llm_clients.factory import build_llm_kwargs, create_llm_client

        config = DEFAULT_CONFIG.copy()
        kwargs = build_llm_kwargs(config)
        kwargs.setdefault("max_tokens", 2200)
        client = create_llm_client(
            provider=config["llm_provider"],
            model=config["quick_think_llm"],
            base_url=config.get("backend_url"),
            **kwargs,
        ).get_llm()
        prompt = build_analysis_prompt(mode, radar, intelligence, theme)
        response = normalize_content(
            client.invoke(
                [
                    (
                        "system",
                        "你是审慎的市场研究助手。把行情、技术状态、新闻和主题热度整理成条件化情景分析。"
                        "严格区分输入事实与推断，不补造新闻、价格、关键位、概率或投资结论；没有历史统计时只用高/中/低置信度，"
                        "不用百分比伪装精确性。所有多空观点都必须给出触发条件、失效条件和反证。用简体中文输出。",
                    ),
                    ("human", prompt),
                ]
            )
        )
        result = {
            "content": str(response.content).strip(),
            "provider": status["provider"],
            "model": status["model"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "cached": False,
            "analysis_reference": radar.get("verified_analysis"),
        }
        self._ai_cache[cache_key] = (time.monotonic(), result)
        return result


def build_analysis_prompt(
    mode: str,
    radar: dict[str, Any],
    intelligence: dict[str, Any],
    theme: str | None,
) -> str:
    markets = []
    for item in radar.get("global_markets", []):
        recent_values = [value for value in item.get("sparkline", [])[-20:] if value is not None]
        markets.append(
            {
                "名称": item["name"],
                "最新价": item.get("price"),
                "日涨跌": item.get("change_percent"),
                "5日": item.get("return5"),
                "20日": item.get("return20"),
                "状态": item.get("state"),
                "数据日期": item.get("trade_date"),
                "来源": item.get("source") or (item.get("provenance") or {}).get("source_refs"),
                "20日收盘区间": {
                    "低": min(recent_values) if recent_values else None,
                    "高": max(recent_values) if recent_values else None,
                },
            }
        )
    topics = intelligence.get("topics", [])[:10]
    breadth_context = (
        f"可追溯NDX分析快照：{json.dumps(radar.get('verified_analysis'), ensure_ascii=False)}\n"
        "新三维只用上述快照；未提供、过期或不可用时明确缺失。引用analysis_id、数据日期、实际质量状态；"
        "is_current_target为false时只能作为旧日观察，不能说成今天。不得以旧广度缓存补新Breadth。\n"
        "旧版广度不进入本次AI证据，因其价格与质量口径未经新门禁确认。\n"
        "区分趋势、参与程度与回撤风险；超买可以与强趋势并存。"
        "板块当日涨跌家数占比不等于站上MA20/60的趋势广度。"
        "覆盖率不足80%时不得据此判断整个指数；纳斯达克100不等于纳斯达克综合指数。\n"
        "新闻published_at为空表示发布时间未知，fetched_at只是采集时间，不得称其刚发生。"
        "热度与词典情绪只是讨论代理，不等于盈利、估值或资金流；不要编造目标价或统计胜率。\n"
        "不同市场收盘日和币种可能不同，不能把异步报价机械解释为同日因果或精确可交易收益。\n"
    )
    articles = intelligence.get("articles", [])[:15]
    if mode == "theme":
        if not theme:
            raise ValueError("theme analysis requires a theme")
        selected_heat = next((item for item in topics if item["topic"] == theme), None)
        selected_lifecycle = next(
            (item for item in radar.get("themes", []) if theme in item["name"] or item["name"] in theme),
            None,
        )
        selected_articles = [item for item in articles if theme in item.get("topics", [])][:10]
        return (
            breadth_context +
            f"分析主题：{theme}\n热度数据：{selected_heat}\n价格生命周期：{selected_lifecycle}\n"
            f"相关新闻：{selected_articles}\n关联市场：{markets}\n\n"
            "请按研究台剧本输出：\n"
            "1. 一句话结论：当前处于什么阶段，置信度高/中/低。\n"
            "2. 证据账本：分别列出价格确认、资讯驱动、跨市场支持；每条标记【事实】或【推断】。\n"
            "3. 关键观察线：只能引用输入中已有的最新价、MA20或20日区间；数据不足就明确写无法计算。\n"
            "4. 多头/中性/空头三个情景：分别给触发条件、延续条件、失效条件，不给虚构概率。\n"
            "5. 催化剂与风险：只使用给定新闻，指出哪些信息仍缺失。\n"
            "6. 下一步观察清单：给出3至5个可以由后续行情验证的条件。\n"
            "不要给确定买卖指令，不要添加输入中不存在的事实。"
        )
    return (
        breadth_context +
        f"关联市场：{markets}\n行业前三：{radar.get('industries', [])[:3]}\n"
        f"概念前三：{radar.get('concepts', [])[:3]}\n主题生命周期：{radar.get('themes', [])}\n"
        f"资讯热度：{topics}\n最新新闻：{articles}\n\n"
        "请按研究台剧本输出：\n"
        "1. 今日结论：风险偏好、最强主线、最重要反证。\n"
        "2. 跨市场链条：哪些海外或宏观市场可能影响A股，逐条标明【事实】与【推断】。\n"
        "3. 主线确认表：列出价格与资讯共振的主题，以及热度高但价格未确认的主题。\n"
        "4. 多头/中性/空头三个市场情景：分别给触发条件、延续条件与失效条件，不给虚构概率。\n"
        "5. 关键观察线：只能使用输入中的最新价和20日收盘区间，不得自行编造点位。\n"
        "6. 下一交易日观察清单：给出3至5个可验证条件，并说明数据局限。\n"
        "所有结论必须标明依据，不构成投资建议。"
    )


intelligence_service = MarketIntelligenceService()
