from datetime import date, datetime, timezone

import pandas as pd
import pytest
import socket
import _socket
from fastapi import FastAPI
from fastapi.testclient import TestClient

from quantagent.research import history_routes
from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService, HistoryUnavailable
from quantagent.research.providers import SinaHistoryProvider


@pytest.fixture
def client(monkeypatch):
    blocked_connect = socket.socket.connect

    def event_loop_connect(sock, address):
        if address[0] in {"127.0.0.1", "::1"}:
            return _socket.socket.connect(sock, address)
        return blocked_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", event_loop_connect)
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "false")
    app = FastAPI()
    app.include_router(history_routes.router)
    with TestClient(app) as client:
        yield client


def reader(monkeypatch, gap=False):
    calls = []
    days = pd.date_range("2025-03-03", "2025-03-07", freq="B")
    if gap:
        days = days.delete(2)

    def fetcher(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame({"date": days, "open": range(100, 100 + len(days)), "high": range(102, 102 + len(days)),
                             "low": range(99, 99 + len(days)), "close": range(101, 101 + len(days))})

    service = HistoryService(HistoryConfig(enabled=True, provider_order=("sina",)),
                             providers={"sina": SinaHistoryProvider(fetcher)},
                             clock=lambda: datetime(2025, 3, 8, 12, tzinfo=timezone.utc))
    monkeypatch.setattr(history_routes, "get_history_service", lambda config: service)
    return calls


PARAMS = {"symbol": "^NDX", "start": "2025-03-03", "end": "2025-03-07"}


def test_real_http_history_and_quality_share_audit_cache(client, monkeypatch):
    calls = reader(monkeypatch)
    history = client.get("/api/research/market/history", params=PARAMS)
    assert history.status_code == 200
    assert len(history.json()["bars"]) == 5
    quality = client.get("/api/research/market/data-quality", params=PARAMS)
    assert quality.status_code == 200
    assert quality.json()["cached"] is True
    assert "bars" not in quality.json()
    assert history.json()["provenance"]["dataset_id"] == quality.json()["provenance"]["dataset_id"]
    assert len(calls) == 1


def test_index_identity_and_degraded_status_are_explicit(client, monkeypatch):
    calls = reader(monkeypatch, gap=True)
    response = client.get("/api/research/market/history", params={**PARAMS, "symbol": "^IXIC"})
    assert response.status_code == 200
    assert response.json()["instrument"]["symbol"] == "^IXIC"
    assert response.json()["quality"]["status"] == "degraded"
    assert response.json()["quality"]["missing_sessions"] == ["2025-03-05"]
    assert calls[0]["symbol"] == ".IXIC"


@pytest.mark.parametrize("params", [
    {**PARAMS, "symbol": "QQQ"}, {**PARAMS, "price_basis": "total_return"},
    {**PARAMS, "start": "not-a-date"}, {**PARAMS, "start": "2025-03-08"},
    {**PARAMS, "end": "2099-01-01"},
])
def test_invalid_requests_are_422(client, monkeypatch, params):
    reader(monkeypatch)
    assert client.get("/api/research/market/history", params=params).status_code == 422


def test_disabled_module_explains_state_without_fetch(client, monkeypatch):
    calls = reader(monkeypatch)
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "false")
    response = client.get("/api/research/market/history", params=PARAMS)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "feature_disabled"
    assert not calls
    capability = client.get("/api/research/capabilities").json()
    assert capability["enabled"] is False
    assert capability["yahoo_validation"] == "not_verified"
    assert "MYSQL_PASSWORD" not in str(capability)


def test_source_failure_returns_structured_503(client, monkeypatch):
    class BrokenService:
        def get_history(self, *args):
            raise HistoryUnavailable("fixture unavailable", [{"source": "sina", "status": "failed"}])

    monkeypatch.setattr(history_routes, "get_history_service", lambda config: BrokenService())
    response = client.get("/api/research/market/data-quality", params=PARAMS)
    assert response.status_code == 503
    assert response.json()["detail"]["attempts"][0]["source"] == "sina"


def test_archive_read_gated_separately(client):
    response = client.get("/api/research/market/history/batches/" + "a" * 32)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "persistence_disabled"


def test_yahoo_diagnostics_only_reads_memory_without_download(client, monkeypatch):
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda **kwargs: pytest.fail("Diagnostics must not fetch prices"))
    response = client.get("/api/research/sources/yahoo")
    assert response.status_code == 200
    payload = response.json()
    assert payload["max_concurrent_library_calls"] == 1
    assert payload["additional_application_retries"] == 0
    assert len(payload["events"]) <= 200


def test_breadth_capability_distinguishes_algorithm_from_collection(client, monkeypatch):
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")
    monkeypatch.setattr(history_routes, "get_history_service", lambda *args: pytest.fail("Capabilities must not download history"))
    response = client.get("/api/research/capabilities")
    assert response.status_code == 200
    analysis = response.json()["analysis"]
    assert analysis["enabled"] is True
    assert analysis["breadth_status"] == "blocked_source_verification"
    breadth = analysis["breadth_availability"]
    assert breadth["calculation_implemented"] is True
    assert breadth["production_collection_connected"] is False
    assert breadth["source_validation"] == "not_approved"
    assert breadth["can_run"] is False
    assert breadth["coverage_pct"] is None
    assert len(breadth["requirements"]) == 3
    assert analysis["automatic_ddl"] is False


def test_enabling_analysis_does_not_override_breadth_source_gate(client, monkeypatch):
    for enabled in ("false", "true"):
        monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", enabled)
        payload = client.get("/api/research/capabilities").json()
        assert payload["analysis"]["enabled"] is (enabled == "true")
        assert payload["analysis"]["breadth_availability"]["can_run"] is False
