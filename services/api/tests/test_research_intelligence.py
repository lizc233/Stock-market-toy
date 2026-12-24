from datetime import datetime

import pandas as pd

from quantagent.research.intelligence import (
    aggregate_topic_heat,
    build_analysis_prompt,
    extract_topics,
    normalize_news_frame,
)


def test_extract_topics_matches_multiple_financial_themes():
    topics = extract_topics("国产AI大模型带动GPU服务器与光模块需求")
    assert "人工智能" in topics
    assert "算力芯片" in topics


def test_normalize_news_frame_adds_topics_sentiment_and_hash():
    frame = pd.DataFrame(
        [
            {
                "标题": "AI服务器订单增长超预期",
                "内容": "国产算力需求增长，订单超预期",
                "发布时间": "2026-12-05 10:00:00",
                "链接": "https://example.test/news",
            }
        ]
    )
    article = normalize_news_frame(frame, "测试来源")[0]
    assert article["published_at"] == datetime(2026, 12, 5, 10, 0)
    assert "人工智能" in article["topics"]
    assert "算力芯片" in article["topics"]
    assert article["sentiment"] == "偏多"
    assert len(article["content_hash"]) == 64


def test_aggregate_topic_heat_keeps_heat_and_sentiment_explainable():
    articles = [
        {
            "source": "财联社",
            "title": "AI订单增长",
            "topics": ["人工智能"],
            "sentiment_score": 0.5,
        },
        {
            "source": "新浪财经",
            "title": "大模型需求改善",
            "topics": ["人工智能"],
            "sentiment_score": 0.3,
        },
    ]
    result = aggregate_topic_heat(articles, [], {"人工智能": 20})[0]
    assert result["topic"] == "人工智能"
    assert result["news_count"] == 2
    assert result["source_count"] == 2
    assert result["sentiment"] == "偏多"
    assert result["heat_change"] > 0


def test_aggregate_topic_heat_counts_merged_sources_separately():
    articles = [
        {
            "source": "财联社 / 新浪财经 / 同花顺",
            "title": "AI产业快讯",
            "topics": ["人工智能"],
            "sentiment_score": 0.0,
        }
    ]
    result = aggregate_topic_heat(articles, [])[0]
    assert result["source_count"] == 3


def test_build_analysis_prompt_forbids_unprovided_facts():
    prompt = build_analysis_prompt(
        "market",
        {"global_markets": [], "industries": [], "concepts": [], "themes": []},
        {"topics": [], "articles": []},
        None,
    )
    assert "不要添加" not in prompt
    assert "所有结论必须标明依据" in prompt
    assert "不得自行编造点位" in prompt
    assert "不给虚构概率" in prompt


def test_unknown_news_timestamp_remains_unknown_and_is_not_fake_latest():
    from quantagent.research.intelligence import MarketIntelligenceService
    row = normalize_news_frame(pd.DataFrame([{"标题": "未提供时间的公开报道", "发布时间": "bad-date"}]), "fixture")[0]
    assert row["published_at"] is None
    assert row["published_at_status"] == "unknown"
    assert row["fetched_at"]
    assert MarketIntelligenceService._serialize_article(row)["published_at"] is None


def test_prompt_uses_new_snapshot_and_excludes_old_breadth_payload():
    prompt = build_analysis_prompt("market", {"verified_analysis": {"analysis_id": "fixture-id", "as_of_trade_date": "2025-01-02", "is_current_target": False}, "market_breadth": {"UNTRUSTED_OLD_NUMBER": 99}}, {"articles": [], "topics": []}, None)
    assert "fixture-id" in prompt and "2025-01-02" in prompt
    assert "UNTRUSTED_OLD_NUMBER" not in prompt
    assert "fetched_at只是采集时间" in prompt


def test_unknown_news_is_not_forced_into_nonnullable_legacy_storage():
    from quantagent.research.database import ResearchRepository
    repository = ResearchRepository()
    repository._connect = lambda: (_ for _ in ()).throw(AssertionError("No database write for unknown timestamp"))
    assert repository.save_news_articles([{"published_at": None}]) == 0


def test_time_without_a_date_does_not_guess_today():
    from quantagent.research.intelligence import _published_at
    assert _published_at("10:03") is None
    assert _published_at(123) is None
    assert _published_at(pd.NaT) is None


def test_ai_cache_changes_with_verified_snapshot_and_never_calls_model_twice_for_same_input(monkeypatch):
    from types import SimpleNamespace
    from quantagent.research.intelligence import MarketIntelligenceService
    from quantagent.llm_clients import factory, base_client
    service = MarketIntelligenceService()
    monkeypatch.setattr(service, "ai_status", lambda: {"configured": True, "provider": "fixture", "model": "fixture"})
    calls = []
    def invoke(messages):
        calls.append(messages)
        return SimpleNamespace(content="fixture_summary_not_real_investment_analysis")
    monkeypatch.setattr(factory, "build_llm_kwargs", lambda config: {})
    monkeypatch.setattr(factory, "create_llm_client", lambda **kwargs: SimpleNamespace(get_llm=lambda: SimpleNamespace(invoke=invoke)))
    monkeypatch.setattr(base_client, "normalize_content", lambda response: response)
    radar = {"generated_at": "fixture", "verified_analysis": {"analysis_id": "first", "as_of_trade_date": "2025-01-02"}}
    intelligence = {"generated_at": "fixture", "articles": [], "topics": []}
    first = service.generate_ai_analysis("market", radar, intelligence)
    second = service.generate_ai_analysis("market", radar, intelligence)
    assert first["cached"] is False and second["cached"] is True
    radar["verified_analysis"] = {"analysis_id": "second", "as_of_trade_date": "2025-01-03"}
    third = service.generate_ai_analysis("market", radar, intelligence)
    assert third["cached"] is False and len(calls) == 2
    assert third["analysis_reference"]["analysis_id"] == "second"
