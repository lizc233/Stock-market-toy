from __future__ import annotations

import copy
from datetime import date, datetime, timezone
import hashlib
from importlib.metadata import version
import math
from pathlib import Path
import platform

from quantagent.research.analysis_config import AnalysisConfig
from quantagent.research.data_quality import QUALITY_VERSION
from quantagent.research.dimension_indicators import INDICATOR_VERSION, calculate_indicators
from quantagent.research.history import HistoryResult


TREND_VERSION = "trend-rule-v1"
RISK_VERSION = "risk-rule-v1"
TREND_METRICS = ("close", "ma20", "ma60", "ma120", "slope_ma20_5_pct", "slope_ma60_5_pct", "slope_ma120_5_pct",
                 "macd_dif", "macd_dea", "macd_histogram", "dif_close_pct", "return5_pct", "return20_pct", "return60_pct")
RISK_METRICS = ("rsi14_wilder", "atr14_wilder", "atr14_pct", "hv20_pct", "hv60_pct", "deviation_ma20_pct", "drawdown120_pct")


def _clip(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def _sign(value: float) -> int:
    return 1 if value > 0 else -1 if value < 0 else 0


def _values(metrics: dict, names: tuple[str, ...]) -> dict:
    result = {name: metrics.get(name, {}).get("value") for name in names}
    if any(value is None or not math.isfinite(value) for value in result.values()):
        raise ValueError("missing_finite_score_inputs")
    return result


def score_trend(metrics: dict, config: AnalysisConfig | None = None) -> dict:
    config = config or AnalysisConfig()
    values = _values(metrics, TREND_METRICS)
    structure = {"close_vs_ma20": _sign(values["close"] - values["ma20"]),
                 "close_vs_ma60": _sign(values["close"] - values["ma60"]),
                 "close_vs_ma120": _sign(values["close"] - values["ma120"]),
                 "ma20_vs_ma60": _sign(values["ma20"] - values["ma60"]),
                 "ma60_vs_ma120": _sign(values["ma60"] - values["ma120"])}
    slopes = {f"slope_ma{period}_5_pct": _clip(values[f"slope_ma{period}_5_pct"] / scale, -1, 1)
              for period, scale in zip((20, 60, 120), config.slope_scales_pct)}
    macd = {"dif_vs_dea": _sign(values["macd_dif"] - values["macd_dea"]), "dif_vs_zero": _sign(values["macd_dif"])}
    returns = {f"return{period}_pct": _clip(values[f"return{period}_pct"] / scale, -1, 1)
               for period, scale in zip((5, 20, 60), config.return_scales_pct)}
    components = []
    for name, terms, weight, formula in zip(
        ("structure", "slope", "macd", "returns"), (structure, slopes, macd, returns), config.trend_weights,
        ("mean(sgn(C-MA20),sgn(C-MA60),sgn(C-MA120),sgn(MA20-MA60),sgn(MA60-MA120))",
         "mean(clip(slope_p5/scale_p,-1,1))", "mean(sgn(DIF-DEA),sgn(DIF))", "mean(clip(Rk/scale_k,-1,1))"),
    ):
        normalized = sum(terms.values()) / len(terms)
        components.append({"name": name, "normalized": normalized, "weight": weight,
                           "contribution_points": 50 * weight * normalized, "terms": terms, "formula": formula})
    score = _clip(50 + sum(component["contribution_points"] for component in components), 0, 100)
    return {"score": score, "state": "趋势偏强" if score >= 65 else "趋势偏弱" if score <= 35 else "震荡/过渡",
            "base_points": 50, "components": components, "formula": "clip(50+50*(wA*A+wS*S+wM*M+wP*P),0,100)",
            "notice": "规则评分未经预测验证，不是上涨概率；均线、收益与MACD仍存在相关性和滞后"}


def score_risk(metrics: dict, config: AnalysisConfig | None = None) -> dict:
    config = config or AnalysisConfig()
    values = _values(metrics, RISK_METRICS)
    heat = {"rsi_heat": 100 * _clip((values["rsi14_wilder"] - config.rsi_heat_floor) / config.rsi_heat_range, 0, 1),
            "deviation_heat": 100 * _clip(values["deviation_ma20_pct"] / config.deviation_heat_scale_pct, 0, 1)}
    volatility = {"atr_risk": 100 * _clip((values["atr14_pct"] - config.atr_floor_pct) / config.atr_range_pct, 0, 1),
                  "hv_risk": 100 * _clip((values["hv20_pct"] - config.volatility_floor_pct) / config.volatility_range_pct, 0, 1)}
    drawdown = {"drawdown_risk": 100 * _clip(values["drawdown120_pct"] / config.drawdown_scale_pct, 0, 1)}
    components = []
    for name, terms, weight in zip(("heat", "volatility", "drawdown"), (heat, volatility, drawdown), config.risk_weights):
        normalized = max(terms.values())
        components.append({"name": name, "normalized": normalized, "weight": weight,
                           "contribution_points": weight * normalized, "terms": terms,
                           "formula": "max(group terms)" if len(terms) > 1 else "100*clip(DD120/drawdown_scale_pct,0,1)"})
    score = _clip(sum(component["contribution_points"] for component in components), 0, 100)
    return {"score": score, "state": "高" if score >= 65 else "低" if score <= 35 else "中等",
            "components": components, "formula": "wHeat*max(RSI_heat,DEV_heat)+wVol*max(ATR_risk,HV_risk)+wDD*Drawdown",
            "notice": "Risk越高表示观察风险越高，不代表未来亏损概率；低风险分不是买入条件"}


def algorithm_manifest() -> dict:
    root = Path(__file__).parent
    sources = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
               for name in ("analysis_config.py", "dimension_indicators.py", "dimensions.py")}
    return {"indicators": INDICATOR_VERSION, "trend": TREND_VERSION, "risk": RISK_VERSION,
            "source_sha256": sources, "dependencies": {"python": platform.python_version(), "pandas": version("pandas")}}


