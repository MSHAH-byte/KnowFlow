from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth_security import hash_password, hash_session_token
from app.config import Settings, get_settings
from app.db.models import AuthSession
from app.db.session import get_session_factory
from app.main import app


OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "a-long-owner-password"
FRONTEND_ORIGIN = "https://knowflow.example"


@pytest.fixture
def production_client():
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://user:pass@localhost/knowflow",
        migration_database_url="postgresql+psycopg://user:pass@localhost/knowflow",
        frontend_origin=FRONTEND_ORIGIN,
        google_api_key="google-test-key",
        groq_api_key="groq-test-key",
        owner_email=OWNER_EMAIL,
        owner_password_hash=hash_password(OWNER_PASSWORD),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()


def _login(client: TestClient, email: str = OWNER_EMAIL, password: str = OWNER_PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"origin": FRONTEND_ORIGIN},
    )


def test_owner_login_without_configuration_fails_closed():
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://user:pass@localhost/knowflow",
        migration_database_url="postgresql+psycopg://user:pass@localhost/knowflow",
        frontend_origin=FRONTEND_ORIGIN,
        google_api_key="google-test-key",
        groq_api_key="groq-test-key",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app, base_url="https://testserver")
        with get_session_factory()() as db:
            sessions_before = db.query(AuthSession).count()
        response = _login(
            client,
            email="unconfigured@example.com",
            password=OWNER_PASSWORD,
        )

        assert response.status_code == 401
        with get_session_factory()() as db:
            assert db.query(AuthSession).count() == sessions_before
    finally:
        app.dependency_overrides.clear()


def test_owner_login_creates_secure_session_and_protects_api(production_client):
    response = _login(production_client)

    assert response.status_code == 200
    assert response.json() == {"email": OWNER_EMAIL}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie
    token = production_client.cookies.get("knowflow_session")
    assert token

    session_response = production_client.get("/api/v1/auth/session")
    assert session_response.status_code == 200
    assert session_response.json() == {"email": OWNER_EMAIL}
    assert production_client.get("/api/v1/documents").status_code == 200

    with get_session_factory()() as db:
        stored = db.query(AuthSession).one()
        assert stored.token_hash == hash_session_token(token)
        assert token not in stored.token_hash
        assert stored.expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)


def test_invalid_credentials_and_untrusted_user_header_are_rejected(production_client):
    response = _login(production_client, password="wrong-password")
    assert response.status_code == 401
    assert "knowflow_session" not in production_client.cookies

    protected = production_client.get(
        "/api/v1/documents",
        headers={"X-User-ID": "00000000-0000-0000-0000-000000000001"},
    )
    assert protected.status_code == 401


def test_invalid_and_expired_sessions_are_rejected(production_client):
    production_client.cookies.set("knowflow_session", "invalid-random-token")
    invalid = production_client.get("/api/v1/auth/session")
    assert invalid.status_code == 401
    production_client.cookies.clear()

    assert _login(production_client).status_code == 200
    token = production_client.cookies.get("knowflow_session")
    with get_session_factory()() as db:
        session = db.query(AuthSession).filter_by(
            token_hash=hash_session_token(token)
        ).one()
        session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    expired = production_client.get("/api/v1/auth/session")
    assert expired.status_code == 401
    assert token not in expired.text


def test_logout_revokes_session_and_rejects_cross_origin_login(production_client):
    cross_origin = production_client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        headers={"origin": "https://attacker.example"},
    )
    assert cross_origin.status_code == 403

    assert _login(production_client).status_code == 200
    cross_origin_write = production_client.post(
        "/api/v1/conversations",
        json={"documentIds": [], "scopeMode": "all"},
        headers={"origin": "https://attacker.example"},
    )
    assert cross_origin_write.status_code == 403

    logout = production_client.post(
        "/api/v1/auth/logout",
        headers={"origin": FRONTEND_ORIGIN},
    )
    assert logout.status_code == 204
    assert "knowflow_session" not in production_client.cookies
    assert production_client.get("/api/v1/documents").status_code == 401
