import _socket
import socket
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from quantagent.research import study_routes


@pytest.fixture
def client(monkeypatch):
    blocked = socket.socket.connect

    def local_connect(sock, address):
        if address[0] in {"127.0.0.1", "::1"}:
            return _socket.socket.connect(sock, address)
        return blocked(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")
    app = FastAPI()
    app.include_router(study_routes.router)
    with TestClient(app) as client:
        yield client


def test_study_creation_is_explicit_and_public_task_hides_internal_fields(client, monkeypatch):
    calls = []

    def start(batch):
        calls.append(batch)
        return {"run_id": "a" * 32, "status": "queued", "key": "internal", "updated": 999}

    monkeypatch.setattr(study_routes, "study_service", SimpleNamespace(start=start))
    response = client.post("/api/research/studies/ndx/runs", json={})
    assert response.status_code == 202
    assert response.json() == {"run_id": "a" * 32, "status": "queued"}
    assert calls == [None]


@pytest.mark.parametrize("payload", [{"batch_id": "../../secret"}, {"url": "https://example.test"}, {"batch_id": "a" * 33}])
def test_run_rejects_arbitrary_source_or_paths(client, payload):
    assert client.post("/api/research/studies/ndx/runs", json=payload).status_code == 422


def test_reading_latest_never_starts_work_and_missing_report_is_404(client, monkeypatch):
    def latest():
        raise FileNotFoundError()

    service = SimpleNamespace(store=SimpleNamespace(latest=latest), start=lambda *args: pytest.fail("GET started work"))
    monkeypatch.setattr(study_routes, "study_service", service)
    assert client.get("/api/research/studies/ndx/latest").status_code == 404


def test_broken_archive_is_explicit_503_and_never_exposes_exception(client, monkeypatch):
    def latest():
        raise ValueError("private password")

    monkeypatch.setattr(study_routes, "study_service", SimpleNamespace(store=SimpleNamespace(latest=latest)))
    response = client.get("/api/research/studies/ndx/latest")
    assert response.status_code == 503
    assert "private" not in response.text


def test_disabled_run_and_expired_task(client, monkeypatch):
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "false")
    assert client.post("/api/research/studies/ndx/runs", json={}).status_code == 503
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "true")

    def progress(run_id):
        raise LookupError()

    monkeypatch.setattr(study_routes, "study_service", SimpleNamespace(progress=progress))
    assert client.get("/api/research/studies/ndx/runs/" + "a" * 32).status_code == 410


def test_dates_are_paged_and_outcomes_explicitly_identified(client, monkeypatch):
    study = {"features": [{"date": "2025-01-02"}, {"date": "2025-01-03"}],
             "outcomes": {"2025-01-02": {}, "2025-01-03": {}}}
    monkeypatch.setattr(study_routes, "study_service", SimpleNamespace(store=SimpleNamespace(load=lambda study_id: study)))
    response = client.get("/api/research/studies/ndx/reports/" + "a" * 64 + "/dates?offset=1&limit=1")
    assert response.status_code == 200
    assert response.json()["features"] == [{"date": "2025-01-03"}]
    assert "事后" in response.json()["notice"]
    assert client.get("/api/research/studies/ndx/reports/" + "a" * 64 + "/dates?limit=101").status_code == 422


def test_invalid_anchor_returns_422_instead_of_another_date(client, monkeypatch):
    monkeypatch.setattr(study_routes, "study_service", SimpleNamespace(store=SimpleNamespace(load=lambda study_id: {})))
    monkeypatch.setattr(study_routes, "historical_view", lambda *args: (_ for _ in ()).throw(LookupError()))
    response = client.get("/api/research/studies/ndx/reports/" + "a" * 64 + "?anchor_date=2025-01-04")
    assert response.status_code == 422
