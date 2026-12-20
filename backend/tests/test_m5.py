import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document as LCDocument
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.models import Base, Citation, Conversation, Document, Message, User
from app.db.repositories import (
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
    UserRepository,
)
from app.deps import get_current_user_id, get_db_session
from app.exceptions import ServiceUnavailableError
from app.main import app
from app.rag.llm import generate_with_configured_provider, generate_with_groq
from app.schemas import ChatRequest
from app.services.qa import _LeaseHeartbeat, _payload_hash
from app.services.retrieval import ScoredChunk, retrieve_chunks
from database_safety import (
    resolve_verified_pytest_temp_root,
    sqlite_url_for_path,
    validate_postgres_test_database_connection,
    validate_postgres_test_database_url,
    validate_sqlite_test_database_url,
)


@pytest.fixture
def chat_environment(tmp_path, tmp_path_factory, monkeypatch):
    pytest_temp_root = resolve_verified_pytest_temp_root(
        tmp_path_factory.getbasetemp()
    )
    test_database_url = os.environ.get("KNOWFLOW_TEST_DATABASE_URL")
    postgres_test_database = bool(test_database_url)
    if test_database_url:
        validate_postgres_test_database_url(test_database_url)

        engine = create_engine(test_database_url, pool_pre_ping=True)
    else:
        database_path = tmp_path / "m5.sqlite"
        test_database_url = sqlite_url_for_path(database_path)

        engine = create_engine(
            test_database_url,
            connect_args={"check_same_thread": False},
        )

    def validate_target(session=None):
        bound = session.get_bind() if session is not None else engine
        bound_engine = getattr(bound, "engine", bound)
        bound_url = bound_engine.url.render_as_string(hide_password=False)
        if make_url(bound_url) != make_url(test_database_url):
            raise RuntimeError("M5 session is not bound to its approved test database")

        if make_url(bound_url).get_backend_name() == "postgresql":
            validate_postgres_test_database_url(test_database_url)
            validate_postgres_test_database_connection(
                bound_engine,
                test_database_url,
            )
        else:
            validate_sqlite_test_database_url(test_database_url, pytest_temp_root)

    validate_target()
    if not postgres_test_database:
        Base.metadata.create_all(engine)

    session_info = {"test_database_safety_validator": validate_target}
    if not postgres_test_database:
        session_info.update(
            approved_sqlite_database_url=test_database_url,
            approved_sqlite_directory=tmp_path,
        )

    session_factory = sessionmaker(
        bind=engine,
        info=session_info,
        expire_on_commit=True,
    )

    with session_factory() as db:
        user = UserRepository(db).create(
            f"{uuid4()}@m5.example",
            "M5 User",
        )
        other_user = UserRepository(db).create(
            f"{uuid4()}@m5.example",
            "Other User",
        )
        document_repo = DocumentRepository(db)
        document = document_repo.create(
            user.id,
            "first.pdf",
            100,
            "local",
            "first.pdf",
        )
        document.status = "indexed"
        second_document = document_repo.create(
            user.id,
            "second.pdf",
            100,
            "local",
            "second.pdf",
        )
        second_document.status = "indexed"
        foreign_document = document_repo.create(
            other_user.id,
            "foreign.pdf",
            100,
            "local",
            "foreign.pdf",
        )
        foreign_document.status = "indexed"
        conversation = ConversationRepository(db).create(user.id)
        user_id = user.id
        other_user_id = other_user.id
        document_id = document.id
        second_document_id = second_document.id
        foreign_document_id = foreign_document.id
        conversation_id = conversation.id
        validate_target()
        db.commit()

    def override_db_session():
        db = session_factory()
        try:
            yield db
            validate_target()
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user_id,
        lambda: user_id,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_db_session,
        override_db_session,
    )
    monkeypatch.setattr(
        "app.db.session.get_session_factory",
        lambda: session_factory,
    )

    yield SimpleNamespace(
        client=TestClient(app),
        session_factory=session_factory,
        is_postgres=engine.dialect.name == "postgresql",
        user_id=user_id,
        other_user_id=other_user_id,
        document_id=document_id,
        second_document_id=second_document_id,
        foreign_document_id=foreign_document_id,
        conversation_id=conversation_id,
    )
    engine.dispose()


def _chat_payload(environment, key=None, document_ids=None, question="What is the finding?"):
    payload = {
        "conversationId": str(environment.conversation_id),
        "question": question,
        "documentIds": [
            str(document_id)
            for document_id in (
                document_ids
                if document_ids is not None
                else [environment.document_id]
            )
        ],
        "scopeMode": "selected",
    }
    if key:
        payload["idempotencyKey"] = key
    return payload


