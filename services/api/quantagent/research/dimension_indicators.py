from __future__ import annotations

from datetime import date
import hashlib
import json
import math

import pandas as pd

from quantagent.research.analysis_config import AnalysisConfig


INDICATOR_VERSION = "indicators-v1"


def seeded_average(values: pd.Series, period: int, alpha: float) -> pd.Series:
    if period < 1 or not 0 < alpha <= 1:
        raise ValueError("invalid recurrence parameters")
    values = values.astype(float)
    if not values.map(math.isfinite).all():
        raise ValueError("recurrence input must be finite and contiguous")
    result = pd.Series(float("nan"), index=values.index, dtype=float)
    if len(values) >= period:
        result.iloc[period - 1] = float(values.iloc[:period].mean())
        for position in range(period, len(values)):
            result.iloc[position] = alpha * values.iloc[position] + (1 - alpha) * result.iloc[position - 1]
    return result


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    changes = close.astype(float).diff().iloc[1:]
    gains = seeded_average(changes.clip(lower=0), period, 1 / period)
    losses = seeded_average(-changes.clip(upper=0), period, 1 / period)
    result = 100 - 100 / (1 + gains / losses)
    result.loc[gains.eq(0) & losses.eq(0)] = 50.0
    result.loc[gains.gt(0) & losses.eq(0)] = 100.0
    return result.reindex(close.index)


def wilder_atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    previous = frame["close"].shift(1)
    ranges = pd.concat([frame["high"] - frame["low"], (frame["high"] - previous).abs(), (frame["low"] - previous).abs()], axis=1).max(axis=1).iloc[1:]
    return seeded_average(ranges, period, 1 / period).reindex(frame.index)


def _tail_length(valid: pd.Series) -> int:
    count = 0
    for value in reversed(valid.tolist()):
        if not value:
            break
        count += 1
    return count


def _number(value) -> float | None:
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else None


