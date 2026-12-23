from __future__ import annotations

from collections import Counter
import copy
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path

import pandas as pd

from quantagent.research.data_quality import QUALITY_VERSION
from quantagent.research.history import HistoryResult


BREADTH_VERSION = "breadth-rule-v1"
MIN_COVERAGE_PCT = 80.0
MA_WEIGHTS = {20: 0.4, 60: 0.4, 120: 0.2}
PRICE_BASIS = "split_adjusted_price_no_dividend"
INPUT_QUALITY_VERSION = "constituent-history-quality-v1"


def _positive(value) -> bool:
    return pd.notna(value) and math.isfinite(float(value)) and float(value) > 0


def issuer_counts(symbols: list[str], mapping: dict | None = None) -> dict:
    mapping = mapping or {}
    known = {symbol: mapping[symbol] for symbol in symbols if symbol in mapping and mapping[symbol].get("verified") is True
             and mapping[symbol].get("issuer_id") and mapping[symbol].get("source_ref")}
    complete = len(known) == len(symbols)
    groups = {}
    for symbol, record in known.items():
        groups.setdefault(record["issuer_id"], []).append(symbol)
    classes_complete = complete and all(record.get("share_class") for record in known.values())
    multi = [members for members in groups.values() if len({known[symbol].get("share_class") for symbol in members}) > 1] if classes_complete else []
    return {"security_count": len(symbols), "issuer_count": len(groups) if complete else None,
            "multiple_class_issuer_count": len(multi) if classes_complete else None,
            "multiple_class_security_count": sum(len(members) for members in multi) if classes_complete else None,
            "issuer_mapping_valid": len(known), "issuer_mapping_coverage_pct": 100 * len(known) / len(symbols),
            "known_mapped_issuer_count": len(groups), "mapping_status": "complete" if classes_complete else "partial_or_unknown",
            "note": "仅使用带来源的已核验发行人及股本类别映射，不按名称或代码推测"}