def _scored_chunk(document_id, page, text, relevance, user_id):
    return ScoredChunk(
        document=LCDocument(
            page_content=text,
            metadata={
                "user_id": str(user_id),
                "document_id": str(document_id),
                "chunk_id": f"{document_id}-p{page}-c0",
                "page": page,
                "chunk_index": page - 1,
            },
        ),
        relevance=relevance,
    )


def _mock_grounded_generation(monkeypatch, environment):
    retrieval_calls = []
    provider_calls = []

    def fake_retrieve(query, user_id, document_ids, settings, **kwargs):
        retrieval_calls.append((user_id, list(document_ids)))
        return [
            _scored_chunk(
                environment.document_id,
                2,
                "Finding from the authorized source.",
                0.91,
                environment.user_id,
            )
        ]

    def fake_generate(prompt, settings):
        provider_calls.append(prompt)
        return "Supported answer [1](citation-1)", "groq", settings.groq_model

    monkeypatch.setattr("app.services.qa.retrieve_chunks", fake_retrieve)
    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        fake_generate,
    )
    return retrieval_calls, provider_calls


def test_retrieval_requires_scope_filters_user_and_orders_by_similarity(monkeypatch):
    user_id = uuid4()
    document_id = uuid4()
    documents = [
        LCDocument(
            page_content="Low rank",
            metadata={"document_id": str(document_id), "page": 1},
        ),
        LCDocument(
            page_content="High rank",
            metadata={"document_id": str(document_id), "page": 2},
        ),
    ]

    class FakeChroma:
        def similarity_search_with_relevance_scores(self, query, k, filter):
            assert query == "question"
            assert k == 10
            assert filter == {
                "$and": [
                    {"user_id": str(user_id)},
                    {"document_id": {"$in": [str(document_id)]}},
                ]
            }
            return [(documents[0], 0.21), (documents[1], 0.87)]

    monkeypatch.setattr(
        "app.services.retrieval.get_chroma_client",
        lambda settings: FakeChroma(),
    )

    results = retrieve_chunks(
        "question",
        user_id,
        [document_id],
        Settings(),
    )
    assert [item.document.page_content for item in results] == [
        "High rank",
        "Low rank",
    ]
    assert [item.relevance for item in results] == [0.87, 0.21]

    with pytest.raises(ValueError, match="at least one document ID"):
        retrieve_chunks("question", user_id, [], Settings())


def test_configured_local_ollama_provider_is_selected(monkeypatch):
    settings = Settings(ollama_enabled=True, ollama_model="local-test-model")
    calls = []

    class FakeModel:
        def invoke(self, prompt):
            calls.append(prompt)
            return SimpleNamespace(content="Local answer")

    monkeypatch.setattr(
        "app.rag.llm.create_chat_model",
        lambda provider, settings, timeout: FakeModel(),
    )

    result = generate_with_configured_provider("local prompt", settings)

    assert result == ("Local answer", "ollama", "local-test-model")
    assert calls == ["local prompt"]


def test_ollama_chat_model_uses_local_configuration(monkeypatch):
    from app.rag.llm import create_chat_model

    calls = {}

    class FakeChatOllama:
        def __init__(self, **kwargs):
            calls.update(kwargs)

    monkeypatch.setitem(
        sys.modules,
        "langchain_ollama",
        SimpleNamespace(ChatOllama=FakeChatOllama),
    )
    settings = Settings(
        ollama_enabled=True,
        ollama_model="local-test-model",
        ollama_base_url="http://localhost:11434",
    )

    model = create_chat_model("ollama", settings, timeout=30)

    assert isinstance(model, FakeChatOllama)
    assert calls == {
        "model": "local-test-model",
        "base_url": "http://localhost:11434",
        "temperature": 0,
        "client_kwargs": {"timeout": 30},
    }


def test_groq_provider_generates_answer(monkeypatch):
    settings = Settings(groq_api_key="groq-key")
    attempts = []

    class FakeModel:
        def __init__(self, provider):
            self.provider = provider

        def invoke(self, prompt):
            attempts.append((self.provider, prompt))
            return SimpleNamespace(content="Grounded answer")

    monkeypatch.setattr(
        "app.rag.llm.create_chat_model",
        lambda provider, settings, timeout: FakeModel(provider),
    )
    answer, provider, model = generate_with_groq("prompt", settings)

    assert answer == "Grounded answer"
    assert provider == "groq"
    assert model == settings.groq_model
    assert attempts == [("groq", "prompt")]

    with pytest.raises(ServiceUnavailableError):
        generate_with_groq("prompt", Settings())


