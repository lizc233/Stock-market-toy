from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from quantagent.research.assessment import assess_market


def exchange_prefix(symbol: str, asset_type: str) -> str:
    code = symbol.strip().upper().split(".", 1)[0]
    if not code.isdigit() or len(code) != 6:
        raise ValueError(f"unsupported China market symbol: {symbol}")
    if asset_type == "etf":
        return "sh" if code.startswith(("5", "6")) else "sz"
    if code.startswith(("4", "8")):
        return "bj"
    return "sh" if code.startswith(("5", "6", "9")) else "sz"


def normalize_history(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        raise ValueError("upstream returned no history")
    normalized = frame.copy()
    normalized.columns = [str(column).strip().lower() for column in normalized.columns]
    required = {"date", "open", "high", "low", "close", "volume"}
    missing = required.difference(normalized.columns)
    if missing:
        raise ValueError(f"history is missing columns: {', '.join(sorted(missing))}")
    normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce")
    for column in ("open", "high", "low", "close", "volume", "amount", "turnover"):
        if column in normalized.columns:
            normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
    normalized = normalized.dropna(subset=["date", "close"]).sort_values("date")
    normalized = normalized.drop_duplicates(subset=["date"], keep="last")
    if len(normalized) < 2:
        raise ValueError("at least two valid trading days are required")
    return normalized.tail(260).reset_index(drop=True)


def _finite(value: float | int | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _period_return(close: pd.Series, periods: int) -> float | None:
    if len(close) <= periods:
        return None
    base = float(close.iloc[-periods - 1])
    if base == 0:
        return None
    return (float(close.iloc[-1]) / base - 1) * 100


def _rsi(close: pd.Series, periods: int = 14) -> float | None:
    if len(close) <= periods:
        return None
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(periods).mean().iloc[-1]
    loss = -delta.clip(upper=0).rolling(periods).mean().iloc[-1]
    if pd.isna(gain) or pd.isna(loss):
        return None
    if gain == 0 and loss == 0:
        return 50.0
    if loss == 0:
        return 100.0
    relative_strength = gain / loss
    return 100 - 100 / (1 + relative_strength)


def _value(series: pd.Series) -> float | None:
    if series.empty or pd.isna(series.iloc[-1]):
        return None
    return float(series.iloc[-1])


def calculate_snapshot(frame: pd.DataFrame) -> dict[str, Any]:
    history = normalize_history(frame)
    close = history["close"].astype(float)
    latest = history.iloc[-1]
    previous = history.iloc[-2]
    latest_close = float(latest["close"])
    previous_close = float(previous["close"])
    change = latest_close - previous_close
    change_percent = change / previous_close * 100 if previous_close else 0.0

    ma20 = close.rolling(20).mean().iloc[-1] if len(close) >= 20 else None
    ma60 = close.rolling(60).mean().iloc[-1] if len(close) >= 60 else None
    ma120 = close.rolling(120).mean().iloc[-1] if len(close) >= 120 else None
    returns = close.pct_change().dropna()
    volatility = returns.tail(60).std(ddof=0) * math.sqrt(250) * 100 if len(returns) else None
    drawdown_window = close.tail(120)
    drawdown = drawdown_window / drawdown_window.cummax() - 1
    max_drawdown = drawdown.min() * 100
    return20 = _period_return(close, 20)
    return60 = _period_return(close, 60)
    rsi6 = _rsi(close, 6)
    rsi14 = _rsi(close, 14)
    rsi24 = _rsi(close, 24)

    bollinger_mid = close.rolling(20).mean()
    bollinger_std = close.rolling(20).std(ddof=0)
    bollinger_upper = bollinger_mid + 2 * bollinger_std
    bollinger_lower = bollinger_mid - 2 * bollinger_std
    bollinger_mid_value = _value(bollinger_mid)
    bollinger_upper_value = _value(bollinger_upper)
    bollinger_lower_value = _value(bollinger_lower)
    bollinger_position = None
    bollinger_bandwidth = None
    if (
        bollinger_upper_value is not None
        and bollinger_lower_value is not None
        and bollinger_upper_value != bollinger_lower_value
    ):
        bollinger_position = (
            (latest_close - bollinger_lower_value)
            / (bollinger_upper_value - bollinger_lower_value)
            * 100
        )
    if bollinger_mid_value:
        bollinger_bandwidth = (
            (bollinger_upper_value - bollinger_lower_value) / bollinger_mid_value * 100
            if bollinger_upper_value is not None and bollinger_lower_value is not None
            else None
        )

    low9 = history["low"].astype(float).rolling(9).min()
    high9 = history["high"].astype(float).rolling(9).max()
    price_range = (high9 - low9).replace(0, float("nan"))
    rsv = (close - low9) / price_range * 100
    k_series = rsv.ewm(alpha=1 / 3, adjust=False).mean()
    d_series = k_series.ewm(alpha=1 / 3, adjust=False).mean()
    j_series = 3 * k_series - 2 * d_series
    k_value = _value(k_series)
    d_value = _value(d_series)
    j_value = _value(j_series)
    previous_k = float(k_series.iloc[-2]) if len(k_series) >= 2 and pd.notna(k_series.iloc[-2]) else None
    previous_d = float(d_series.iloc[-2]) if len(d_series) >= 2 and pd.notna(d_series.iloc[-2]) else None

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif_series = ema12 - ema26
    dea_series = dif_series.ewm(span=9, adjust=False).mean()
    macd_histogram = (dif_series - dea_series) * 2
    dif_value = _value(dif_series)
    dea_value = _value(dea_series)
    macd_value = _value(macd_histogram)
    previous_dif = float(dif_series.iloc[-2]) if len(dif_series) >= 2 else None
    previous_dea = float(dea_series.iloc[-2]) if len(dea_series) >= 2 else None

    previous_close_series = close.shift(1)
    true_range = pd.concat(
        [
            history["high"].astype(float) - history["low"].astype(float),
            (history["high"].astype(float) - previous_close_series).abs(),
            (history["low"].astype(float) - previous_close_series).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr14 = _value(true_range.rolling(14).mean())
    atr14_percent = atr14 / latest_close * 100 if atr14 and latest_close else None

    volume = history["volume"].astype(float)
    volume5 = volume.tail(5).mean() if len(volume) >= 5 else None
    volume20 = volume.tail(20).mean() if len(volume) >= 20 else None
    volume_ratio = volume5 / volume20 if volume5 is not None and volume20 else None

    reasons: list[str] = []
    risks: list[str] = []
    if ma20 is not None:
        if latest_close >= ma20:
            reasons.append("收盘价位于 MA20 上方")
        else:
            risks.append("收盘价跌破 MA20")
    if ma20 is not None and ma60 is not None:
        if ma20 >= ma60:
            reasons.append("MA20 高于 MA60")
        else:
            risks.append("MA20 低于 MA60")
    if return20 is not None:
        if return20 > 3:
            reasons.append("20 日动量为正")
        elif return20 < -3:
            risks.append("20 日动量偏弱")

    bollinger_state = "数据不足"
    if bollinger_position is not None:
        if bollinger_position > 100:
            bollinger_state = "上轨外"
            risks.append("价格突破布林上轨，短线可能过热")
        elif bollinger_position >= 55:
            bollinger_state = "中轨上"
            reasons.append("价格运行在布林中轨上方")
        elif bollinger_position >= 45:
            bollinger_state = "中轨附近"
        elif bollinger_position >= 0:
            bollinger_state = "中轨下"
            risks.append("价格运行在布林中轨下方")
        else:
            bollinger_state = "下轨外"
            risks.append("价格跌破布林下轨")

    kdj_state = "数据不足"
    if k_value is not None and d_value is not None:
        crossed_up = previous_k is not None and previous_d is not None and previous_k <= previous_d and k_value > d_value
        crossed_down = previous_k is not None and previous_d is not None and previous_k >= previous_d and k_value < d_value
        if crossed_up:
            kdj_state = "金叉"
            reasons.append("KDJ 形成金叉")
        elif crossed_down:
            kdj_state = "死叉"
            risks.append("KDJ 形成死叉")
        elif k_value > d_value:
            kdj_state = "多头"
        else:
            kdj_state = "空头"
        if j_value is not None and j_value > 100:
            risks.append("KDJ 的 J 值高于 100")
        elif j_value is not None and j_value < 0:
            risks.append("KDJ 的 J 值低于 0")

    if rsi14 is not None:
        if rsi14 >= 75:
            risks.append("RSI 偏高，短线可能拥挤")
        elif rsi14 <= 25:
            risks.append("RSI 超卖但尚未确认反转")
        elif rsi14 >= 55:
            reasons.append("RSI 位于强势区间")
        elif rsi14 <= 45:
            risks.append("RSI 位于弱势区间")

    macd_state = "数据不足"
    if dif_value is not None and dea_value is not None and macd_value is not None:
        crossed_up = previous_dif is not None and previous_dea is not None and previous_dif <= previous_dea and dif_value > dea_value
        crossed_down = previous_dif is not None and previous_dea is not None and previous_dif >= previous_dea and dif_value < dea_value
        if crossed_up:
            macd_state = "金叉"
            reasons.append("MACD 形成金叉")
        elif crossed_down:
            macd_state = "死叉"
            risks.append("MACD 形成死叉")
        elif macd_value > 0:
            macd_state = "红柱"
        else:
            macd_state = "绿柱"

    if volume_ratio is not None and volume_ratio >= 1.2:
        if change_percent > 0:
            reasons.append("上涨伴随量能放大")
        elif change_percent < 0:
            risks.append("下跌伴随量能放大")

    if max_drawdown <= -15:
        risks.append("近 120 日回撤较大")
    if volatility is not None and volatility >= 40:
        risks.append("60 日波动率偏高")
    if atr14_percent is not None and atr14_percent >= 4:
        risks.append("ATR 显示日内波动偏高")

    assessment = assess_market(history, {
        "macd_dif": dif_value,
        "macd_dea": dea_value,
        "rsi14": rsi14,
        "volume_ratio": _finite(volume_ratio),
        "atr14_percent": atr14_percent,
    })

    sparkline = [
        {"date": row.date.strftime("%Y-%m-%d"), "close": _finite(row.close, 4)}
        for row in history.tail(60).itertuples()
    ]
    return {
        "trade_date": latest["date"].strftime("%Y-%m-%d"),
        "price": _finite(latest_close, 4),
        "change": _finite(change, 4),
        "change_percent": _finite(change_percent),
        "open": _finite(latest.get("open"), 4),
        "high": _finite(latest.get("high"), 4),
        "low": _finite(latest.get("low"), 4),
        "volume": _finite(latest.get("volume"), 0),
        "amount": _finite(latest.get("amount"), 0),
        "turnover": _finite(latest.get("turnover"), 4),
        "ma20": _finite(ma20, 4),
        "ma60": _finite(ma60, 4),
        "ma120": _finite(ma120, 4),
        "return20": _finite(return20),
        "return60": _finite(return60),
        "volatility60": _finite(volatility),
        "max_drawdown120": _finite(max_drawdown),
        "rsi14": _finite(rsi14),
        "rsi6": _finite(rsi6),
        "rsi24": _finite(rsi24),
        "bollinger_mid": _finite(bollinger_mid_value, 4),
        "bollinger_upper": _finite(bollinger_upper_value, 4),
        "bollinger_lower": _finite(bollinger_lower_value, 4),
        "bollinger_position": _finite(bollinger_position),
        "bollinger_bandwidth": _finite(bollinger_bandwidth),
        "bollinger_state": bollinger_state,
        "kdj_k": _finite(k_value),
        "kdj_d": _finite(d_value),
        "kdj_j": _finite(j_value),
        "kdj_state": kdj_state,
        "macd_dif": _finite(dif_value, 4),
        "macd_dea": _finite(dea_value, 4),
        "macd_histogram": _finite(macd_value, 4),
        "macd_state": macd_state,
        "atr14": _finite(atr14, 4),
        "atr14_percent": _finite(atr14_percent),
        "volume_ratio": _finite(volume_ratio),
        **assessment,
        "reasons": reasons[:5],
        "risks": risks[:5],
        "sparkline": sparkline,
        "history_days": len(history),
    }


@dataclass
class CacheEntry:
    created_at: float
    expires_at: float
    value: dict[str, Any]


class MarketService:
    def __init__(self, ttl_seconds: int = 600) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: dict[tuple[str, str], CacheEntry] = {}
        self._lock = threading.Lock()

    def _history(self, symbol: str, asset_type: str) -> tuple[pd.DataFrame, str]:
        import akshare as ak

        code = symbol.split(".", 1)[0]
        prefixed = f"{exchange_prefix(symbol, asset_type)}{code}"
        end_date = date.today().strftime("%Y%m%d")
        start_date = (date.today() - timedelta(days=420)).strftime("%Y%m%d")
        if asset_type == "etf":
            return ak.fund_etf_hist_sina(symbol=prefixed), "新浪财经 ETF 日线"
        try:
            return (
                ak.stock_zh_a_hist_sina(
                    symbol=prefixed,
                    period="daily",
                    start_date=start_date,
                    end_date=end_date,
                    adjust="qfq",
                ),
                "新浪财经 A 股前复权日线",
            )
        except Exception as first_error:
            try:
                return (
                    ak.stock_zh_a_hist_tx(
                        symbol=prefixed,
                        start_date=start_date,
                        end_date=end_date,
                        adjust="qfq",
                    ),
                    "腾讯证券 A 股前复权日线",
                )
            except Exception as second_error:
                raise RuntimeError(f"新浪: {first_error}; 腾讯: {second_error}") from second_error

    def snapshot(self, symbol: str, asset_type: str, force: bool = False) -> dict[str, Any]:
        key = (symbol.upper(), asset_type.lower())
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(key)
            force_is_too_soon = cached and now - cached.created_at < 60
            if cached and cached.expires_at > now and (not force or force_is_too_soon):
                return {**cached.value, "cached": True}

        frame, source = self._history(symbol, asset_type)
        value = {
            **calculate_snapshot(frame),
            "source": source,
            "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "cached": False,
        }
        with self._lock:
            self._cache[key] = CacheEntry(
                created_at=now,
                expires_at=now + self.ttl_seconds,
                value=value,
            )
        return value


market_service = MarketService()

