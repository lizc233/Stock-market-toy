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
