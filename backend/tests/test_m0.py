import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_health_endpoint(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "env" in data
    assert "llm" in data
    assert "storage" in data
    assert "chroma" in data
    assert "models_loaded" in data


def test_settings_endpoint_local(client):
    response = client.get("/api/v1/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["display_name"] == "Alex Morgan"
    assert data["workspace_name"] == "Northstar Research"
    assert data["provider"] == "Gemini Flash"
    assert data["top_k"] == 10
    assert data["default_scope"] == "all"


def test_settings_patch_local(client):
    payload = {
        "display_name": "Test User",
        "email": "test@example.com",
        "workspace_name": "Test Workspace",
        "provider": "Groq",
        "top_k": 15,
        "default_scope": "selected",
    }
    response = client.patch("/api/v1/settings", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["display_name"] == "Test User"
    assert data["top_k"] == 15