def test_chat_is_scoped_grounded_and_idempotently_replayed(
    chat_environment, monkeypatch
):
    environment = chat_environment
    retrieval_calls = []
    provider_calls = []

    def fake_retrieve(query, user_id, document_ids, settings, **kwargs):
        retrieval_calls.append((user_id, list(document_ids), kwargs["candidate_k"]))
        return [
            _scored_chunk(
                environment.document_id,
                2,
                "Finding from the first source.",
                0.91,
                environment.user_id,
            ),
            _scored_chunk(
                environment.second_document_id,
                4,
                "Finding from the second source.",
                0.82,
                environment.user_id,
            ),
        ]

    def fake_generate(prompt, settings):
        provider_calls.append(prompt)
        return "Supported answer [1](citation-1) [9](citation-9)", "groq", settings.groq_model

    monkeypatch.setattr("app.services.qa.retrieve_chunks", fake_retrieve)
    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        fake_generate,
    )
    payload = _chat_payload(
        environment,
        key="m5-replay-key",
        document_ids=[
            environment.document_id,
            environment.second_document_id,
            environment.foreign_document_id,
        ],
    )

    response = environment.client.post("/api/v1/chat", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["conversationId"] == str(environment.conversation_id)
    assert body["message"]["evidence"] == "sufficient"
    assert len(body["message"]["citations"]) == 2
    assert body["message"]["citations"][0]["page"] == 2
    assert {
        citation["documentId"] for citation in body["message"]["citations"]
    } == {
        str(environment.document_id),
        str(environment.second_document_id),
    }
    assert "[1](citation-1)" in body["message"]["content"]
    assert "citation-9" not in body["message"]["content"]
    assert retrieval_calls == [
        (
            environment.user_id,
            [environment.document_id, environment.second_document_id],
            10,
        )
    ]

    replay = environment.client.post("/api/v1/chat", json=payload)
    assert replay.status_code == 200
    assert replay.json() == body
    assert len(retrieval_calls) == 1
    assert len(provider_calls) == 1

    mismatch = environment.client.post(
        "/api/v1/chat",
        json={**payload, "question": "A different question"},
    )
    assert mismatch.status_code == 409

    with environment.session_factory() as db:
        messages = list(
            db.scalars(
                select(Message).where(
                    Message.conversation_id == environment.conversation_id
                )
            )
        )
        assert [message.role for message in messages].count("user") == 1
        assert [message.role for message in messages].count("assistant") == 1
        user_message = next(message for message in messages if message.role == "user")
        assert user_message.content == "What is the finding?"
        assert user_message.claim_status == "completed"
        assert len(
            list(
                db.scalars(
                    select(Citation).where(
                        Citation.message_id
                        == next(
                            message.id
                            for message in messages
                            if message.role == "assistant"
                        )
                    )
                )
            )
        ) == 2


def test_completed_request_replays_after_document_becomes_unindexed(
    chat_environment, monkeypatch
):
    environment = chat_environment
    retrieval_calls, provider_calls = _mock_grounded_generation(
        monkeypatch,
        environment,
    )
    payload = _chat_payload(environment, key="m5-replay-unindexed")

    original = environment.client.post("/api/v1/chat", json=payload)
    assert original.status_code == 200

    with environment.session_factory() as db:
        document = db.get(Document, environment.document_id)
        document.status = "failed"
        db.commit()

    replay = environment.client.post("/api/v1/chat", json=payload)
    assert replay.status_code == 200
    assert replay.json() == original.json()
    assert len(retrieval_calls) == 1
    assert len(provider_calls) == 1


@pytest.mark.parametrize(
    ("document_attribute", "make_unavailable"),
    [
        ("foreign_document_id", False),
        ("second_document_id", True),
    ],
)
def test_payload_mismatch_precedes_foreign_or_unavailable_scope_validation(
    chat_environment,
    monkeypatch,
    document_attribute,
    make_unavailable,
):
    environment = chat_environment
    _mock_grounded_generation(monkeypatch, environment)
    payload = _chat_payload(environment, key="m5-payload-mismatch-scope")

    original = environment.client.post("/api/v1/chat", json=payload)
    assert original.status_code == 200

    changed_document_id = getattr(environment, document_attribute)
    if make_unavailable:
        with environment.session_factory() as db:
            document = db.get(Document, changed_document_id)
            document.status = "waiting"
            db.commit()

    mismatch = environment.client.post(
        "/api/v1/chat",
        json={
            **payload,
            "documentIds": [str(changed_document_id)],
        },
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"] == (
        "Idempotency key was already used with another request"
    )


@pytest.mark.parametrize(
    ("document_attribute", "make_unavailable"),
    [
        ("foreign_document_id", False),
        ("second_document_id", True),
    ],
)
def test_new_request_still_rejects_foreign_or_unavailable_documents(
    chat_environment,
    monkeypatch,
    document_attribute,
    make_unavailable,
):
    environment = chat_environment
    monkeypatch.setattr(
        "app.services.qa.retrieve_chunks",
        lambda *args, **kwargs: pytest.fail(
            "Invalid scope must fail before retrieval"
        ),
    )
    changed_document_id = getattr(environment, document_attribute)
    if make_unavailable:
        with environment.session_factory() as db:
            document = db.get(Document, changed_document_id)
            document.status = "waiting"
            db.commit()

    response = environment.client.post(
        "/api/v1/chat",
        json=_chat_payload(
            environment,
            key="m5-new-invalid-scope",
            document_ids=[changed_document_id],
        ),
    )
    assert response.status_code == 422


def test_chat_discards_chunks_outside_authorized_scope(
    chat_environment,
    monkeypatch,
):
    environment = chat_environment
    valid_chunk = _scored_chunk(
        environment.document_id,
        1,
        "Authorized passage.",
        0.99,
        environment.user_id,
    )
    unselected_chunk = _scored_chunk(
        environment.second_document_id,
        2,
        "Unselected same-user passage.",
        0.98,
        environment.user_id,
    )
    foreign_chunk = _scored_chunk(
        environment.foreign_document_id,
        3,
        "Foreign-user passage.",
        0.97,
        environment.other_user_id,
    )
    missing_owner_chunk = ScoredChunk(
        LCDocument(
            page_content="Missing owner passage.",
            metadata={"document_id": str(environment.document_id)},
        ),
        0.96,
    )
    invalid_document_chunk = ScoredChunk(
        LCDocument(
            page_content="Invalid document metadata passage.",
            metadata={
                "user_id": str(environment.user_id),
                "document_id": "not-a-document-id",
            },
        ),
        0.95,
    )
    provider_calls = []
    monkeypatch.setattr(
        "app.services.qa.retrieve_chunks",
        lambda *args, **kwargs: [
            valid_chunk,
            unselected_chunk,
            foreign_chunk,
            missing_owner_chunk,
            invalid_document_chunk,
        ],
    )

    def fake_generate(prompt, settings):
        provider_calls.append(prompt)
        return "Supported answer [1](citation-1)", "groq", settings.groq_model

    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        fake_generate,
    )

    response = environment.client.post(
        "/api/v1/chat",
        json=_chat_payload(environment, key="m5-chunk-defense"),
    )
    assert response.status_code == 200
    assert len(provider_calls) == 1
    assert "Authorized passage." in provider_calls[0]
    assert "Unselected same-user passage." not in provider_calls[0]
    assert "Foreign-user passage." not in provider_calls[0]
    assert "Missing owner passage." not in provider_calls[0]
    assert "Invalid document metadata passage." not in provider_calls[0]
    assert [
        citation["passage"] for citation in response.json()["message"]["citations"]
    ] == ["Authorized passage."]


