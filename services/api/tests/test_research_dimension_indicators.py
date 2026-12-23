from datetime import timedelta
import math

import pandas as pd
import pytest

from quantagent.research.analysis_config import AnalysisConfig
from quantagent.research.dimension_indicators import calculate_indicators, seeded_average, wilder_atr, wilder_rsi


def fixture_rows(count=250):
    sessions = pd.bdate_range("2024-01-02", periods=count)
    close = pd.Series([100 + position * 0.1 + math.sin(position / 7) * 0.2 for position in range(count)])
    rows = pd.DataFrame({"trade_date": sessions, "open": close, "high": close + 1, "low": close - 1,
                         "close": close, "is_complete": True, "quality_status": "pass"})
    return rows, sessions


def calculate(rows, sessions):
    return calculate_indicators(rows, sessions, target_date=sessions[-1].date())


def test_sma_seed_and_recursive_step_are_hand_checked():
    result = seeded_average(pd.Series([1.0, 2.0, 3.0, 8.0]), 3, 0.5)
    assert result.iloc[:2].isna().all()
    assert result.iloc[2:].tolist() == [2.0, 5.0]


def test_wilder_rsi_matches_published_example_seed_and_next_step():
    close = pd.Series([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
                       45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.0])
    result = wilder_rsi(close)
    assert result.iloc[:14].isna().all()
    assert result.iloc[14] == pytest.approx(70.4641350211)
    assert result.iloc[15] == pytest.approx(66.2496185536)


@pytest.mark.parametrize(("values", "expected"), [([10.0] * 20, 50), (list(range(1, 21)), 100), (list(range(20, 0, -1)), 0)])
def test_rsi_flat_up_and_down_edges(values, expected):
    assert wilder_rsi(pd.Series(values)).iloc[-1] == expected


def test_atr_excludes_first_row_and_uses_hand_checked_wilder_step():
    frame = pd.DataFrame({"high": [12.0, 14.0, 15.0, 17.0], "low": [9.0, 10.0, 11.0, 11.0], "close": [11.0, 13.0, 12.0, 15.0]})
    result = wilder_atr(frame, period=2)
    assert result.iloc[:2].isna().all()
    assert result.iloc[2:].tolist() == [4.0, 5.0]


@pytest.mark.parametrize(("count", "slope_ready", "score_ready"), [(124, False, False), (125, True, False), (249, True, False), (250, True, True)])
def test_real_window_boundaries(count, slope_ready, score_ready):
    rows, sessions = fixture_rows(count)
    result = calculate(rows, sessions)
    assert result["metrics"]["slope_ma120_5_pct"]["available"] is slope_ready
    assert result["readiness"]["trend_ready"] is score_ready
    assert result["readiness"]["risk_ready"] is score_ready


def test_gap_restarts_windows_without_compressing_sessions():
    rows, sessions = fixture_rows(300)
    rows = rows.drop(index=200)
    result = calculate(rows, sessions)
    assert result["readiness"]["close_contiguous_sessions"] == 99
    assert result["metrics"]["ma120"]["value"] is None
    assert result["readiness"]["trend_ready"] is False


def test_unfinished_or_rejected_last_bar_cannot_enter_daily_indicators():
    for column, value in (("is_complete", False), ("quality_status", "rejected")):
        rows, sessions = fixture_rows()
        rows.loc[249, column] = value
        result = calculate(rows, sessions)
        assert result["metrics"]["close"]["value"] is None
        assert result["readiness"]["trend_ready"] is False


def test_future_rows_do_not_change_target_values_or_input_hash():
    rows, sessions = fixture_rows(251)
    target = sessions[249].date()
    expected = calculate_indicators(rows.iloc[:250], sessions[:250], target_date=target)
    rows.loc[250, ["open", "high", "low", "close"]] = [1e6, 1e9, -1.0, 2e6]
    actual = calculate_indicators(rows, sessions, target_date=target)
    assert actual == expected


def test_older_history_does_not_change_fixed_250_session_values():
    rows, sessions = fixture_rows(350)
    full = calculate(rows, sessions)
    tail = calculate(rows.iloc[-250:], sessions[-250:])
    assert full["input_hash"] == tail["input_hash"]
    assert {key: metric["value"] for key, metric in full["metrics"].items()} == {key: metric["value"] for key, metric in tail["metrics"].items()}
    assert full["macd_observations"] == tail["macd_observations"]


def test_volatility_uses_log_returns_sample_std_and_252_annualization():
    rows, sessions = fixture_rows()
    result = calculate(rows, sessions)
    returns = [math.log(rows.close.iloc[position] / rows.close.iloc[position - 1]) for position in range(230, 250)]
    average = sum(returns) / 20
    expected = math.sqrt(sum((value - average) ** 2 for value in returns) / 19) * math.sqrt(252) * 100
    assert result["metrics"]["hv20_pct"]["value"] == pytest.approx(expected, abs=1e-10)


def test_bad_high_resets_ohlc_readiness_without_filling_it():
    rows, sessions = fixture_rows()
    rows.loc[245, "high"] = float("inf")
    result = calculate(rows, sessions)
    assert result["readiness"]["risk_ready"] is False
    assert result["readiness"]["ohlc_contiguous_sessions"] == 4
    assert result["metrics"]["atr14_wilder"]["value"] is None


def test_duplicate_target_dates_and_invalid_expected_axis_are_rejected():
    rows, sessions = fixture_rows()
    with pytest.raises(ValueError, match="duplicate_audited_dates"):
        calculate(pd.concat([rows, rows.iloc[[-1]]]), sessions)
    with pytest.raises(ValueError, match="invalid_expected_session_axis"):
        calculate(rows, sessions[::-1])
    with pytest.raises(ValueError, match="target_missing"):
        calculate_indicators(rows, sessions, target_date=sessions[-1].date() + timedelta(days=1))


def test_config_is_immutable_versioned_and_rejects_nonfinite_parameters():
    config = AnalysisConfig()
    params = config.as_dict()
    params["ma_periods"].append(999)
    assert config.as_dict()["ma_periods"] == [20, 60, 120]
    assert config.config_hash == AnalysisConfig().config_hash
    for options in ({"input_sessions": 249}, {"trend_weights": (1.0, 1.0, 1.0, 1.0)}, {"atr_range_pct": float("nan")}, {"risk_weights": [0.35, 0.35, 0.3]}):
        with pytest.raises(ValueError):
            AnalysisConfig(**options)
