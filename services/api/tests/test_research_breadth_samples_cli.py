import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def reader(monkeypatch):
    scripts = Path(__file__).parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("breadth_samples_reader", scripts / "analyze_breadth_samples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_yahoo_timestamp_uses_new_york_exchange_date_and_preserves_null(reader):
    timestamp = int(pd.Timestamp("2024-06-07T13:30:00Z").timestamp())
    body = {"chart": {"error": None, "result": [{"meta": {"symbol": "FIXTURE", "exchangeTimezoneName": "America/New_York"},
                                                 "timestamp": [timestamp], "indicators": {"quote": [{"close": [None]}]}}]}}
    result = reader.yahoo_closes(body, "FIXTURE")
    assert result.index[0] == pd.Timestamp("2024-06-07")
    assert pd.isna(result.iloc[0])
    with pytest.raises(ValueError, match="identity_or_timezone"):
        reader.yahoo_closes(body, "OTHER")


def test_http_error_payload_does_not_count_as_yahoo_data(reader):
    with pytest.raises(ValueError, match="yahoo_chart_error"):
        reader.yahoo_closes({"chart": {"error": {"code": "Unauthorized"}, "result": None}}, "FIXTURE")


def test_raw_evidence_must_match_both_report_and_artifact_hashes(reader, tmp_path):
    artifact = tmp_path / "public.json"
    artifact.write_text("original", encoding="utf-8")
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"artifact_manifest": {"public.json": hashlib.sha256(artifact.read_bytes()).hexdigest()}}), encoding="utf-8")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    assert reader.verified_report(tmp_path, digest)["artifact_manifest"]
    artifact.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact_hash"):
        reader.verified_report(tmp_path, digest)
    with pytest.raises(ValueError, match="report_hash"):
        reader.verified_report(tmp_path, "0" * 64)
