from __future__ import annotations

from typing import Any

import pandas as pd


def assess_market(history: pd.DataFrame, metrics: dict[str, Any]) -> dict[str, Any]:
    close = history["close"].astype(float)
    latest = float(close.iloc[-1])
    averages = {period: close.rolling(period).mean() for period in (20, 30, 60)}
    enough = len(close) >= 65
    trend_score = None
    components = {}
    trend = "数据不足"
    phase = "数据不足"
    if enough:
        ma20, ma30, ma60 = (float(averages[period].iloc[-1]) for period in (20, 30, 60))
        differences = [latest - ma20, ma20 - ma30, ma30 - ma60, ma60 - float(averages[60].iloc[-6])]
        structure = sum(1 if difference > 0 else -1 if difference < 0 else 0 for difference in differences) / 4
        macd_difference = metrics["macd_dif"] - metrics["macd_dea"]
        macd = 1 if macd_difference > 0 else -1 if macd_difference < 0 else 0
        components = {"ma_structure": round(structure * 35, 2), "macd_confirmation": macd * 15}
        trend_score = round(50 + sum(components.values()), 2)
        trend = "偏多" if trend_score >= 65 else "偏空" if trend_score <= 35 else "中性"
        recovering = latest > ma20 and ma20 > float(averages[20].iloc[-6])
        phase = "中期向上" if trend == "偏多" and ma30 > ma60 else "短线转强待确认" if recovering else "中期偏弱" if trend == "偏空" else "震荡观察"

    rsi = metrics.get("rsi14")
    temperature = "数据不足" if rsi is None else "超买" if rsi >= 75 else "超卖" if rsi <= 25 else "常态"
    volume_ratio = metrics.get("volume_ratio")
    participation = "数据不足" if volume_ratio is None else "放量" if volume_ratio >= 1.2 else "缩量" if volume_ratio < 0.8 else "量能平稳"
    previous_high = float(history["high"].iloc[:-1].tail(60).max())
    current_drawdown = (latest / close.tail(120).max() - 1) * 100
    ma20_value = float(averages[20].iloc[-1]) if len(close) >= 20 else None
    deviation = (latest / ma20_value - 1) * 100 if ma20_value else None
    atr = metrics.get("atr14_percent")
    atr_units = abs(deviation) / atr if deviation is not None and atr else None
    risk_reasons = []
    if temperature == "超买":
        risk_reasons.append("RSI≥75，短期超买")
    if atr_units is not None and atr_units >= 2:
        risk_reasons.append("偏离MA20达到2倍ATR以上")
    if atr is not None and atr >= 4:
        risk_reasons.append("ATR/价格≥4%，波动较高")
    if current_drawdown <= -10:
        risk_reasons.append("距离近120日收盘高点回撤≥10%")
    risk_available = len(close) >= 60 and atr is not None and rsi is not None
    risk_level = "数据不足" if not risk_available else "高" if len(risk_reasons) >= 2 else "中" if risk_reasons else "低"
    return {
        "assessment_version": "dimensions-v2",
        "ma30": round(float(averages[30].iloc[-1]), 4) if len(close) >= 30 else None,
        "score": trend_score,
        "signal": trend,
        "factor_scores": components,
        "trend": {"state": trend, "phase": phase, "score": trend_score, "components": components, "sufficient_history": enough},
        "participation": {"state": participation, "volume_ratio": volume_ratio, "breadth": None},
        "temperature": temperature,
        "risk": {
            "level": risk_level,
            "reasons": risk_reasons,
            "previous_high60": round(previous_high, 4),
            "distance_to_high60": round((latest / previous_high - 1) * 100, 2) if previous_high else None,
            "current_drawdown120": round(current_drawdown, 2),
            "deviation_ma20": round(deviation, 2) if deviation is not None else None,
        },
    }