def test_chat_insufficient_evidence_and_no_eligible_scope(
    chat_environment, monkeypatch
):
    environment = chat_environment
    provider_calls = []
    monkeypatch.setattr(
        "app.services.qa.retrieve_chunks",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        lambda *args, **kwargs: provider_calls.append(True),
    )

    response = environment.client.post(
        "/api/v1/chat",
        json=_chat_payload(environment, key="m5-empty-index"),
    )
    assert response.status_code == 200
    assert response.json()["message"]["evidence"] == "insufficient"
    assert response.json()["message"]["content"] == (
        "I don't know based on the provided document(s)."
    )
    assert response.json()["message"]["citations"] == []
    assert provider_calls == []

    no_eligible = environment.client.post(
        "/api/v1/chat",
        json=_chat_payload(
            environment,
            key="m5-foreign-only",
            document_ids=[environment.foreign_document_id],
        ),
    )
    assert no_eligible.status_code == 422


def test_chat_in_progress_claim_is_not_generated_twice(
    chat_environment, monkeypatch
):
    environment = chat_environment
    payload = _chat_payload(environment, key="m5-live-claim")
    parsed_request = ChatRequest.model_validate(payload)
    with environment.session_factory() as db:
        MessageRepository(db).claim_request(
            environment.user_id,
            environment.conversation_id,
            "m5-live-claim",
            _payload_hash(parsed_request),
            "existing-token",
            180,
            parsed_request.question,
        )
        db.commit()

    provider_calls = []
    monkeypatch.setattr(
        "app.services.qa.retrieve_chunks",
        lambda *args, **kwargs: pytest.fail("A fresh claim should not retrieve"),
    )
    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        lambda *args, **kwargs: provider_calls.append(True),
    )
    response = environment.client.post(
        "/api/v1/chat",
        json=payload,
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Chat request is already in progress"
    assert provider_calls == []


def test_postgres_concurrent_same_key_persists_one_response(
    chat_environment,
    monkeypatch,
):
    environment = chat_environment
    if not environment.is_postgres:
        pytest.skip("Concurrent idempotency integration test requires PostgreSQL")

    retrieval_started = threading.Event()
    release_retrieval = threading.Event()
    retrieval_calls = []
    provider_calls = []

    def fake_retrieve(query, user_id, document_ids, settings, **kwargs):
        retrieval_calls.append((user_id, list(document_ids)))
        retrieval_started.set()
        if not release_retrieval.wait(timeout=10):
            raise TimeoutError("Test did not release the active retrieval")
        return [
            _scored_chunk(
                environment.document_id,
                1,
                "Concurrent authorized passage.",
                0.91,
                environment.user_id,
            )
        ]

    def fake_generate(prompt, settings):
        provider_calls.append(prompt)
        return "Supported answer [1](citation-1)", "groq", settings.groq_model

    monkeypatch.setattr("app.services.qa.retrieve_chunks", fake_retrieve)
    monkeypatch.setattr(
        "app.services.qa.generate_with_configured_provider",
        fake_generate,
    )
    payload = _chat_payload(environment, key="m5-postgres-concurrent")

    with ThreadPoolExecutor(max_workers=1) as executor:
        first_request = executor.submit(
            environment.client.post,
            "/api/v1/chat",
            json=payload,
        )
        assert retrieval_started.wait(timeout=10)
        try:
            duplicate = environment.client.post("/api/v1/chat", json=payload)
        finally:
            release_retrieval.set()
        first_response = first_request.result(timeout=15)

    assert first_response.status_code == 200
    assert duplicate.status_code == 409
    assert retrieval_calls == [
        (environment.user_id, [environment.document_id])
    ]
    assert len(provider_calls) == 1

    with environment.session_factory() as db:
        messages = list(
            db.scalars(
                select(Message).where(
                    Message.conversation_id == environment.conversation_id
                )
            )
        )
        assert [message.role for message in messages].count("user") == 1
        assert [message.role for message in messages].count("assistant") == 1
        assistant = next(message for message in messages if message.role == "assistant")
        assert len(
            list(
                db.scalars(
                    select(Citation).where(Citation.message_id == assistant.id)
                )
            )
        ) == 1


def test_claim_takeover_is_fenced_and_heartbeat_renews(
    chat_environment,
):
    environment = chat_environment
    repository = MessageRepository
    with environment.session_factory() as db:
        claim, created = repository(db).claim_request(
            environment.user_id,
            environment.conversation_id,
            "m5-fenced",
            "fenced-payload",
            "original-token",
            0,
            "Question",
        )
        assert created
        db.commit()
        claim_id = claim.id

    with environment.session_factory() as db:
        taken_over, did_take_over = repository(db).claim_request(
            environment.user_id,
            environment.conversation_id,
            "m5-fenced",
            "fenced-payload",
            "new-token",
            60,
            "Question",
        )
        assert did_take_over
        assert taken_over.id == claim_id
        db.commit()

    heartbeat = _LeaseHeartbeat(
        environment.user_id,
        environment.conversation_id,
        "m5-fenced",
        "new-token",
        3,
    )
    heartbeat.start()
    time.sleep(1.1)
    heartbeat.stop()
    assert not heartbeat.lost.is_set()

    with environment.session_factory() as db:
        assert repository(db).complete_claim(
            environment.user_id,
            environment.conversation_id,
            "m5-fenced",
            "original-token",
            "Stale response",
            "partial",
            "groq",
            "openai/gpt-oss-120b",
        ) is None
        assistant = repository(db).complete_claim(
            environment.user_id,
            environment.conversation_id,
            "m5-fenced",
            "new-token",
            "Current response",
            "partial",
            "groq",
            "openai/gpt-oss-120b",
        )
        assert assistant is not None
        db.commit()

    with environment.session_factory() as db:
        claim = MessageRepository(db).get_by_idempotency_key(
            environment.conversation_id,
            "m5-fenced",
        )
        assert claim.claim_status == "completed"
        assistants = list(
            db.scalars(
                select(Message).where(
                    Message.conversation_id == environment.conversation_id,
                    Message.role == "assistant",
                )
            )
        )
        assert [message.content for message in assistants] == ["Current response"]
