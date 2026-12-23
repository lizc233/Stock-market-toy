import copy
from datetime import date, datetime, timezone
import json
import math

import pandas as pd
import pytest

from quantagent.research.analysis_config import AnalysisConfig
from quantagent.research.data_quality import AuditedHistory, QUALITY_VERSION
from quantagent.research.dimensions import calculate_dimensions, score_risk, score_trend
from quantagent.research.history import HistoryResult
from quantagent.research.instruments import get_instrument


def history_fixture(count=250):
    sessions = pd.bdate_range("2024-01-02", periods=count)
    close = pd.Series([100 + position * 0.1 + math.sin(position / 7) * 0.2 for position in range(count)])
    rows = pd.DataFrame({"trade_date": sessions, "open": close, "high": close + 1, "low": close - 1,
                         "close": close, "is_complete": True, "quality_status": "pass"})
    quality = {"status": "pass", "quality_version": QUALITY_VERSION, "expected_trade_date": sessions[-1].strftime("%Y-%m-%d"),
               "last_complete_trade_date": sessions[-1].strftime("%Y-%m-%d")}
    provenance = {"quality_version": QUALITY_VERSION, "persistence_status": "memory_only", "data_hash": "fixture-input",
                  "source_refs": [{"source": "fixture_not_live_data"}]}
    return HistoryResult(get_instrument("^NDX"), AuditedHistory(rows, sessions, quality, "fixture-input"), provenance, [], {"status": "not_verified"})


def analyze(history, **kwargs):
    return calculate_dimensions(history, target_date=date.fromisoformat(history.audit.quality["expected_trade_date"]),
                                computed_at=datetime(2026, 1, 1, tzinfo=timezone.utc), **kwargs)


def trend_metrics():
    return {key: {"value": value} for key, value in {
        "close": 130, "ma20": 120, "ma60": 110, "ma120": 100,
        "slope_ma20_5_pct": 1, "slope_ma60_5_pct": 0.5, "slope_ma120_5_pct": 0.25,
        "macd_dif": 2, "macd_dea": 1, "macd_histogram": 2, "dif_close_pct": 1.5,
        "return5_pct": 3, "return20_pct": 6, "return60_pct": 12}.items()}


def risk_metrics(**overrides):
    return {key: {"value": value} for key, value in {
        "rsi14_wilder": 50, "atr14_wilder": 1, "atr14_pct": 1, "hv20_pct": 10,
        "hv60_pct": 10, "deviation_ma20_pct": 0, "drawdown120_pct": 0, **overrides}.items()}


def test_trend_group_caps_match_approved_formula_and_observations_do_not_add_weight():
    metrics = trend_metrics()
    result = score_trend(metrics)
    assert result["score"] == 100
    assert [group["contribution_points"] for group in result["components"]] == pytest.approx([22.5, 12.5, 7.5, 7.5])
    metrics["macd_histogram"]["value"] = -999
    metrics["dif_close_pct"]["value"] = 999
    assert score_trend(metrics)["score"] == 100
    for value in metrics.values():
        value["value"] = 100
    for name in ("slope_ma20_5_pct", "slope_ma60_5_pct", "slope_ma120_5_pct", "macd_dif", "macd_dea", "return5_pct", "return20_pct", "return60_pct"):
        metrics[name]["value"] = 0
    assert score_trend(metrics)["score"] == 50


def test_risk_group_max_prevents_correlated_double_counting():
    metrics = risk_metrics(rsi14_wilder=80, deviation_ma20_pct=8, atr14_pct=4, hv20_pct=40, drawdown120_pct=20)
    result = score_risk(metrics)
    assert result["score"] == 100
    assert [group["contribution_points"] for group in result["components"]] == [35, 35, 30]
    assert score_risk(risk_metrics())["score"] == 0
    assert score_risk(risk_metrics(rsi14_wilder=0, deviation_ma20_pct=-20, drawdown120_pct=20))["score"] == 30


@pytest.mark.parametrize(("field", "values"), [("rsi14_wilder", [50, 60, 70, 80, 100]), ("deviation_ma20_pct", [-10, 0, 4, 8, 20]), ("atr14_pct", [0.5, 1, 2, 4, 10]), ("hv20_pct", [5, 10, 25, 40, 80]), ("drawdown120_pct", [0, 5, 10, 20, 40])])
def test_risk_groups_are_monotone_and_bounded(field, values):
    scores = [score_risk(risk_metrics(**{field: value}))["score"] for value in values]
    assert scores == sorted(scores)
    assert all(0 <= score <= 100 for score in scores)


