from __future__ import annotations

import copy
import hashlib
import json
import math
import time
from datetime import datetime, timezone

import pandas as pd

from quantagent.research.analysis_config import AnalysisConfig
from quantagent.research.data_quality import QUALITY_VERSION
from quantagent.research.dimension_indicators import calculate_indicators
from quantagent.research.dimensions import algorithm_manifest, score_risk, score_trend


STUDY_VERSION = "ndx-history-study-v1"
HORIZONS = (5, 20, 60)
SIMILARITY_WEIGHTS = {"trend": 0.30, "risk": 0.30, "hv20_pct": 0.15,
                      "drawdown120_pct": 0.15, "deviation_ma20_pct": 0.10}
CASE_WINDOWS = (
    ("2020年度观察", "2020-01-01", "2020-12-31", "急跌前后趋势与风险怎样变化？"),
    ("2022年度观察", "2022-01-01", "2022-12-31", "趋势转弱与波动、回撤谁先变化？"),
)


def digest(value) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


def study_manifest() -> dict:
    from pathlib import Path

    return {"version": STUDY_VERSION, "algorithms": algorithm_manifest(),
            "study_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "parameters": {"horizons": list(HORIZONS), "warmup": 250,
                           "bins": [0, 20, 40, 60, 80, 100], "joint_boundary": 50,
                           "similarity_weights": SIMILARITY_WEIGHTS,
                           "match_separation_sessions": 60, "max_matches": 8,
                           "scaling": "past_only_sample_std_ddof1", "outcomes": "close_return_high_low_excursion_close_path_mdd_v1"}}


