import pytest

from quantagent.research import routes


def test_ai_context_reads_existing_snapshot_without_download(monkeypatch):
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")
    class Service:
        def latest(self):
            return {"status": "partial", "analysis_id": "fixture-id", "is_current_target": False,
                    "metadata": {"as_of_trade_date": "2025-01-02", "computed_at": "2025-01-03T00:00:00Z", "input_batch_id": "fixture-batch", "quality_version": "fixture", "quality": {"status": "pass"}, "config_hash": "fixture", "source_refs": [], "algorithm_manifest": {}},
                    **{key: {"score": None, "status": "blocked", "reasons": ["fixture"]} for key in ("trend", "risk", "breadth")}}
    monkeypatch.setattr(routes, "get_analysis_service", lambda *args: Service())
    result = routes.ai_analysis_context()
    assert result["analysis_id"] == "fixture-id"
    assert result["is_current_target"] is False
    assert result["breadth"]["score"] is None


@pytest.mark.parametrize(("failure", "status"), [(LookupError, "not_computed"), (RuntimeError, "unavailable")])
def test_missing_analysis_has_no_legacy_fallback(monkeypatch, failure, status):
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")
    def fail(*args):
        raise failure("private_database_password")
    monkeypatch.setattr(routes, "get_analysis_service", fail)
    result = routes.ai_analysis_context()
    assert result["status"] == status
    assert "private_database" not in str(result)
