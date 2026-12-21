from datetime import date, timedelta

import pandas as pd

from quantagent.research.radar import (
    MarketRadarService,
    analyze_theme,
    normalize_board_frame,
    normalize_board_leaders,
    normalize_sina_board_leader_frame,
    normalize_ths_board_leader_frame,
    summarize_global_history,
)


def test_normalize_board_frame_calculates_breadth_and_ranking():
    frame = pd.DataFrame(
        [
            {
                "板块名称": "银行",
                "板块代码": "BK0475",
                "涨跌幅": 1.2,
                "换手率": 0.8,
                "上涨家数": 30,
                "下跌家数": 10,
                "领涨股票": "示例银行",
            },
            {
                "板块名称": "软件开发",
                "板块代码": "BK0737",
                "涨跌幅": 2.4,
                "上涨家数": 45,
                "下跌家数": 5,
            },
        ]
    )
    rows = normalize_board_frame(frame, "industry")
    assert rows[0]["name"] == "软件开发"
    assert rows[0]["rank"] == 1
    assert rows[0]["breadth"] == 90
    assert rows[1]["breadth"] == 75


def test_normalize_board_leaders_ranks_market_participation_transparently():
    frame = pd.DataFrame(
        [
            {"代码": "600001", "名称": "成交龙头", "最新价": 12, "涨跌幅": 2, "成交额": 9_000_000_000, "换手率": 3, "市盈率-动态": 8, "市净率": 1.1},
            {"代码": "600002", "名称": "涨停小票", "最新价": 8, "涨跌幅": 10, "成交额": 200_000_000, "换手率": 18, "市盈率-动态": 40, "市净率": 5},
            {"代码": "600003", "名称": "普通股票", "最新价": 6, "涨跌幅": -1, "成交额": 500_000_000, "换手率": 1, "市盈率-动态": 12, "市净率": 1.5},
        ]
    )
    leaders = normalize_board_leaders(frame)
    assert leaders[0]["name"] == "成交龙头"
    assert leaders[0]["rank"] == 1
    assert leaders[0]["validation_score"] > leaders[-1]["validation_score"]
    assert "成交活跃" in leaders[0]["reasons"]


def test_normalize_board_leaders_accepts_ths_units_and_columns():
    frame = pd.DataFrame(
        [{"代码": "601939", "名称": "建设银行", "现价": "8.12", "涨跌幅(%)": "1.5", "成交额": "12.5亿", "换手(%)": "0.8", "市盈率": "7.2"}]
    )
    leader = normalize_board_leaders(normalize_ths_board_leader_frame(frame))[0]
    assert leader["amount"] == 1_250_000_000
    assert leader["turnover"] == 0.8
    assert leader["pe"] == 7.2


def test_normalize_board_leaders_accepts_sina_columns():
    frame = pd.DataFrame(
        [{"symbol": "sh601939", "name": "建设银行", "trade": 8.12, "changepercent": 1.5, "amount": 1_250_000_000, "turnoverratio": 0.8, "per": 7.2, "pb": 0.7}]
    )
    leader = normalize_board_leaders(normalize_sina_board_leader_frame(frame))[0]
    assert leader["name"] == "建设银行"
    assert leader["pb"] == 0.7


def test_board_leaders_uses_ths_and_cools_down_eastmoney(monkeypatch):
    import akshare as ak

    service = MarketRadarService()
    calls = {"eastmoney": 0}

    def rate_limited(*, symbol: str):
        calls["eastmoney"] += 1
        raise RuntimeError("push2 temporary rate limit")

    fallback = [{"rank": 1, "code": "601939", "name": "建设银行", "validation_score": 90, "reasons": ["成交活跃"]}]
    monkeypatch.setattr(ak, "stock_board_industry_cons_em", rate_limited)
    monkeypatch.setattr(service, "_load_ths_board_leaders", lambda kind, name: fallback)
    monkeypatch.setattr(service, "_load_sina_board_leaders", lambda kind, name: [])

    first = service.board_leaders("industry", "银行")
    second = service.board_leaders("industry", "证券")

    assert calls["eastmoney"] == 1
    assert first["source"].startswith("同花顺")
    assert second["source"].startswith("同花顺")
    assert any("冷却期" in warning for warning in second["warnings"])


def _theme_history(days: int = 50) -> pd.DataFrame:
    start = date(2026, 1, 1)
    rows = []
    for index in range(days):
        close = 100 + index * 0.9
        rows.append(
            {
                "日期": start + timedelta(days=index),
                "收盘": close,
                "成交额": 100_000_000 if index < days - 5 else 180_000_000,
            }
        )
    return pd.DataFrame(rows)


def test_analyze_theme_marks_confirmed_or_accelerating_strength():
    theme = analyze_theme(
        _theme_history(),
        {
            "kind": "concept",
            "name": "人工智能",
            "code": "BK0800",
            "change_percent": 2.5,
            "breadth": 80,
        },
    )
    assert theme["stage"] in {"确认", "加速", "拥挤"}
    assert theme["price_confirmed"] is True
    assert theme["return5"] > 0
    assert theme["return20"] > 0
    assert theme["activity_ratio"] > 1
    assert len(theme["sparkline"]) == 30


def test_summarize_global_history_exposes_trend_and_period_returns():
    index = pd.date_range("2026-01-01", periods=40, freq="D")
    frame = pd.DataFrame({"Close": [100 + value for value in range(40)]}, index=index)
    result = summarize_global_history(
        frame,
        {"key": "nasdaq", "name": "纳斯达克", "symbol": "^IXIC", "group": "海外"},
    )
    assert result["state"] == "强势"
    assert result["return5"] > 0
    assert result["return20"] > result["return5"]
    assert result["above_ma20"] is True
    assert len(result["sparkline"]) == 30


def test_summarize_global_history_uses_a_date_column_from_akshare():
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=30, freq="D").date,
            "close": [100 + value for value in range(30)],
        }
    )
    result = summarize_global_history(
        frame,
        {"key": "shanghai", "name": "上证指数", "symbol": "000001.SS", "group": "A股"},
    )
    assert result["trade_date"] == "2026-01-30"
