import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    test_db = tmp_path / "test_notes.db"
    monkeypatch.setenv("DB_PATH", str(test_db))
    with TestClient(app) as test_client:
        yield test_client


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_and_list_notes(client):
    payload = {"title": "DevOps Task", "content": "Deploy Notes API to Kubernetes"}
    create_resp = client.post("/notes", json=payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["title"] == payload["title"]
    assert created["content"] == payload["content"]
    assert "id" in created

    list_resp = client.get("/notes")
    assert list_resp.status_code == 200
    notes = list_resp.json()
    assert len(notes) == 1
    assert notes[0]["title"] == payload["title"]


def test_metrics_endpoint(client):
    client.get("/notes")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "http_request_duration_seconds" in response.text


def test_simulate_error(client):
    response = client.get("/simulate-error")
    assert response.status_code == 500