def calculate_indicators(rows: pd.DataFrame, sessions: pd.DatetimeIndex, *, target_date: date, config: AnalysisConfig | None = None) -> dict:
    config = config or AnalysisConfig()
    axis = pd.DatetimeIndex(sessions)
    target = pd.Timestamp(target_date)
    if axis.tz is not None or axis.hasnans or axis.has_duplicates or not axis.is_monotonic_increasing or not axis.equals(axis.normalize()):
        raise ValueError("invalid_expected_session_axis")
    axis = axis[axis <= target]
    if axis.empty or axis[-1] != target:
        raise ValueError("target_missing_from_expected_sessions")
    required = {"trade_date", "open", "high", "low", "close", "is_complete", "quality_status"}
    if not required.issubset(rows.columns):
        raise ValueError("missing_audited_columns")
    frame = rows.copy(deep=True)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise")
    if frame["trade_date"].dt.tz is not None or frame["trade_date"].isna().any() or not frame["trade_date"].equals(frame["trade_date"].dt.normalize()):
        raise ValueError("audited_dates_must_be_exchange_date_labels")
    frame = frame.loc[frame["trade_date"] <= target]
    if frame["trade_date"].duplicated().any():
        raise ValueError("duplicate_audited_dates")
    frame = frame.set_index("trade_date").reindex(axis)
    numeric = frame[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    eligible = frame["is_complete"].eq(True) & frame["quality_status"].isin(["pass", "warning"])
    finite = numeric.apply(lambda column: column.map(lambda value: pd.notna(value) and math.isfinite(value) and value > 0))
    close_valid = eligible & finite["close"]
    ohlc_valid = eligible & finite.all(axis=1) & numeric["high"].ge(numeric.max(axis=1)) & numeric["low"].le(numeric.min(axis=1))
    close_count, risk_count = _tail_length(close_valid), _tail_length(ohlc_valid)
    close = numeric["close"].iloc[-min(close_count, config.input_sessions):] if close_count else pd.Series(dtype=float)
    risk_frame = numeric.iloc[-min(risk_count, config.input_sessions):] if risk_count else numeric.iloc[:0]
    metrics = {}

    def metric(name: str, value, unit: str, required_sessions: int, *, risk: bool = False, recursive: bool = False, formula: str) -> None:
        count = risk_count if risk else close_count
        used = risk_frame if risk else close
        metrics[name] = {"value": _number(value), "unit": unit, "required_sessions": required_sessions,
                         "contiguous_valid_sessions": count, "available": count >= required_sessions and _number(value) is not None,
                         "provisional_seed": recursive and count < config.input_sessions,
                         "window_start": used.index[0 if recursive or len(used) < required_sessions else -required_sessions].strftime("%Y-%m-%d") if len(used) else None,
                         "input_window_start": used.index[0].strftime("%Y-%m-%d") if len(used) else None,
                         "as_of_trade_date": target_date.isoformat(), "formula": formula}

    latest = close.iloc[-1] if len(close) else None
    metric("close", latest, "index_point", 1, formula="C[T]")
    for period in (20, 60, 120):
        average = close.rolling(period, min_periods=period).mean()
        metric(f"ma{period}", average.iloc[-1] if len(close) else None, "index_point", period, formula=f"mean(C[T-{period - 1}:T])")
        slope = (average.iloc[-1] / average.iloc[-6] - 1) * 100 if len(close) >= period + 5 else None
        metric(f"slope_ma{period}_5_pct", slope, "percent", period + 5, formula=f"100*(MA{period}[T]/MA{period}[T-5]-1)")
    for period in (5, 20, 60):
        value = (latest / close.iloc[-period - 1] - 1) * 100 if len(close) > period else None
        metric(f"return{period}_pct", value, "percent", period + 1, formula=f"100*(C[T]/C[T-{period}]-1)")
    ema12, ema26 = seeded_average(close, 12, 2 / 13), seeded_average(close, 26, 2 / 27)
    dif = ema12 - ema26
    dea = seeded_average(dif.iloc[25:], 9, 2 / 10).reindex(close.index)
    histogram = 2 * (dif - dea)
    for name, series, needed, formula in (("macd_dif", dif, 26, "EMA12-EMA26"), ("macd_dea", dea, 34, "EMA9(DIF), first 9 valid DIF SMA seed"), ("macd_histogram", histogram, 34, "2*(DIF-DEA)")):
        metric(name, series.iloc[-1] if len(close) else None, "index_point", needed, recursive=True, formula=formula)
    dif_value = metrics["macd_dif"]["value"]
    metric("dif_close_pct", 100 * dif_value / latest if dif_value is not None and latest else None, "percent", 26, recursive=True, formula="100*DIF/C; observation only")
    deltas = histogram.diff().iloc[34:]
    direction = None
    streak = 0
    if len(deltas):
        direction = "up" if deltas.iloc[-1] > 0 else "down" if deltas.iloc[-1] < 0 else "flat"
        for value in reversed(deltas.tolist()):
            value_direction = "up" if value > 0 else "down" if value < 0 else "flat"
            if value_direction != direction:
                break
            streak += 1
    observations = {"histogram_changes": [{"trade_date": day.strftime("%Y-%m-%d"), "delta": _number(value)} for day, value in deltas.tail(5).items()],
                    "histogram_change_direction": direction, "same_direction_sessions": streak,
                    "streak_is_window_bounded": True, "histogram_sign": None,
                    "magnitude_direction": None, "negative_bar_narrowing": False,
                    "scoring_weight": 0, "note": "MACD各指标相关；数值上升不等于绝对幅度扩大；仅观察，不额外计分"}
    if len(close) >= 35:
        current, earlier = histogram.iloc[-1], histogram.iloc[-2]
        observations["histogram_sign"] = "positive" if current > 0 else "negative" if current < 0 else "zero"
        magnitude_change = abs(current) - abs(earlier)
        observations["magnitude_direction"] = "expanding" if magnitude_change > 0 else "narrowing" if magnitude_change < 0 else "flat"
        observations["negative_bar_narrowing"] = bool(earlier < current < 0)
    risk_close = risk_frame["close"]
    rsi = wilder_rsi(risk_close)
    atr = wilder_atr(risk_frame)
    metric("rsi14_wilder", rsi.iloc[-1] if len(risk_close) else None, "0_to_100", 15, risk=True, recursive=True, formula="Wilder RSI14, first 14 changes SMA seed; flat=50")
    atr_value = atr.iloc[-1] if len(risk_close) else None
    metric("atr14_wilder", atr_value, "index_point", 15, risk=True, recursive=True, formula="Wilder(TR,14); first row without previous close excluded")
    metric("atr14_pct", 100 * atr_value / risk_close.iloc[-1] if len(risk_close) else None, "percent", 15, risk=True, recursive=True, formula="100*ATR14/C")
    for period in (20, 60):
        log_returns = risk_close.map(math.log).diff().iloc[1:]
        volatility = log_returns.iloc[-period:].std(ddof=1) * math.sqrt(252) * 100 if len(risk_close) > period else None
        metric(f"hv{period}_pct", volatility, "annualized_percent", period + 1, risk=True, formula=f"100*std(last {period} log returns,ddof=1)*sqrt(252)")
    deviation = 100 * (risk_close.iloc[-1] / risk_close.tail(20).mean() - 1) if len(risk_close) >= 20 else None
    drawdown = 100 * (1 - risk_close.iloc[-1] / risk_close.tail(120).max()) if len(risk_close) >= 120 else None
    metric("deviation_ma20_pct", deviation, "percent", 20, risk=True, formula="100*(C/MA20-1)")
    metric("drawdown120_pct", drawdown, "percent", 120, risk=True, formula="100*(1-C/max(last 120 closes including T))")
    evidence = numeric.tail(config.input_sessions).copy()
    evidence["close_eligible"] = close_valid.tail(config.input_sessions)
    evidence["ohlc_eligible"] = ohlc_valid.tail(config.input_sessions)
    evidence.insert(0, "trade_date", evidence.index.strftime("%Y-%m-%d"))
    records = [{"trade_date": record["trade_date"], "close_eligible": bool(record["close_eligible"]),
                "ohlc_eligible": bool(record["ohlc_eligible"]),
                **{column: _number(record[column]) for column in ("open", "high", "low", "close")}}
               for record in evidence.to_dict("records")]
    digest = hashlib.sha256(json.dumps(records, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"indicator_version": INDICATOR_VERSION, "as_of_trade_date": target_date.isoformat(),
            "input_hash": digest, "metrics": metrics, "macd_observations": observations,
            "readiness": {"required_sessions": config.input_sessions, "close_contiguous_sessions": close_count,
                          "ohlc_contiguous_sessions": risk_count, "trend_ready": close_count >= config.input_sessions,
                          "risk_ready": risk_count >= config.input_sessions,
                          "close_window_start": close.index[0].strftime("%Y-%m-%d") if len(close) else None,
                          "risk_window_start": risk_close.index[0].strftime("%Y-%m-%d") if len(risk_close) else None}}
