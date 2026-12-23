from datetime import date

import pandas as pd
import pytest

from quantagent.research.constituent_history import prepare_sina_split_history


def inputs():
    axis = pd.DatetimeIndex(["2024-06-07", "2024-06-10", "2024-06-11"])
    raw = pd.DataFrame({"date": ["2024-06-07T00:00:00Z", "2024-06-10T00:00:00Z", "2024-06-11T00:00:00Z"],
                        "open": [1000, 100, 101], "high": [1010, 102, 103], "low": [990, 99, 100], "close": [1000, 101, 102]})
    factors = pd.DataFrame({"d": ["1970-01-01", "2024-06-10"], "f": [0.1, 1], "c": [-5, -4]})
    evidence = {"status": "sample_verified", "symbol": "FIXTURE", "evidence_sha256": "offline-fixture-not-live"}
    return raw, factors, axis, evidence


def prepare(raw, factors, axis, evidence):
    return prepare_sina_split_history(raw, factors, axis, symbol="FIXTURE", target_date=axis[-1].date(), adjustment_evidence=evidence)


def test_factor_only_adjusts_split_and_does_not_apply_cash_offset():
    raw, factors, axis, evidence = inputs()
    result = prepare(raw, factors, axis, evidence)
    assert result.closes.tolist() == [100, 101, 102]
    assert result.quality["status"] == "pass"
    assert result.quality["additive_cash_adjustment_used"] is False


def test_unknown_factor_does_not_backfill_from_future_or_fill_missing_price():
    raw, factors, axis, evidence = inputs()
    factors = factors.iloc[1:]
    result = prepare(raw, factors, axis, evidence)
    assert pd.isna(result.closes.iloc[0])
    assert result.quality["status"] == "partial"
    raw = raw.drop(index=1)
    assert pd.isna(prepare(raw, factors, axis, evidence).closes.iloc[1])


def test_future_factor_is_not_used_to_rescale_past_target():
    raw, factors, axis, evidence = inputs()
    baseline = prepare(raw, factors, axis, evidence)
    factors.loc[len(factors)] = ["2025-01-01", 10, 0]
    assert prepare(raw, factors, axis, evidence).closes.equals(baseline.closes)


def test_unverified_adjustment_never_becomes_approved_automatically():
    raw, factors, axis, _ = inputs()
    result = prepare(raw, factors, axis, None)
    assert result.source_record["adjustment_status"] == "unverified"
    assert result.quality["status"] == "unavailable"


def test_invalid_factors_duplicates_and_intraday_labels_are_rejected():
    raw, factors, axis, evidence = inputs()
    with pytest.raises(ValueError, match="invalid_factors"):
        prepare(raw, factors.assign(f=0), axis, evidence)
    with pytest.raises(ValueError, match="duplicate_source_dates"):
        prepare(pd.concat([raw, raw.iloc[[0]]]), factors, axis, evidence)
    raw.loc[0, "date"] = "2024-06-07T12:00:00Z"
    with pytest.raises(ValueError, match="exchange_date_labels"):
        prepare(raw, factors, axis, evidence)


def test_adjustment_overflow_is_not_counted_as_valid_history():
    raw, factors, axis, evidence = inputs()
    raw[["open", "high", "low", "close"]] = 1e308
    factors.loc[0, "f"] = 10.0
    result = prepare(raw, factors, axis, evidence)
    assert pd.isna(result.closes.iloc[0])
    assert result.quality["valid_sessions"] == 2
