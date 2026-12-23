from datetime import timedelta

import pandas as pd
import pytest

from quantagent.research.breadth_analysis import calculate_current_breadth, issuer_counts, PRICE_BASIS


def fixture_inputs(count=10, periods=260):
    symbols = [f"FIXTURE{position}" for position in range(count)]
    sessions = pd.bdate_range("2024-01-02", periods=periods)
    closes = pd.DataFrame({symbol: [100.0 + position for position in range(periods)] for symbol in symbols}, index=sessions)
    target = sessions[-1].date()
    membership = {"basis": "current_snapshot", "as_of_trade_date": target.isoformat(), "complete": True,
                  "reported_count": count, "source": "fixture_not_live", "snapshot_id": None}
    records = {symbol: {"source": "fixture_not_live", "price_basis": PRICE_BASIS, "quality_status": "pass",
                        "quality_version": "constituent-history-quality-v1",
                        "complete_through_trade_date": target.isoformat(), "adjustment_status": "sample_verified",
                        "input_hash": f"fixture-{symbol}", "adjustment_evidence": "offline_fixture"} for symbol in symbols}
    return closes, sessions, symbols, membership, records


def analyze(inputs, **kwargs):
    closes, sessions, symbols, membership, records = inputs
    return calculate_current_breadth(closes, sessions, symbols, target_date=sessions[-1].date(), membership=membership, source_records=records, **kwargs)


def test_missing_two_out_of_ten_are_not_counted_as_decliners():
    inputs = fixture_inputs()
    inputs[0].loc[:, inputs[2][-2:]] = float("nan")
    result = analyze(inputs)
    assert result["metrics"]["ma120"]["valid_count"] == 8
    assert result["metrics"]["ma120"]["coverage_pct"] == 80
    assert result["metrics"]["return1"]["advancers"] == 8
    assert result["metrics"]["return1"]["decliners"] == 0
    assert result["score"] == 100


@pytest.mark.parametrize(("missing", "available"), [(20, True), (21, False)])
def test_eighty_percent_boundary_and_no_weight_redistribution(missing, available):
    inputs = fixture_inputs(count=100)
    inputs[0].iloc[:200, -missing:] = float("nan")
    result = analyze(inputs)
    assert result["metrics"]["ma20"]["coverage_pct"] == 100
    assert (result["score"] is not None) is available
    assert sum(item["weight"] for item in result["components"]) == 1


def test_each_window_has_its_own_valid_sample_and_new_high_needs_prior_period():
    inputs = fixture_inputs(periods=252)
    inputs[0].iloc[-100, 0] = float("nan")
    result = analyze(inputs)
    assert result["metrics"]["ma20"]["valid_count"] == 10
    assert result["metrics"]["ma120"]["valid_count"] == 9
    assert result["metrics"]["high_low252"]["valid_count"] == 0
    assert result["score"] == 100


def test_flat_prices_are_not_above_ma_advancing_or_strict_new_extremes():
    inputs = fixture_inputs()
    inputs[0].iloc[:, :] = 100.0
    result = analyze(inputs)
    assert result["score"] == 0
    assert result["metrics"]["return1"]["unchanged"] == 10
    assert result["metrics"]["high_low252"]["new_high_count"] == 0
    assert result["metrics"]["high_low252"]["new_low_count"] == 0


def test_missing_latest_date_cannot_silently_move_target_back():
    inputs = fixture_inputs()
    inputs[0].iloc[-1, :] = float("nan")
    result = analyze(inputs)
    assert result["as_of_trade_date"] == inputs[1][-1].date().isoformat()
    assert result["score"] is None
    assert result["metrics"]["return1"]["advancing_pct"] is None


def test_source_quality_basis_and_provenance_are_gates():
    inputs = fixture_inputs()
    inputs[4][inputs[2][0]]["adjustment_status"] = "unverified"
    inputs[4][inputs[2][1]]["price_basis"] = "total_return"
    inputs[4][inputs[2][2]]["complete_through_trade_date"] = "2020-01-01"
    result = analyze(inputs)
    assert result["metrics"]["ma20"]["valid_count"] == 7
    assert result["score"] is None


def test_mean_and_median_returns_use_same_securities():
    inputs = fixture_inputs(count=3)
    inputs[0].iloc[-2, :] = [100, 100, 100]
    inputs[0].iloc[-1, :] = [101, 102, 150]
    result = analyze(inputs)
    daily = result["metrics"]["return1"]
    assert daily["mean_return_pct"] == pytest.approx(53 / 3)
    assert daily["median_return_pct"] == pytest.approx(2)
    assert result["index_comparisons"]["return1"]["mean_minus_ndx_pp"] is None


