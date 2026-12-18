import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth_security import hash_password
from app.config import Settings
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
    assert data["provider"] == "Groq"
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


def test_settings_patch_rejects_unavailable_provider(client):
    response = client.patch(
        "/api/v1/settings",
        json={
            "display_name": "Test User",
            "email": "test@example.com",
            "workspace_name": "Test Workspace",
            "provider": "Legacy provider",
            "top_k": 10,
            "default_scope": "all",
        },
    )
    assert response.status_code == 422


def test_render_requires_explicit_production_mode(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("APP_ENV", raising=False)

    with pytest.raises(ValidationError, match="APP_ENV must be production on Render"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("database_url", "migration_database_url"),
    [
        ("sqlite:///./data/app.db", "postgresql+psycopg://localhost/neondb"),
        ("postgresql+psycopg://localhost/neondb", "sqlite:///./data/app.db"),
    ],
)
def test_production_settings_reject_sqlite_fallback(
    monkeypatch,
    database_url,
    migration_database_url,
):
    monkeypatch.delenv("RENDER", raising=False)

    with pytest.raises(ValidationError, match="SQLite not allowed"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=database_url,
            migration_database_url=migration_database_url,
        )


def test_render_accepts_production_postgres_configuration(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://localhost/knowflow",
        migration_database_url="postgresql+psycopg://localhost/knowflow",
        frontend_origin="https://knowflow.example",
        google_api_key="google-test-key",
        groq_api_key="groq-test-key",
        owner_email="owner@example.com",
        owner_password_hash=hash_password("a-long-owner-password"),
    )

    assert settings.is_production
    assert settings.resolve_database_url().startswith("postgresql+psycopg://")
    assert settings.resolve_migration_database_url().startswith("postgresql+psycopg://")


def test_production_settings_allow_owner_auth_to_be_unconfigured():
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://localhost/knowflow",
        migration_database_url="postgresql+psycopg://localhost/knowflow",
        frontend_origin="https://knowflow.example",
        google_api_key="google-test-key",
        groq_api_key="groq-test-key",
        owner_email="",
        owner_password_hash="",
    )

    assert settings.is_production
    assert settings.owner_email == ""
    assert settings.owner_password_hash == ""


@pytest.mark.parametrize(
    ("google_api_key", "groq_api_key", "message"),
    [
        ("", "groq-test-key", "GOOGLE_API_KEY is required"),
        ("google-test-key", "", "GROQ_API_KEY is required"),
    ],
)
def test_production_requires_google_and_groq_credentials(
    google_api_key,
    groq_api_key,
    message,
):
    with pytest.raises(ValidationError, match=message):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://localhost/knowflow",
            migration_database_url="postgresql+psycopg://localhost/knowflow",
            frontend_origin="https://knowflow.example",
            google_api_key=google_api_key,
            groq_api_key=groq_api_key,
        )


def test_production_rejects_local_ollama_provider():
    with pytest.raises(ValidationError, match="OLLAMA_ENABLED must be false"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://localhost/knowflow",
            migration_database_url="postgresql+psycopg://localhost/knowflow",
            frontend_origin="https://knowflow.example",
            google_api_key="google-test-key",
            groq_api_key="groq-test-key",
            ollama_enabled=True,
        )


@pytest.mark.parametrize(
    ("owner_email", "owner_password_hash"),
    [
        ("owner@example.com", ""),
        ("", "not-a-supported-hash"),
    ],
)
def test_production_settings_reject_partial_owner_auth_configuration(
    owner_email,
    owner_password_hash,
):
    with pytest.raises(ValidationError, match="must be configured together"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://localhost/knowflow",
            migration_database_url="postgresql+psycopg://localhost/knowflow",
            frontend_origin="https://knowflow.example",
            owner_email=owner_email,
            owner_password_hash=owner_password_hash,
        )
