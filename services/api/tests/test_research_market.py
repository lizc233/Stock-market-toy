from datetime import date, timedelta

import pandas as pd

from quantagent.research.market import calculate_snapshot, exchange_prefix


def _history(days: int = 130) -> pd.DataFrame:
    start = date(2026, 1, 1)
    rows = []
    for index in range(days):
        close = 10 + index * 0.05
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": close - 0.02,
                "high": close + 0.08,
                "low": close - 0.08,
                "close": close,
                "volume": 100000 + index * 100,
                "amount": close * (100000 + index * 100),
            }
        )
    return pd.DataFrame(rows)


def test_exchange_prefix_supports_common_a_share_and_etf_codes():
    assert exchange_prefix("600036.SS", "stock") == "sh"
    assert exchange_prefix("000001.SZ", "stock") == "sz"
    assert exchange_prefix("601398", "stock") == "sh"
    assert exchange_prefix("513390", "etf") == "sh"
    assert exchange_prefix("159915", "etf") == "sz"


def test_calculate_snapshot_returns_trend_and_risk_metrics():
    snapshot = calculate_snapshot(_history())
    assert snapshot["price"] > 10
    assert snapshot["ma20"] > snapshot["ma60"]
    assert snapshot["return20"] > 0
    assert snapshot["signal"] == "偏多"
    assert snapshot["score"] >= 65
    assert snapshot["bollinger_state"] in {"中轨附近", "中轨上", "上轨外"}
    assert snapshot["kdj_state"] in {"多头", "金叉", "空头", "死叉"}
    assert snapshot["rsi6"] is not None
    assert snapshot["rsi14"] is not None
    assert snapshot["rsi24"] is not None
    assert snapshot["macd_state"] in {"红柱", "绿柱", "金叉", "死叉"}
    assert snapshot["atr14_percent"] is not None
    assert set(snapshot["factor_scores"]) == {"ma_structure", "macd_confirmation"}
    assert snapshot["temperature"] == "超买"
    assert snapshot["risk"]["level"] in {"中", "高"}
    assert snapshot["ma20"] > snapshot["ma30"] > snapshot["ma60"]
    assert len(snapshot["sparkline"]) == 60
    assert snapshot["history_days"] == 130


def test_calculate_snapshot_rejects_too_little_history():
    try:
        calculate_snapshot(_history(1))
    except ValueError as exc:
        assert "two valid trading days" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_insufficient_history_does_not_produce_neutral_or_safe_signal():
    snapshot = calculate_snapshot(_history(15))
    assert snapshot["score"] is None
    assert snapshot["signal"] == "数据不足"
    assert snapshot["risk"]["level"] == "数据不足"


def test_volume_does_not_double_count_into_price_trend():
    history = _history()
    baseline = calculate_snapshot(history)
    history.loc[history.index[-5:], "volume"] *= 10
    active = calculate_snapshot(history)
    assert active["score"] == baseline["score"]
    assert active["participation"]["state"] == "放量"


def test_flat_price_is_neutral_and_rsi_is_not_overbought():
    history = _history()
    for column in ("open", "high", "low", "close"):
        history[column] = 10.0
    snapshot = calculate_snapshot(history)
    assert snapshot["score"] == 50
    assert snapshot["signal"] == "中性"
    assert snapshot["rsi14"] == 50
    assert snapshot["temperature"] == "常态"