def validate_history(history) -> pd.DataFrame:
    if history.instrument.instrument_id != "US_INDEX:NDX" or history.instrument.price_basis != "price_index":
        raise ValueError("ndx_price_index_required")
    quality = history.audit.quality
    if quality.get("status") != "pass" or quality.get("quality_version") != QUALITY_VERSION or history.provenance.get("quality_version") != QUALITY_VERSION:
        raise ValueError("passing_versioned_history_required")
    if not history.provenance.get("batch_id") or not history.provenance.get("source_refs"):
        raise ValueError("persisted_source_evidence_required")
    sessions = history.audit.sessions
    frame = history.audit.rows.copy(deep=True)
    if len(frame) > 3000 or len(sessions) < 250:
        raise ValueError("study_requires_250_to_3000_sessions")
    dates = pd.DatetimeIndex(frame["trade_date"])
    if dates.tz is not None or dates.has_duplicates or not dates.equals(sessions):
        raise ValueError("complete_contiguous_exchange_axis_required")
    if not frame["is_complete"].eq(True).all() or not frame["quality_status"].eq("pass").all():
        raise ValueError("all_study_rows_must_pass_without_fill")
    numeric = frame[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    if not numeric.apply(lambda column: column.map(lambda value: pd.notna(value) and math.isfinite(value) and value > 0)).all().all():
        raise ValueError("invalid_study_ohlc")
    if not (numeric["high"].ge(numeric.max(axis=1)) & numeric["low"].le(numeric.min(axis=1))).all():
        raise ValueError("inconsistent_study_ohlc")
    if quality.get("expected_trade_date") != sessions[-1].date().isoformat() or quality.get("last_complete_trade_date") != sessions[-1].date().isoformat():
        raise ValueError("batch_end_mismatch")
    return frame


def future_outcome(frame: pd.DataFrame, position: int, horizon: int) -> dict:
    if position + horizon >= len(frame):
        return {"available": False, "reason": "future_window_incomplete", "horizon": horizon}
    base = float(frame.iloc[position]["close"])
    future = frame.iloc[position + 1:position + horizon + 1]
    closes = pd.Series([base, *future["close"].astype(float).tolist()])
    return {"available": True, "horizon": horizon,
            "end_date": pd.Timestamp(future.iloc[-1]["trade_date"]).date().isoformat(),
            "return_pct": 100 * (float(future.iloc[-1]["close"]) / base - 1),
            "mfe_pct": 100 * max(0, float(future["high"].max()) / base - 1),
            "mae_pct": 100 * max(0, 1 - float(future["low"].min()) / base),
            "max_drawdown_pct": float((1 - closes / closes.cummax()).max() * 100)}


def distribution(records: list[dict]) -> dict:
    count = len(records)
    if not count:
        return {"count": 0, "mean": None, "median": None, "positive_pct": None,
                "std": None, "min": None, "max": None, "p10": None, "p90": None,
                "mean_mae": None, "mean_mfe": None, "worst_mdd": None}
    values = pd.Series([record["return_pct"] for record in records], dtype=float)
    return {"count": count, "mean": float(values.mean()), "median": float(values.median()),
            "positive_pct": float(values.gt(0).mean() * 100),
            "std": float(values.std(ddof=1)) if count > 1 else None,
            "min": float(values.min()), "max": float(values.max()),
            "p10": float(values.quantile(0.1)), "p90": float(values.quantile(0.9)),
            "mean_mae": sum(record["mae_pct"] for record in records) / count,
            "mean_mfe": sum(record["mfe_pct"] for record in records) / count,
            "worst_mdd": max(record["max_drawdown_pct"] for record in records)}


def bin_name(value: float) -> str:
    lower = min(4, int(value // 20)) * 20
    return f"[{lower},{lower + 20}{']' if lower == 80 else ')'}"


def joint_name(feature: dict) -> str:
    return f"{'高' if feature['trend'] >= 50 else '低'}Trend / {'高' if feature['risk'] >= 50 else '低'}Risk"


def summarize(features: list[dict], outcomes: dict) -> dict:
    groups = {"全样本": lambda feature: True}
    for dimension in ("trend", "risk"):
        for lower in (0, 20, 40, 60, 80):
            label = bin_name(lower)
            groups[f"{dimension} {label}"] = lambda feature, key=dimension, bucket=label: bin_name(feature[key]) == bucket
    for trend in ("低", "高"):
        for risk in ("低", "高"):
            label = f"{trend}Trend / {risk}Risk"
            groups[label] = lambda feature, name=label: joint_name(feature) == name
    result = {}
    for label, predicate in groups.items():
        selected = [feature for feature in features if predicate(feature)]
        terms = {}
        for horizon in HORIZONS:
            records = [outcomes[feature["date"]][str(horizon)] for feature in selected
                       if outcomes[feature["date"]][str(horizon)]["available"]]
            offsets = []
            for offset in range(horizon):
                sampled = [feature for index, feature in enumerate(features) if index % horizon == offset and predicate(feature)
                           and outcomes[feature["date"]][str(horizon)]["available"]]
                offsets.append({"offset": offset, **distribution([outcomes[feature["date"]][str(horizon)] for feature in sampled])})
            terms[str(horizon)] = {**distribution(records), "unavailable_count": len(selected) - len(records),
                                   "nonoverlap_offsets": offsets, "small_sample": len(records) < 30 or min(item["count"] for item in offsets) < 10}
        episode_count = 0
        previous = False
        for feature in features:
            current = predicate(feature)
            episode_count += bool(current and not previous)
            previous = current
        result[label] = {"observation_count": len(selected), "episodes": episode_count,
                         "years": sorted({feature["date"][:4] for feature in selected}), "horizons": terms}
    return result


def build_study(history, progress=None, *, deadline_seconds=240) -> dict:
    started = time.monotonic()
    initial_manifest = study_manifest()
    frame = validate_history(history)
    config = AnalysisConfig()
    features, outcomes = [], {}
    sessions = history.audit.sessions
    total = len(sessions) - 249
    for position in range(249, len(sessions)):
        if time.monotonic() - started > deadline_seconds:
            raise TimeoutError("study_deadline")
        target = sessions[position].date()
        indicators = calculate_indicators(frame.iloc[position - 249:position + 1], sessions[position - 249:position + 1], target_date=target, config=config)
        if not indicators["readiness"]["trend_ready"] or not indicators["readiness"]["risk_ready"]:
            raise ValueError("study_window_failed_quality")
        trend, risk = score_trend(indicators["metrics"], config), score_risk(indicators["metrics"], config)
        date_label = target.isoformat()
        features.append({"date": date_label, "session_position": position,
                         "close": indicators["metrics"]["close"]["value"],
                         "trend": trend["score"], "risk": risk["score"],
                         "metrics": indicators["metrics"], "components": {"trend": trend["components"], "risk": risk["components"]},
                         "macd_observations": indicators["macd_observations"], "input_hash": indicators["input_hash"],
                         "window_start": sessions[position - 249].date().isoformat(),
                         "quality_basis": "passing_parent_batch_and_exact_250_contiguous_rows"})
        outcomes[date_label] = {str(horizon): future_outcome(frame, position, horizon) for horizon in HORIZONS}
        if progress:
            progress(len(features), total)
    manifest = study_manifest()
    if manifest != initial_manifest:
        raise ValueError("study_algorithm_changed_during_run")
    metadata = {"manifest": manifest, "parent_batch_id": history.provenance["batch_id"],
                "parent_data_hash": history.provenance["data_hash"], "config": config.as_dict(),
                "config_hash": config.config_hash, "quality": copy.deepcopy(history.audit.quality),
                "source_refs": copy.deepcopy(history.provenance["source_refs"]),
                "calendar": copy.deepcopy(history.provenance.get("calendar", {})),
                "data_start": sessions[0].date().isoformat(), "data_end": sessions[-1].date().isoformat(),
                "score_start": features[0]["date"], "score_end": features[-1]["date"],
                "source_sessions": len(sessions), "feature_count": len(features),
                "availability_basis": "retrospective_reconstruction_not_contemporaneous_publication",
                "breadth": "unavailable_no_historical_membership",
                "statistics": "descriptive_overlapping_windows_no_independent_sample_claim",
                "uncertainty_intervals": "not_computed",
                "formulas": {"return": "100*(C[T+h]/C[T]-1)",
                             "mfe": "100*max(0,max(H[T+1:T+h])/C[T]-1)",
                             "mae": "100*max(0,1-min(L[T+1:T+h])/C[T])",
                             "max_drawdown": "100*max(1-close_path/running_max(close_path)); starts at C[T]"}}
    cases = []
    for name, start, end, question in CASE_WINDOWS:
        points = [feature["date"] for feature in features if start <= feature["date"] <= end]
        cases.append({"name": name, "start": start, "end": end, "available": False,
                      "observed_dates": len(points), "question": question,
                      "reason": "经典事件档案尚未接入；需完整区间指标及事件一手来源核验，不自动生成历史背景。"})
    sources = {}
    from pathlib import Path

    for name in manifest["algorithms"]["source_sha256"]:
        sources[name] = Path(__file__).with_name(name).read_text(encoding="utf-8")
    sources["study.py"] = Path(__file__).read_text(encoding="utf-8")
    if hashlib.sha256(sources["study.py"].encode()).hexdigest() != manifest["study_source_sha256"] or any(
        hashlib.sha256(sources[name].encode()).hexdigest() != expected
        for name, expected in manifest["algorithms"]["source_sha256"].items()
    ):
        raise ValueError("study_algorithm_source_mismatch")
    return {"metadata": metadata, "features": features, "outcomes": outcomes,
            "summary": summarize(features, outcomes), "cases": cases, "algorithm_sources": sources,
            "warnings": ["历史重建不是当时实际发布的分析，来源价格可能事后修订。", "样本日数不是独立事件数，相似不代表未来相同。",
                         "现有日历按库执行；官方独立核对年份见日历证据。", "NDX价格指数收益不含分红，不等于境内ETF人民币实际收益。",
                         "未计算稳健置信区间、策略收益或预测胜率；此版不宣称完成长期有效性验证。"]}


def historical_view(study: dict, anchor_date: str | None = None) -> dict:
    all_features = study["features"]
    anchor = next((feature for feature in all_features if feature["date"] == (anchor_date or all_features[-1]["date"])), None)
    if anchor is None:
        raise LookupError("anchor_date_not_scored")
    visible = [feature for feature in all_features if feature["date"] <= anchor["date"]]
    past = visible[:-1]
    scales = {}
    def value(feature, key):
        return feature[key] if key in {"trend", "risk"} else feature["metrics"][key]["value"]

    for key in SIMILARITY_WEIGHTS:
        series = pd.Series([value(feature, key) for feature in past], dtype=float)
        std = float(series.std(ddof=1)) if len(series) > 1 else 0
        scales[key] = std if math.isfinite(std) and std > 1e-12 else None
    candidates = []
    if len(past) >= 30:
        active = {key: weight for key, weight in SIMILARITY_WEIGHTS.items() if scales[key] is not None}
        for feature in past:
            if anchor["session_position"] - feature["session_position"] < 60 or not active:
                continue
            distance = math.sqrt(sum(weight * ((value(feature, key) - value(anchor, key)) / scales[key]) ** 2 for key, weight in active.items()) / sum(active.values()))
            candidates.append({"feature": feature, "distance": distance})
    selected = []
    for candidate in sorted(candidates, key=lambda item: (item["distance"], item["feature"]["date"])):
        if all(abs(candidate["feature"]["session_position"] - earlier["feature"]["session_position"]) >= 60 for earlier in selected):
            selected.append(candidate)
        if len(selected) >= 8:
            break
    matches = []
    for item in selected:
        feature = item["feature"]
        outcome = study["outcomes"][feature["date"]]
        if any(not record["available"] or record["end_date"] > anchor["date"] for record in outcome.values()):
            continue
        matches.append({"date": feature["date"], "trend": feature["trend"], "risk": feature["risk"],
                        "close": feature["close"], "distance": item["distance"], "outcomes": outcome})
    matured = {feature["date"]: {key: outcome if outcome["available"] and outcome["end_date"] <= anchor["date"]
                                else {"available": False, "reason": "not_observed_by_anchor", "horizon": int(key)}
                               for key, outcome in study["outcomes"][feature["date"]].items()} for feature in visible}
    return {"study_id": study["study_id"], "metadata": study["metadata"], "anchor": anchor,
            "anchor_is_report_end": anchor["date"] == all_features[-1]["date"],
            "rolling": visible[-20:], "matches": matches,
            "match_distributions": {str(horizon): distribution([item["outcomes"][str(horizon)] for item in matches]) for horizon in HORIZONS},
            "similarity": {"weights": SIMILARITY_WEIGHTS, "scales": scales,
                           "past_feature_count": len(past), "candidate_count": len(candidates),
                           "selected_count": len(matches), "minimum_separation_sessions": 60,
                           "method": "weighted_standardized_distance_lower_is_closer",
                           "selection": "distance_only_no_outcome_filter",
                           "warning": "评分与波动/回撤相关，权重为固定检索规则，未经预测验证；距离不是概率；间隔只减少窗口重叠，不保证独立。"},
            "summary": summarize(visible, matured), "cases": study["cases"], "warnings": study["warnings"]}