def test_same_sample_change_has_common_coverage():
    inputs = fixture_inputs()
    inputs[0].iloc[-23, :3] = float("nan")
    result = analyze(inputs)
    assert result["metrics"]["ma20"]["valid_count"] == 10
    assert result["metrics"]["ma20"]["change5"]["valid_count"] == 7
    assert result["metrics"]["ma20"]["change5"]["reliable"] is False


def test_future_prices_are_ignored_and_old_membership_is_rejected():
    inputs = fixture_inputs()
    baseline = analyze(inputs)
    inputs[0].loc[inputs[1][-1] + timedelta(days=3)] = 999999
    assert analyze(inputs)["input_hash"] == baseline["input_hash"]
    inputs[3]["basis"] = "historical_backtest"
    with pytest.raises(ValueError, match="historical"):
        analyze(inputs)


def test_issuer_mapping_never_infers_names_or_symbol_prefixes():
    assert issuer_counts(["GOOG", "GOOGL"])["issuer_count"] is None
    mapping = {"GOOG": {"issuer_id": "issuer_fixture", "share_class": "C", "verified": True, "source_ref": "fixture"},
               "GOOGL": {"issuer_id": "issuer_fixture", "share_class": "A", "verified": True, "source_ref": "fixture"}}
    result = issuer_counts(["GOOG", "GOOGL"], mapping)
    assert result["issuer_count"] == 1
    assert result["multiple_class_issuer_count"] == 1
    assert result["multiple_class_security_count"] == 2
    assert issuer_counts(["GOOG", "GOOGL", "OTHER"], mapping)["issuer_count"] is None


def test_duplicate_prices_and_incomplete_membership_fail_closed():
    inputs = fixture_inputs()
    inputs[0].loc[inputs[1][0], inputs[2][0]] = -1
    result = analyze(inputs)
    assert result["metrics"]["high_low252"]["valid_count"] == 10
    inputs[3]["reported_count"] = 11
    with pytest.raises(ValueError, match="incomplete_membership"):
        analyze(inputs)


def test_conflicting_price_dates_are_not_silently_deduplicated():
    inputs = fixture_inputs()
    duplicate = pd.concat([inputs[0], inputs[0].iloc[[-1]]])
    with pytest.raises(ValueError, match="duplicate_price_dates"):
        analyze((duplicate, *inputs[1:]))


def test_unknown_quality_version_and_unfetched_securities_are_explicit():
    inputs = fixture_inputs()
    inputs[4][inputs[2][0]]["quality_version"] = "future_unknown_version"
    inputs[4].pop(inputs[2][1])
    result = analyze(inputs)
    assert result["metrics"]["ma20"]["excluded"][inputs[2][0]] == "source_quality_version_unverified"
    assert result["metrics"]["ma20"]["excluded"][inputs[2][1]] == "not_fetched"


def test_index_comparison_uses_equal_period_price_index_and_is_not_scored():
    from quantagent.research.data_quality import AuditedHistory, QUALITY_VERSION
    from quantagent.research.history import HistoryResult
    from quantagent.research.instruments import get_instrument

    inputs = fixture_inputs(count=3)
    inputs[0].iloc[-2, :] = [100, 100, 100]
    inputs[0].iloc[-1, :] = [101, 102, 150]
    dates = inputs[1]
    target = dates[-1].date().isoformat()
    rows = pd.DataFrame({"trade_date": dates, "close": inputs[0].iloc[:, 0].to_numpy(), "is_complete": True, "quality_status": "pass"})
    quality = {"status": "pass", "quality_version": QUALITY_VERSION, "expected_trade_date": target, "last_complete_trade_date": target}
    ndx = HistoryResult(get_instrument("^NDX"), AuditedHistory(rows, dates, quality, "fixture"), {"quality_version": QUALITY_VERSION}, [], {})
    result = analyze(inputs, ndx_history=ndx)
    comparison = result["index_comparisons"]["return1"]
    assert comparison["ndx_return_pct"] == pytest.approx(1)
    assert comparison["mean_minus_ndx_pp"] == pytest.approx(50 / 3)
    assert comparison["median_minus_ndx_pp"] == pytest.approx(1)
    assert comparison["scoring_weight"] == 0
    assert result["score"] == analyze(inputs)["score"]


def test_partial_quality_requires_row_level_audit():
    inputs = fixture_inputs()
    inputs[4][inputs[2][0]]["quality_status"] = "partial"
    assert analyze(inputs)["metrics"]["ma20"]["valid_count"] == 9
    inputs[4][inputs[2][0]]["row_quality_checked"] = True
    assert analyze(inputs)["metrics"]["ma20"]["valid_count"] == 10
