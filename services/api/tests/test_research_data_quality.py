from datetime import date, datetime, timezone

import pandas as pd
import pytest

from quantagent.research.config import HistoryConfig
from quantagent.research.data_quality import audit_history, compare_closes
from quantagent.research.instruments import get_instrument
from quantagent.research.providers import ProviderHistory
from quantagent.research.trading_calendar import NasdaqTradingCalendar


def fixture_rows(dates):
    return pd.DataFrame([{"date": value, "open": 100.0 + index, "high": 102.0 + index, "low": 99.0 + index, "close": 101.0 + index, "volume": None} for index, value in enumerate(dates)])


def audit(frame, start=date(2025, 3, 3), end=date(2025, 3, 7), now="2025-03-08T12:00:00+00:00", **kwargs):
    instrument = get_instrument("^NDX")
    result = ProviderHistory("sina", ".NDX", start, end, datetime.now(timezone.utc), frame, **kwargs)
    return audit_history(result, instrument, start, end, NasdaqTradingCalendar(), HistoryConfig(), datetime.fromisoformat(now))


def test_gaps_are_preserved_and_long_window_warmup_restarts():
    result = audit(fixture_rows(["2025-03-03", "2025-03-04", "2025-03-06", "2025-03-07"]))
    assert result.quality["coverage"] == 80
    assert result.quality["missing_sessions"] == ["2025-03-05"]
    assert result.quality["tail_contiguous_sessions"] == 2
    assert result.quality["ma120_sufficient"] is False
    assert pd.isna(result.aligned_frame().iloc[2]["close"])
    assert pd.isna(result.aligned_frame()["close"].rolling(3).mean().iloc[-1])


def test_exact_duplicates_removed_but_conflicts_quarantined():
    frame = fixture_rows(["2025-03-03", "2025-03-04", "2025-03-05", "2025-03-06", "2025-03-07"])
    exact = frame.iloc[[0]].copy()
    conflict = frame.iloc[[1]].copy()
    conflict["close"] = 100
    result = audit(pd.concat([frame, exact, conflict], ignore_index=True))
    assert result.quality["exact_duplicate_count"] == 1
    assert result.quality["conflicting_duplicate_dates"] == ["2025-03-04"]
    assert "2025-03-04" in result.quality["missing_sessions"]
    assert len(result.complete_frame()) == 4


@pytest.mark.parametrize(("column", "value"), [("close", 0), ("open", -1), ("high", float("inf")), ("low", 1000), ("close", None)])
def test_invalid_ohlc_is_not_filled(column, value):
    frame = fixture_rows(["2025-03-03", "2025-03-04"])
    frame.loc[0, column] = value
    result = audit(frame)
    assert "2025-03-03" in result.quality["invalid_ohlc_dates"]
    assert len(result.complete_frame()) == 1


def test_unfinished_bar_excluded_but_not_counted_as_missing():
    frame = fixture_rows(["2025-03-07", "2025-03-10"])
    result = audit(frame, start=date(2025, 3, 7), end=date(2025, 3, 10), now="2025-03-10T20:10:00+00:00")
    assert result.quality["expected_sessions"] == 1
    assert result.quality["coverage"] == 100
    assert result.quality["excluded_incomplete_dates"] == ["2025-03-10"]
    assert len(result.complete_frame()) == 1


def test_extreme_return_retained_for_review_not_clipped():
    frame = fixture_rows(["2025-03-03", "2025-03-04"])
    frame.loc[1, ["open", "high", "low", "close"]] = [150, 152, 149, 151]
    result = audit(frame)
    assert result.quality["outlier_dates"] == ["2025-03-04"]
    assert result.complete_frame().iloc[-1]["close"] == 151
    assert result.quality["status"] == "degraded"


def test_exchange_date_and_aware_timestamp_are_normalized_differently():
    dates = audit(fixture_rows(["2025-03-03", "2025-03-04"]))
    assert dates.rows.iloc[0]["trade_date"] == pd.Timestamp("2025-03-03")
    timestamp = audit(fixture_rows(["2025-03-04T01:00:00Z"]), date_semantics="timestamp")
    assert timestamp.rows.iloc[0]["trade_date"] == pd.Timestamp("2025-03-03")
    unknown = audit(fixture_rows(["2025-03-03"]), date_semantics="timestamp")
    assert unknown.quality["invalid_date_count"] == 1
    assert unknown.quality["status"] == "unavailable"


def test_missing_volume_does_not_turn_into_zero_or_fund_flow():
    result = audit(fixture_rows(["2025-03-03"]))
    assert pd.isna(result.rows.iloc[0]["volume"])
    assert "volume_unknown_or_invalid" in result.rows.iloc[0]["quality_issues"]
    assert "资金净流入" in result.rows.iloc[0]["volume_semantics"]


def test_source_truncation_does_not_shrink_coverage_denominator():
    result = audit(fixture_rows(["2025-03-04", "2025-03-05"]))
    assert result.quality["expected_sessions"] == 5
    assert result.quality["coverage"] == 40
    assert result.quality["stale_sessions"] == 2


def test_cross_source_comparison_reports_differences_without_averaging():
    left = audit(fixture_rows(["2025-03-03", "2025-03-04"]))
    frame = fixture_rows(["2025-03-03", "2025-03-04"])
    frame.loc[0, ["open", "high", "low", "close"]] = [110, 112, 109, 111]
    right = audit(frame)
    comparison = compare_closes(left, right, 0.5)
    assert comparison["status"] == "difference_pending_review"
    assert left.complete_frame().iloc[0]["close"] == 101


def test_unexpected_holiday_and_malformed_date_reported():
    result = audit(fixture_rows(["2025-03-03", "2025-03-08", "bad-date"]), end=date(2025, 3, 8))
    assert result.quality["unexpected_sessions"] == ["2025-03-08"]
    assert result.quality["invalid_date_count"] == 1


def test_ma120_requires_120_real_consecutive_sessions_after_gap():
    instrument = get_instrument("^NDX")
    calendar = NasdaqTradingCalendar()
    start, end = date(2024, 1, 2), date(2025, 3, 7)
    sessions = calendar.schedule(instrument, start, end).index
    frame = fixture_rows(sessions)
    missing = sessions[-120]
    result = audit(frame[frame["date"] != missing].copy(), start=start, end=end)
    assert result.quality["tail_contiguous_sessions"] == 119
    assert result.quality["ma120_sufficient"] is False
    assert result.quality["window_readiness"]["120"]["sufficient"] is False
    assert pd.isna(result.aligned_frame()["close"].rolling(120, min_periods=120).mean().iloc[-1])


def test_cross_source_comparison_rejects_different_indices():
    first = audit(fixture_rows(["2025-03-03"]))
    second = audit(fixture_rows(["2025-03-03"]))
    second.rows["instrument_id"] = "US_INDEX:IXIC"
    with pytest.raises(ValueError, match="同一指数"):
        compare_closes(first, second, 0.5)
