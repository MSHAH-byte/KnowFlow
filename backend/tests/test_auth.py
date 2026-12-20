from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth_security import hash_password, hash_session_token
from app.config import Settings, get_settings
from app.db.models import AuthSession
from app.db.repositories import DocumentRepository, UserRepository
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


def _register(
    client: TestClient,
    email: str,
    password: str = "a-long-user-password",
):
    return client.post(
        "/api/v1/auth/register",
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


def test_registration_creates_user_hash_workspace_and_persistent_session(production_client):
    email = "  New.User@Example.com "
    password = "a-long-user-password"
    unauthenticated = TestClient(app, base_url="https://testserver")
    assert unauthenticated.get("/api/v1/documents").status_code == 401

    response = _register(production_client, email, password)

    assert response.status_code == 201
    assert response.json() == {"email": "new.user@example.com"}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie
    assert production_client.get("/api/v1/auth/session").json() == {
        "email": "new.user@example.com"
    }
    assert production_client.get("/api/v1/settings").status_code == 200
    assert production_client.get("/api/v1/documents").json() == []

    with get_session_factory()() as db:
        user = UserRepository(db).get_by_email("NEW.USER@example.com")
        assert user is not None
        assert user.password_hash is not None
        assert user.password_hash.startswith("scrypt$")
        assert user.password_hash != password


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("invalid-email", "a-long-user-password"),
        ("valid@example.com", "too-short"),
    ],
)
def test_registration_rejects_invalid_email_and_short_password(
    production_client,
    email,
    password,
):
    response = _register(production_client, email, password)
    assert response.status_code == 422
    assert "knowflow_session" not in production_client.cookies


def test_registration_rejects_duplicate_email_case_insensitively(production_client):
    assert _register(production_client, "duplicate@example.com").status_code == 201

    duplicate = _register(
        TestClient(app, base_url="https://testserver"),
        " Duplicate@Example.com ",
    )
    assert duplicate.status_code == 409


def test_registered_user_login_validates_credentials_and_keeps_session(production_client):
    email = "login-user@example.com"
    password = "another-long-password"
    assert _register(production_client, email, password).status_code == 201

    login_client = TestClient(app, base_url="https://testserver")
    invalid = _login(login_client, email, "incorrect-long-password")
    assert invalid.status_code == 401
    assert "knowflow_session" not in login_client.cookies

    valid = _login(login_client, email.upper(), password)
    assert valid.status_code == 200
    assert valid.json() == {"email": email}
    assert login_client.get("/api/v1/auth/session").status_code == 200
    assert login_client.get("/api/v1/documents").status_code == 200


def test_registered_users_cannot_access_each_others_documents_conversations_or_rag(
    production_client,
):
    user_one_email = "isolated-one@example.com"
    user_two_email = "isolated-two@example.com"
    assert _register(production_client, user_one_email).status_code == 201
    user_two_client = TestClient(app, base_url="https://testserver")
    assert _register(user_two_client, user_two_email).status_code == 201

    with get_session_factory()() as db:
        user_one = UserRepository(db).get_by_email(user_one_email)
        user_two = UserRepository(db).get_by_email(user_two_email)
        assert user_one is not None and user_two is not None
        documents = DocumentRepository(db)
        user_one_document = documents.create(
            user_one.id, "one.pdf", 100, "local", "one.pdf"
        )
        user_one_document.status = "indexed"
        user_two_document = documents.create(
            user_two.id, "two.pdf", 100, "local", "two.pdf"
        )
        user_two_document.status = "indexed"
        db.commit()
        user_one_document_id = user_one_document.id
        user_two_document_id = user_two_document.id

    user_one_documents = production_client.get("/api/v1/documents")
    user_two_documents = user_two_client.get("/api/v1/documents")
    assert [item["name"] for item in user_one_documents.json()] == ["one.pdf"]
    assert [item["name"] for item in user_two_documents.json()] == ["two.pdf"]
    assert (
        production_client.get(
            f"/api/v1/documents/{user_two_document_id}"
        ).status_code
        == 404
    )

    conversation_response = production_client.post(
        "/api/v1/conversations",
        json={
            "documentIds": [str(user_one_document_id)],
            "scopeMode": "single",
        },
        headers={"origin": FRONTEND_ORIGIN},
    )
    assert conversation_response.status_code == 200
    conversation_id = conversation_response.json()["id"]
    assert user_two_client.get(
        f"/api/v1/conversations/{conversation_id}"
    ).status_code == 404
    assert user_two_client.get("/api/v1/conversations").json() == []

    cross_user_conversation = production_client.post(
        "/api/v1/conversations",
        json={
            "documentIds": [str(user_two_document_id)],
            "scopeMode": "single",
        },
        headers={"origin": FRONTEND_ORIGIN},
    )
    assert cross_user_conversation.status_code == 404

    cross_user_chat = production_client.post(
        "/api/v1/chat",
        json={
            "conversationId": conversation_id,
            "question": "What does the other user's document say?",
            "documentIds": [str(user_two_document_id)],
            "scopeMode": "single",
        },
        headers={"origin": FRONTEND_ORIGIN},
    )
    assert cross_user_chat.status_code == 422
