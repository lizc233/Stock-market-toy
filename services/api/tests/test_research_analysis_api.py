import _socket
import socket

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from quantagent.research import analysis_routes
from tests.test_research_analysis import make_service, QueuedExecutor


@pytest.fixture
def client(monkeypatch):
    blocked = socket.socket.connect
    def connect(sock, address):
        return _socket.socket.connect(sock, address) if address[0] in {"127.0.0.1", "::1"} else blocked(sock, address)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "false")
    app = FastAPI()
    app.include_router(analysis_routes.router)
    with TestClient(app) as client:
        yield client


def test_real_http_start_progress_cache_and_latest_are_read_only_between_runs(client, monkeypatch):
    service, calls, _ = make_service()
    monkeypatch.setattr(analysis_routes, "get_analysis_service", lambda *args: service)
    assert client.get("/api/research/analysis/latest").status_code == 404
    assert not calls
    started = client.post("/api/research/analysis/runs", json={})
    assert started.status_code == 202
    run = started.json()
    assert run["status"] == "succeeded"
    assert "algorithm_sources" not in run["snapshot"]
    assert client.get("/api/research/analysis/runs/" + run["run_id"]).json()["status"] == "succeeded"
    assert client.post("/api/research/analysis/runs", json={}).status_code == 200
    assert client.get("/api/research/analysis/latest").status_code == 200
    assert len(calls) == 1


@pytest.mark.parametrize("body", [{"symbol": "QQQ"}, {"include_breadth": "false"}, {"start": "2020-01-01"}])
def test_invalid_or_historical_request_is_422(client, body):
    assert client.post("/api/research/analysis/runs", json=body).status_code == 422


def test_disabled_analysis_never_constructs_or_fetches(client, monkeypatch):
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "false")
    monkeypatch.setattr(analysis_routes, "get_analysis_service", lambda *args: pytest.fail("disabled service must not construct"))
    assert client.post("/api/research/analysis/runs", json={}).status_code == 503


def test_busy_409_and_expired_410_are_distinct(client, monkeypatch):
    service, _, _ = make_service(executor=QueuedExecutor())
    monkeypatch.setattr(analysis_routes, "get_analysis_service", lambda *args: service)
    run = client.post("/api/research/analysis/runs", json={}).json()
    assert client.post("/api/research/analysis/runs", json={"include_breadth": True}).status_code == 409
    assert client.post("/api/research/analysis/runs", json={}).json()["run_id"] == run["run_id"]
    assert client.get("/api/research/analysis/runs/" + "a" * 8 + "-" + "0" * 32).status_code == 410


def test_database_readiness_failure_is_sanitized(client, monkeypatch):
    def fail(*args):
        raise RuntimeError("private_database_password")
    monkeypatch.setattr(analysis_routes, "get_analysis_service", fail)
    response = client.post("/api/research/analysis/runs", json={})
    assert response.status_code == 503
    assert "private_database" not in response.text


def test_archive_requires_persistence_and_never_calls_provider(client):
    assert client.get("/api/research/analysis/snapshots/" + "a" * 32).status_code == 503
    assert client.get("/api/research/analysis/snapshots/not-a-uuid").status_code == 422


@pytest.mark.parametrize(("failure", "status"), [(LookupError, 404), (RuntimeError, 503), (ValueError, 503)])
def test_archive_read_errors_are_explicit_and_sanitized(client, monkeypatch, failure, status):
    monkeypatch.setenv("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "true")
    class Repository:
        def load_analysis(self, analysis_id):
            raise failure("private_database_or_payload_details")
    monkeypatch.setattr(analysis_routes, "AnalysisRepository", Repository)
    response = client.get("/api/research/analysis/snapshots/" + "a" * 32)
    assert response.status_code == status
    assert "private_database" not in response.text


def test_archives_are_fixed_and_sources_are_only_returned_on_request(client, monkeypatch):
    monkeypatch.setenv("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "true")
    class Repository:
        def load_analysis(self, analysis_id):
            return {"analysis_id": analysis_id, "algorithm_sources": {"fixture.py": "fixture_source"}, "as_of_trade_date": "2025-01-02"}
    monkeypatch.setattr(analysis_routes, "AnalysisRepository", Repository)
    path = "/api/research/analysis/snapshots/" + "a" * 32
    assert "algorithm_sources" not in client.get(path).json()
    response = client.get(path + "?include_sources=true").json()
    assert response["archive_view"] is True
    assert response["algorithm_sources"]["fixture.py"] == "fixture_source"