def calculate_dimensions(history: HistoryResult, *, target_date: date, config: AnalysisConfig | None = None,
                         computed_at: datetime | None = None) -> dict:
    config = config or AnalysisConfig()
    computed_at = computed_at or datetime.now(timezone.utc)
    if computed_at.tzinfo is None or isinstance(target_date, datetime) or not isinstance(target_date, date):
        raise ValueError("explicit_exchange_date_and_aware_computation_time_required")
    if history.instrument.instrument_id != "US_INDEX:NDX" or history.instrument.price_basis != "price_index":
        raise ValueError("b1_supports_ndx_price_index_only")
    quality = copy.deepcopy(history.audit.quality)
    provenance = copy.deepcopy(history.provenance)
    gate_reasons = []
    if quality.get("status") != "pass":
        gate_reasons.append("history_quality_not_passed")
    if quality.get("expected_trade_date") != target_date.isoformat():
        gate_reasons.append("expected_target_date_mismatch")
    if quality.get("last_complete_trade_date") != target_date.isoformat():
        gate_reasons.append("latest_complete_date_mismatch")
    if quality.get("quality_version") != QUALITY_VERSION or provenance.get("quality_version") != QUALITY_VERSION:
        gate_reasons.append("quality_version_unverified_or_mismatched")
    indicators = {"metrics": {}, "macd_observations": {}, "readiness": {}, "input_hash": None}
    try:
        indicators = calculate_indicators(history.audit.rows, history.audit.sessions, target_date=target_date, config=config)
    except ValueError as exc:
        gate_reasons.append(str(exc))
    metadata = {"input_batch_id": provenance.get("batch_id"), "as_of_trade_date": target_date.isoformat(),
                "computed_at": computed_at.astimezone(timezone.utc).isoformat(), "config_hash": config.config_hash,
                "params": config.as_dict(), "input_hash": indicators["input_hash"],
                "quality_version": quality.get("quality_version"), "quality": quality,
                "source_refs": provenance.get("source_refs", []), "algorithm_manifest": algorithm_manifest()}
    result = {"schema_version": "market-dimensions-b1-v1", "analysis_id": None,
              "persistence_status": "not_persisted_b1", "input_persistence_status": provenance.get("persistence_status", "unknown"),
              "data_date_basis": "explicit_target_checked_against_input_batch_not_live_freshness_claim",
              "input_provenance": provenance, "metadata": metadata, "readiness": indicators["readiness"],
              "breadth": {"score": None, "status": "blocked", "reasons": ["b0_constituent_adjustment_and_source_verification_pending"],
                          "notice": "80%覆盖率仅为工程数据可用性门槛，不代表统计意义上的充分代表性"}}
    for name, metric_names, scorer, version in (("trend", TREND_METRICS, score_trend, TREND_VERSION), ("risk", RISK_METRICS, score_risk, RISK_VERSION)):
        reasons = list(gate_reasons)
        metrics = {key: copy.deepcopy(indicators["metrics"][key]) for key in metric_names if key in indicators["metrics"]}
        if not indicators["readiness"].get(f"{name}_ready", False):
            reasons.append("insufficient_250_contiguous_sessions")
        if any(key not in metrics or not metrics[key]["available"] for key in metric_names):
            reasons.append("required_indicator_unavailable")
        dimension = {"score": None, "state": "不可用", "status": "unavailable" if reasons else "available",
                     "reasons": reasons, "metrics": metrics, "components": [],
                     "algorithm_version": version, "metadata": copy.deepcopy(metadata)}
        if not reasons:
            dimension.update(scorer(metrics, config))
        if name == "trend":
            dimension["macd_observations"] = copy.deepcopy(indicators["macd_observations"])
        else:
            dimension["notice"] = "Risk越高表示观察风险越高，不代表未来亏损概率；低风险分不是买入条件"
        result[name] = dimension
    result["status"] = "available" if result["trend"]["status"] == result["risk"]["status"] == "available" else "partial" if any(result[name]["status"] == "available" for name in ("trend", "risk")) else "unavailable"
    result["scope"] = "B1 Trend/Risk only; Breadth blocked; no joint score or trading signal"
    return result