def calculate_current_breadth(closes: pd.DataFrame, sessions: pd.DatetimeIndex, symbols: list[str], *, target_date: date,
                              membership: dict, source_records: dict, ndx_history: HistoryResult | None = None,
                              issuer_mapping: dict | None = None, computed_at: datetime | None = None) -> dict:
    symbols = list(symbols)
    if not symbols or len(set(symbols)) != len(symbols) or any(not isinstance(symbol, str) or not symbol for symbol in symbols):
        raise ValueError("empty_or_duplicate_membership")
    if membership.get("basis") != "current_snapshot" or membership.get("as_of_trade_date") != target_date.isoformat():
        raise ValueError("historical_or_mismatched_membership_not_supported")
    if membership.get("complete") is not True or membership.get("reported_count") != len(symbols):
        raise ValueError("incomplete_membership_snapshot")
    axis = pd.DatetimeIndex(sessions)
    if axis.tz is not None or axis.hasnans or axis.has_duplicates or not axis.is_monotonic_increasing or not axis.equals(axis.normalize()):
        raise ValueError("invalid_expected_session_axis")
    axis = axis[axis <= pd.Timestamp(target_date)]
    if axis.empty or axis[-1].date() != target_date:
        raise ValueError("target_missing_from_expected_sessions")
    frame = closes.copy(deep=True)
    frame.index = pd.DatetimeIndex(frame.index)
    if frame.index.tz is not None or frame.index.hasnans or not frame.index.equals(frame.index.normalize()) or frame.columns.has_duplicates:
        raise ValueError("ambiguous_price_dates_or_columns")
    frame = frame.loc[frame.index <= pd.Timestamp(target_date)]
    if frame.index.has_duplicates:
        raise ValueError("duplicate_price_dates")
    frame = frame.reindex(index=axis, columns=symbols).apply(pd.to_numeric, errors="coerce")
    frame = frame.where(frame.apply(lambda column: column.map(_positive)))
    excluded = {}
    for symbol in symbols:
        record = source_records.get(symbol)
        if record is None:
            excluded[symbol] = "not_fetched"
        elif record.get("price_basis") != PRICE_BASIS or record.get("adjustment_status") != "sample_verified":
            excluded[symbol] = "adjustment_semantics_unverified"
        elif record.get("quality_status") not in {"pass", "partial"} or (record.get("quality_status") == "partial" and record.get("row_quality_checked") is not True):
            excluded[symbol] = "source_quality_not_passed"
        elif record.get("quality_version") != INPUT_QUALITY_VERSION:
            excluded[symbol] = "source_quality_version_unverified"
        elif record.get("complete_through_trade_date") != target_date.isoformat():
            excluded[symbol] = "source_stale_or_unfinished"
        elif not record.get("source") or not record.get("input_hash") or not record.get("adjustment_evidence"):
            excluded[symbol] = "source_provenance_missing"
        if symbol in excluded:
            frame[symbol] = float("nan")
    total = len(symbols)

    def sample(valid: pd.Series, required: int) -> dict:
        reasons = {symbol: excluded.get(symbol, "missing_target_close" if pd.isna(frame[symbol].iloc[-1]) else "insufficient_contiguous_window")
                   for symbol in symbols if not bool(valid[symbol])}
        count = int(valid.sum())
        coverage = 100 * count / total
        return {"valid_count": count, "total_count": total, "coverage_pct": coverage,
                "reliable": coverage >= MIN_COVERAGE_PCT, "required_sessions": required,
                "excluded": reasons, "excluded_by_reason": dict(Counter(reasons.values()))}

    def valid_window(length: int) -> pd.Series:
        return frame.tail(length).notna().all() if len(frame) >= length else pd.Series(False, index=symbols)

    metrics = {}
    latest = frame.iloc[-1]
    for period in MA_WEIGHTS:
        valid = valid_window(period)
        average = frame.tail(period).mean()
        above = int(latest[valid].gt(average[valid]).sum())
        entry = {**sample(valid, period), "above_count": above,
                 "percent": 100 * above / int(valid.sum()) if valid.any() else None,
                 "formula": f"100*count(C[T]>mean(last {period} closes))/valid_count"}
        common = valid_window(period + 5)
        common_count = int(common.sum())
        change = None
        if common_count:
            earlier_average = frame.iloc[-period - 5:-5].mean()
            earlier = frame.iloc[-6]
            change = 100 * (latest[common].gt(average[common]).mean() - earlier[common].gt(earlier_average[common]).mean())
        entry["change5"] = {**sample(common, period + 5), "value_pp": float(change) if change is not None else None,
                            "formula": "today minus T-5 above-MA percentage on identical valid securities",
                            "membership_basis": "current_members_same_sample_not_historical_universe"}
        metrics[f"ma{period}"] = entry
    ndx = pd.Series(float("nan"), index=axis)
    ndx_reason = "ndx_not_provided"
    if ndx_history is not None:
        quality = ndx_history.audit.quality
        if ndx_history.instrument.instrument_id == "US_INDEX:NDX" and ndx_history.instrument.price_basis == "price_index" and quality.get("status") == "pass" and quality.get("quality_version") == ndx_history.provenance.get("quality_version") == QUALITY_VERSION and quality.get("expected_trade_date") == quality.get("last_complete_trade_date") == target_date.isoformat():
            prices = ndx_history.audit.aligned_frame().set_index("date")["close"]
            ndx = pd.to_numeric(prices.reindex(axis), errors="coerce")
            ndx = ndx.where(ndx.map(_positive))
            ndx_reason = None
        else:
            ndx_reason = "ndx_quality_identity_or_date_mismatch"
    comparisons = {}
    for period in (1, 5, 20):
        valid = valid_window(period + 1)
        returns = (latest[valid] / frame.iloc[-period - 1][valid] - 1) * 100 if valid.any() else pd.Series(dtype=float)
        entry = {**sample(valid, period + 1), "advancers": int(returns.gt(0).sum()), "decliners": int(returns.lt(0).sum()),
                 "unchanged": int(returns.eq(0).sum()), "advancing_pct": 100 * int(returns.gt(0).sum()) / len(returns) if len(returns) else None,
                 "mean_return_pct": float(returns.mean()) if len(returns) else None,
                 "median_return_pct": float(returns.median()) if len(returns) else None,
                 "formula": f"equal-security-weight 100*(C[T]/C[T-{period}]-1), no dividend"}
        metrics[f"return{period}"] = entry
        ndx_return = float((ndx.iloc[-1] / ndx.iloc[-period - 1] - 1) * 100) if len(ndx) > period and ndx.tail(period + 1).notna().all() else None
        comparable = entry["reliable"] and ndx_return is not None
        comparisons[f"return{period}"] = {"status": "available" if comparable else "unavailable", "valid_count": entry["valid_count"],
                                             "coverage_pct": entry["coverage_pct"], "ndx_return_pct": ndx_return,
                                             "mean_return_pct": entry["mean_return_pct"], "median_return_pct": entry["median_return_pct"],
                                             "mean_minus_ndx_pp": entry["mean_return_pct"] - ndx_return if comparable else None,
                                             "median_minus_ndx_pp": entry["median_return_pct"] - ndx_return if comparable else None,
                                             "reason": None if comparable else "low_constituent_coverage" if not entry["reliable"] else ndx_reason or "ndx_window_missing",
                                             "scoring_weight": 0}
    for period in (20, 60, 252):
        valid = valid_window(period + 1)
        previous = frame.iloc[-period - 1:-1]
        metrics[f"high_low{period}"] = {**sample(valid, period + 1),
                                         "new_high_count": int(latest[valid].gt(previous.loc[:, valid].max()).sum()),
                                         "new_low_count": int(latest[valid].lt(previous.loc[:, valid].min()).sum()),
                                         "formula": f"strict close above/below previous {period} closing prices, T excluded"}
    ready = all(metrics[f"ma{period}"]["reliable"] for period in MA_WEIGHTS)
    components = [{"name": f"ma{period}", "weight": weight, "value_pct": metrics[f"ma{period}"]["percent"],
                   "contribution_points": weight * metrics[f"ma{period}"]["percent"] if ready else None} for period, weight in MA_WEIGHTS.items()]
    score = sum(item["contribution_points"] for item in components) if ready else None
    computed_at = computed_at or datetime.now(timezone.utc)
    if computed_at.tzinfo is None:
        raise ValueError("computation_time_must_have_timezone")
    rows = [{"trade_date": day.strftime("%Y-%m-%d"), "prices": {symbol: float(value) if pd.notna(value) else None for symbol, value in row.items()}}
            for day, row in frame.tail(253).iterrows()]
    params = {"ma_weights": {str(period): weight for period, weight in MA_WEIGHTS.items()}, "coverage_threshold_pct": MIN_COVERAGE_PCT,
              "return_periods": [1, 5, 20], "high_low_periods": [20, 60, 252], "change_sessions": 5,
              "price_basis": PRICE_BASIS, "missing_price_policy": "no_fill_no_decline_imputation"}
    def digest(value) -> str:
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"algorithm_version": BREADTH_VERSION, "algorithm_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "score": score, "status": "available" if ready else "unavailable", "reasons": [] if ready else ["ma20_ma60_ma120_each_require_80_percent_coverage"],
            "state": "广泛参与" if ready and score >= 65 else "参与偏弱" if ready and score <= 35 else "分化" if ready else "数据不足",
            "as_of_trade_date": target_date.isoformat(), "computed_at": computed_at.astimezone(timezone.utc).isoformat(),
            "metrics": metrics, "components": components, "formula": "0.40*B20+0.40*B60+0.20*B120; no weight redistribution",
            "index_comparisons": comparisons, "issuer_counts": issuer_counts(symbols, issuer_mapping),
            "membership": copy.deepcopy(membership), "source_records": copy.deepcopy(source_records),
            "input_hash": digest({"rows": rows, "symbols": symbols, "membership": membership, "source_records": source_records}),
            "params": params, "config_hash": digest(params), "constituent_batch_id": None,
            "quality_versions": sorted({record.get("quality_version", "unknown") for record in source_records.values()}),
            "index_batch_id": ndx_history.provenance.get("batch_id") if ndx_history else None,
            "index_provenance": copy.deepcopy(ndx_history.provenance) if ndx_history else None,
            "persistence_status": "not_persisted_b2", "prediction_status": "rule_not_predictively_validated",
            "notes": ["80%覆盖率仅为工程数据可用性门槛，不代表统计意义上的充分代表性；缺失可能存在系统性偏差",
                      "按当前成分证券等权；不是发行人等权或历史成分回测；收益差不是经验证alpha或权重贡献",
                      "只使用明确目标日的完整数据，不自动回退旧交易日"]}
