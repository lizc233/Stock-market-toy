import importlib.util
from pathlib import Path

import pandas as pd
import pytest
import requests


@pytest.fixture
def probe():
    path = Path(__file__).parents[1] / "scripts/verify_breadth_sources.py"
    spec = importlib.util.spec_from_file_location("breadth_source_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prices(dates):
    return pd.DataFrame({"date": dates, "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0})


def test_exchange_date_encoding_does_not_shift_friday_to_thursday(probe):
    expected = pd.DatetimeIndex(["2024-06-07", "2024-06-10"])
    frame = prices(["2024-06-07T00:00:00.000Z", "2024-06-10T00:00:00.000Z"])
    result = probe.frame_contract(frame, expected)
    assert result["missing_sessions"] == []
    assert result["continuous_tail_sessions"] == 2
    assert result["last_raw_date"] == "2024-06-10"


def test_missing_session_stays_missing_and_resets_warmup(probe):
    expected = pd.date_range("2024-06-03", periods=5, freq="B")
    result = probe.frame_contract(prices(["2024-06-03", "2024-06-04", "2024-06-06", "2024-06-07"]), expected)
    assert result["valid_sessions"] == 4
    assert result["missing_sessions"] == ["2024-06-05"]
    assert result["continuous_tail_sessions"] == 2


def test_conflicting_date_is_rejected_instead_of_keeping_last(probe):
    frame = prices(["2024-06-07", "2024-06-07"])
    frame.loc[1, "close"] = 100.5
    result = probe.frame_contract(frame, pd.DatetimeIndex(["2024-06-07"]))
    assert result["duplicate_date_count"] == 1
    assert result["valid_sessions"] == 0


def test_after_target_bars_do_not_extend_warmup(probe):
    frame = prices(["2024-06-07", "2024-06-10"])
    result = probe.frame_contract(frame, pd.DatetimeIndex(["2024-06-07"]))
    assert result["after_target_rows_excluded"] == 1
    assert result["continuous_tail_sessions"] == 1


def test_member_count_does_not_invent_issuer_mapping(probe):
    rows = [{"symbol": f"S{index}", "companyName": "Same display name"} for index in range(101)]
    result = probe.membership_contract({"data": {"totalrecords": 101, "data": {"rows": rows}}})
    assert result["complete"] is True
    assert result["unique_security_count"] == 101
    assert result["issuer_count"] is None
    assert result["multiple_class_issuer_count"] is None
    rows[-1]["symbol"] = rows[0]["symbol"]
    assert probe.membership_contract({"data": {"totalrecords": 101, "data": {"rows": rows}}})["complete"] is False


def test_request_failure_is_evidence_not_success(probe, monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise requests.Timeout("private transport details")

    monkeypatch.setattr(probe.requests, "get", fail)
    evidence, body = probe.capture_get(tmp_path, "response.txt", "https://example.test/public")
    assert evidence["status"] == "request_failed"
    assert evidence["error_class"] == "Timeout"
    assert "private" not in str(evidence)
    assert body is None


def test_invalid_ohlc_is_not_a_valid_price_sample(probe):
    frame = prices(["2024-06-07"])
    frame.loc[0, "close"] = float("inf")
    result = probe.frame_contract(frame, pd.DatetimeIndex(["2024-06-07"]))
    assert result["invalid_ohlc_count"] == 1
    assert result["valid_sessions"] == 0
