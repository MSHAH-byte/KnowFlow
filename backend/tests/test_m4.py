import pytest
from fastapi.testclient import TestClient
from uuid import UUID

from app.deps import get_current_user_id, get_db_session
from app.db.models import Citation as CitationModel
from app.db.repositories import (
    CitationRepository,
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
    UserRepository,
)
from app.main import app


@pytest.fixture
def api_user(db_session, monkeypatch):
    user = UserRepository(db_session).create(
        "m4-api-user@example.com",
        "M4 API User",
    )

    def override_db_session():
        yield db_session

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user_id,
        lambda: user.id,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_db_session,
        override_db_session,
    )
    return TestClient(app), user


def _create_indexed_document(db_session, user_id, name="source.pdf"):
    document = DocumentRepository(db_session).create(
        user_id=user_id,
        name=name,
        size_bytes=100,
        storage_provider="local",
        storage_key=f"users/{user_id}/{name}",
    )
    document.status = "indexed"
    db_session.flush()
    return document


def test_conversation_crud_associations_and_nested_messages(db_session, api_user):
    client, user = api_user
    document = _create_indexed_document(db_session, user.id)

    create_response = client.post(
        "/api/v1/conversations",
        json={"documentIds": [str(document.id)], "scopeMode": "single"},
    )

    assert create_response.status_code == 200
    created = create_response.json()
    assert created["title"] == "New research"
    assert created["documentIds"] == [str(document.id)]
    assert created["scopeMode"] == "single"
    assert created["messages"] == []

    conversation_id = created["id"]
    message_repo = MessageRepository(db_session)
    user_message = message_repo.create_user_message(
        user.id,
        UUID(conversation_id),
        "What does this document say?",
    )
    assistant_message = message_repo.create_assistant_message(
        user.id,
        user_message.conversation_id,
        "It contains a finding.",
        evidence="sufficient",
        llm_provider="groq",
        llm_model="openai/gpt-oss-120b",
    )
    CitationRepository(db_session).create_batch(
        [
            CitationModel(
                user_id=user.id,
                message_id=assistant_message.id,
                document_id=document.id,
                chunk_id=f"{document.id}-p1-c0",
                page=1,
                passage="The cited finding.",
                relevance=0.9,
                rank=0,
            )
        ]
    )

    detail_response = client.get(f"/api/v1/conversations/{conversation_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert [message["role"] for message in detail["messages"]] == [
        "user",
        "assistant",
    ]
    citation = detail["messages"][1]["citations"][0]
    assert citation["documentId"] == str(document.id)
    assert citation["chunkId"] == f"{document.id}-p1-c0"
    assert citation["page"] == 1

    list_response = client.get("/api/v1/conversations")
    assert list_response.status_code == 200
    assert [item["id"] for item in list_response.json()] == [conversation_id]

    rename_response = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"title": "Updated research"},
    )
    assert rename_response.status_code == 204
    assert client.get(f"/api/v1/conversations/{conversation_id}").json()["title"] == "Updated research"

    delete_response = client.delete(f"/api/v1/conversations/{conversation_id}")
    assert delete_response.status_code == 204
    assert client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404


def test_conversation_ownership_and_document_isolation(db_session, api_user):
    client, user = api_user
    other_user = UserRepository(db_session).create("m4-other@example.com")
    own_document = _create_indexed_document(db_session, user.id, "own.pdf")
    other_document = _create_indexed_document(
        db_session,
        other_user.id,
        "other.pdf",
    )
    repo = ConversationRepository(db_session)
    own_conversation = repo.create(user.id, scope_mode="all")
    other_conversation = repo.create(other_user.id, scope_mode="all")

    assert repo.add_documents(
        user.id,
        own_conversation.id,
        [own_document.id],
    )
    assert repo.get_document_ids(user.id, own_conversation.id) == [own_document.id]
    assert repo.get_document_ids(other_user.id, own_conversation.id) == []

    response = client.post(
        "/api/v1/conversations",
        json={
            "documentIds": [str(other_document.id)],
            "scopeMode": "single",
        },
    )
    assert response.status_code == 404
    assert not repo.add_documents(
        user.id,
        own_conversation.id,
        [other_document.id],
    )
    assert repo.get_document_ids(user.id, own_conversation.id) == [own_document.id]

    assert client.get(
        f"/api/v1/conversations/{other_conversation.id}"
    ).status_code == 404
    assert client.patch(
        f"/api/v1/conversations/{other_conversation.id}",
        json={"title": "Not allowed"},
    ).status_code == 404
    assert client.delete(
        f"/api/v1/conversations/{other_conversation.id}"
    ).status_code == 404

    own_list = client.get("/api/v1/conversations").json()
    assert [item["id"] for item in own_list] == [str(own_conversation.id)]


def test_conversation_creation_validates_scope_and_index_state(db_session, api_user):
    client, user = api_user
    waiting_document = DocumentRepository(db_session).create(
        user_id=user.id,
        name="waiting.pdf",
        size_bytes=100,
        storage_provider="local",
        storage_key=f"users/{user.id}/waiting.pdf",
    )

    assert client.post(
        "/api/v1/conversations",
        json={"documentIds": [], "scopeMode": "single"},
    ).status_code == 422
    assert client.post(
        "/api/v1/conversations",
        json={"documentIds": [], "scopeMode": "selected"},
    ).status_code == 422
    assert client.post(
        "/api/v1/conversations",
        json={
            "documentIds": [str(waiting_document.id)],
            "scopeMode": "single",
        },
    ).status_code == 422
    assert client.patch(
        "/api/v1/conversations/not-a-uuid",
        json={"title": "bad id"},
    ).status_code == 400
    assert client.post(
        "/api/v1/conversations",
        json={"documentIds": [], "scopeMode": "all"},
    ).status_code == 200