def test_available_result_keeps_breadth_blocked_without_combined_signal():
    result = analyze(history_fixture())
    assert result["status"] == "available"
    assert result["trend"]["score"] >= 65
    assert result["breadth"]["score"] is None
    assert result["breadth"]["status"] == "blocked"
    assert "score" not in result and "signal" not in result and "joint" not in result
    assert result["analysis_id"] is None
    assert result["metadata"]["input_batch_id"] is None
    assert "未来亏损概率" in result["risk"]["notice"]
    json.dumps(result, allow_nan=False)


def test_strong_trend_and_high_risk_can_coexist():
    history = history_fixture()
    history.audit.rows["high"] = history.audit.rows["close"] + 10
    history.audit.rows["low"] = history.audit.rows["close"] - 10
    result = analyze(history)
    assert result["trend"]["score"] >= 65
    assert result["risk"]["score"] >= 65


def test_short_warmup_keeps_raw_metrics_but_refuses_scores():
    result = analyze(history_fixture(249))
    assert result["trend"]["score"] is None
    assert result["risk"]["score"] is None
    assert result["trend"]["metrics"]["ma120"]["value"] is not None
    assert result["trend"]["metrics"]["macd_dif"]["provisional_seed"] is True


@pytest.mark.parametrize("failure", ["degraded", "stale", "quality_version", "incomplete", "gap", "duplicate"])
def test_bad_quality_or_unfinished_input_never_yields_scores(failure):
    history = history_fixture()
    if failure == "degraded":
        history.audit.quality["status"] = "degraded"
    elif failure == "stale":
        history.audit.quality["last_complete_trade_date"] = "2020-01-01"
    elif failure == "quality_version":
        history.provenance["quality_version"] = "unknown"
    elif failure == "incomplete":
        history.audit.rows.loc[249, "is_complete"] = False
    elif failure == "gap":
        history.audit.rows = history.audit.rows.drop(index=200)
    else:
        history.audit.rows = pd.concat([history.audit.rows, history.audit.rows.iloc[[-1]]])
    result = analyze(history)
    assert result["status"] == "unavailable"
    assert result["trend"]["score"] is None and result["risk"]["score"] is None


def test_input_and_output_mutation_cannot_change_each_other():
    history = history_fixture()
    original = copy.deepcopy(history.provenance)
    result = analyze(history)
    result["trend"]["metadata"]["source_refs"][0]["source"] = "changed"
    assert history.provenance == original
    assert result["risk"]["metadata"]["source_refs"][0]["source"] == "fixture_not_live_data"


def test_recompute_is_deterministic_and_config_and_algorithm_are_traceable():
    history = history_fixture()
    history.provenance["batch_id"] = "a" * 32
    first, second = analyze(history), analyze(history)
    assert first == second
    assert first["trend"]["metadata"]["input_batch_id"] == "a" * 32
    assert first["metadata"]["algorithm_manifest"]["trend"] == "trend-rule-v1"
    assert len(first["metadata"]["algorithm_manifest"]["source_sha256"]) == 3
    changed = analyze(history, config=AnalysisConfig(trend_weights=(0.4, 0.3, 0.15, 0.15)))
    assert changed["metadata"]["config_hash"] != first["metadata"]["config_hash"]
    assert changed["metadata"]["input_hash"] == first["metadata"]["input_hash"]


def test_explicit_target_and_index_identity_are_enforced():
    history = history_fixture()
    result = calculate_dimensions(history, target_date=date(2026, 1, 1))
    assert result["trend"]["score"] is None
    history.instrument = get_instrument("^IXIC")
    with pytest.raises(ValueError, match="ndx_price_index_only"):
        analyze(history)


def test_declining_but_recovering_macd_bar_is_described_without_extra_weight():
    history = history_fixture()
    close = pd.Series([100 + position * 0.5 for position in range(200)] + [200.0] * 50)
    history.audit.rows["close"] = close
    history.audit.rows["open"] = close
    history.audit.rows["high"] = close + 1
    history.audit.rows["low"] = close - 1
    result = analyze(history)
    observation = result["trend"]["macd_observations"]
    assert len(observation["histogram_changes"]) == 5
    assert observation["scoring_weight"] == 0
    assert observation["histogram_change_direction"] == "up"
    assert observation["histogram_sign"] == "negative"
    assert observation["negative_bar_narrowing"] is True
    assert observation["magnitude_direction"] == "narrowing"
    assert observation["same_direction_sessions"] > 0
