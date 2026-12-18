import io
import logging
import sys
from types import SimpleNamespace
import asyncio
import pytest
from unittest.mock import patch, MagicMock
from uuid import uuid4

from app.config import (
    GEMINI_CHROMA_COLLECTION,
    GEMINI_EMBEDDING_MODEL,
    Settings,
    get_settings,
)
from app.db.repositories import DocumentRepository, ChunkRepository, UserRepository
from app.services.storage import LocalStorage
from app.services.ingestion import IngestionService
from app.rag.pipeline import process_document_pipeline, delete_document_chunks, get_embeddings, get_chroma_client
from app.lifespan import get_model_state
from langchain_core.documents import Document as LCDocument


# Mock embeddings for all M3 tests
class MockEmbeddings:
    def embed_documents(self, texts):
        return [[0.1] * 384 for _ in texts]

    def embed_query(self, text):
        return [0.1] * 384


class MockChromaClient:
    def __init__(self):
        self.stored_docs = {}

    def add_documents(self, documents, ids=None):
        for i, doc in enumerate(documents):
            doc_id = ids[i] if ids else f"doc_{i}"
            self.stored_docs[doc_id] = {
                "content": doc.page_content,
                "metadata": doc.metadata
            }

    def _match_where(self, metadata, where):
        """Check if metadata matches where clause."""
        if where is None:
            return True

        for key, value in where.items():
            if key == "$and":
                # Handle $and operator
                for condition in value:
                    if not self._match_where(metadata, condition):
                        return False
                return True
            elif key == "$or":
                # Handle $or operator
                for condition in value:
                    if self._match_where(metadata, condition):
                        return True
                return False
            else:
                # Simple equality check
                if metadata.get(key) != value:
                    return False
        return True

    def get(self, where=None):
        filtered_ids = []
        filtered_metas = []
        for doc_id, data in self.stored_docs.items():
            if self._match_where(data["metadata"], where):
                filtered_ids.append(doc_id)
                filtered_metas.append(data["metadata"])
        return {"ids": filtered_ids, "metadatas": filtered_metas}

    def delete(self, ids):
        for doc_id in ids:
            if doc_id in self.stored_docs:
                del self.stored_docs[doc_id]


def create_mock_pdf_docs():
    """Create mock PDF documents for testing."""
    return [
        LCDocument(page_content="Page 1 content: " + "Hello World " * 50, metadata={"page": 0}),
        LCDocument(page_content="Page 2 content: " + "More text " * 50, metadata={"page": 1}),
    ]


@pytest.fixture(autouse=True)
def mock_embeddings_and_chroma():
    """Mock embeddings and Chroma for all M3 tests."""
    model_state = get_model_state()
    model_state.embeddings = MockEmbeddings()
    model_state.chroma_client = MockChromaClient()
    yield
    model_state.embeddings = None
    model_state.chroma_client = None


@pytest.fixture
def mock_pdf_loader():
    """Mock PyPDFLoader to return test documents."""
    with patch('app.rag.pipeline.PyPDFLoader') as mock_loader:
        mock_instance = MagicMock()
        mock_instance.load.return_value = create_mock_pdf_docs()
        mock_loader.return_value = mock_instance
        yield mock_loader


def test_get_embeddings_uses_cached(db_session):
    """Test get_embeddings returns cached model from lifespan."""
    settings = get_settings()
    embeddings = get_embeddings(settings)
    assert embeddings is not None
    # Should be the mocked embeddings
    assert hasattr(embeddings, 'embed_documents')


def test_create_embedding_model_uses_gemini_model_and_configured_key(monkeypatch):
    from app.rag.embeddings import create_embedding_model

    calls = {}

    class FakeGeminiEmbeddings:
        def __init__(self, **kwargs):
            calls.update(kwargs)

    monkeypatch.setitem(
        sys.modules,
        "langchain_google_genai",
        SimpleNamespace(GoogleGenerativeAIEmbeddings=FakeGeminiEmbeddings),
    )
    settings = Settings(_env_file=None, google_api_key="google-test-key")

    model = create_embedding_model(settings)

    assert isinstance(model, FakeGeminiEmbeddings)
    assert calls == {
        "model": GEMINI_EMBEDDING_MODEL,
        "api_key": "google-test-key",
    }


def test_create_embedding_model_requires_api_key():
    from app.rag.embeddings import create_embedding_model

    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        create_embedding_model(Settings(_env_file=None))


def test_get_chroma_client_uses_cached(db_session):
    """Test get_chroma_client returns cached client from lifespan."""
    settings = get_settings()
    chroma = get_chroma_client(settings)
    assert chroma is not None
    assert hasattr(chroma, 'add_documents')


def test_get_chroma_client_uses_separate_gemini_collection(monkeypatch):
    import app.rag.pipeline as pipeline

    calls = {}

    class FakeChroma:
        def __init__(self, **kwargs):
            calls.update(kwargs)

    monkeypatch.setitem(
        sys.modules,
        "langchain_chroma",
        SimpleNamespace(Chroma=FakeChroma),
    )
    monkeypatch.setattr(get_model_state(), "chroma_client", None)
    monkeypatch.setattr(get_model_state(), "embeddings", MockEmbeddings())

    client = pipeline.get_chroma_client(Settings())

    assert isinstance(client, FakeChroma)
    assert calls["collection_name"] == GEMINI_CHROMA_COLLECTION
    assert calls["collection_metadata"] == {"hnsw:space": "cosine"}


def test_lifespan_loads_gemini_collection_without_local_models(monkeypatch):
    import importlib
    from fastapi import FastAPI

    lifespan_module = importlib.import_module("app.lifespan")
    settings = Settings(_env_file=None, google_api_key="google-test-key")
    embeddings = object()
    chroma_calls = {}

    class FakeChroma:
        def __init__(self, **kwargs):
            chroma_calls.update(kwargs)

    state = get_model_state()
    state.embeddings = None
    state.chroma_client = None
    state.loaded = False
    monkeypatch.setattr(lifespan_module, "get_settings", lambda: settings)
    monkeypatch.setattr(lifespan_module, "ensure_data_dirs", lambda settings: None)
    monkeypatch.setattr(
        lifespan_module,
        "create_embedding_model",
        lambda settings: embeddings,
    )
    monkeypatch.setitem(
        sys.modules,
        "langchain_chroma",
        SimpleNamespace(Chroma=FakeChroma),
    )

    async def verify_lifespan():
        async with lifespan_module.lifespan(FastAPI()):
            assert state.loaded
            assert state.embeddings is embeddings
            assert not hasattr(state, "reranker")
            assert chroma_calls["collection_name"] == GEMINI_CHROMA_COLLECTION
            assert chroma_calls["collection_metadata"] == {"hnsw:space": "cosine"}

    asyncio.run(verify_lifespan())
    assert not state.loaded
    assert state.embeddings is None


def test_process_document_pipeline_mocked(db_session, mock_pdf_loader):
    """Test document processing pipeline with mocked embeddings and PyPDFLoader."""
    settings = get_settings()
    user_id = str(uuid4())
    document_id = str(uuid4())

    # Create a simple PDF content (not actually used due to mock)
    pdf_content = b"%PDF-1.4 dummy content"

    result = process_document_pipeline(
        pdf_bytes=pdf_content,
        document_id=document_id,
        user_id=user_id,
        settings=settings,
    )

    assert "page_count" in result
    assert "chunk_count" in result
    assert "chunks" in result
    assert "summary" in result
    assert "sha256" in result
    assert result["page_count"] == 2  # From mock
    assert result["chunk_count"] >= 1
    assert len(result["chunks"]) == result["chunk_count"]

    # Verify chunk structure
    for chunk in result["chunks"]:
        assert "id" in chunk
        assert "user_id" in chunk
        assert "document_id" in chunk
        assert "page" in chunk
        assert "chunk_index_on_page" in chunk
        assert "chunk_index_global" in chunk
        assert "text" in chunk
        assert chunk["user_id"] == user_id
        assert chunk["document_id"] == document_id


def test_process_document_pipeline_rejects_empty_text(db_session, mock_pdf_loader):
    settings = get_settings()
    mock_pdf_loader.return_value.load.return_value = [
        LCDocument(page_content=" \n\t ", metadata={"page": 0}),
    ]

    with pytest.raises(ValueError, match="no extractable text"):
        process_document_pipeline(
            pdf_bytes=b"%PDF-1.4 dummy content",
            document_id=str(uuid4()),
            user_id=str(uuid4()),
            settings=settings,
        )


def test_process_document_pipeline_user_isolation(db_session, mock_pdf_loader):
    """Test that chunks are isolated by user_id in Chroma metadata."""
    settings = get_settings()
    user_id_1 = str(uuid4())
    user_id_2 = str(uuid4())
    document_id_1 = str(uuid4())
    document_id_2 = str(uuid4())

    pdf_content = b"%PDF-1.4 dummy content"

    # Process for user 1
    process_document_pipeline(
        pdf_bytes=pdf_content,
        document_id=document_id_1,
        user_id=user_id_1,
        settings=settings,
    )

    # Process for user 2
    process_document_pipeline(
        pdf_bytes=pdf_content,
        document_id=document_id_2,
        user_id=user_id_2,
        settings=settings,
    )

    # Verify isolation in Chroma
    chroma = get_chroma_client(settings)

    user1_results = chroma.get(where={"user_id": user_id_1})
    user2_results = chroma.get(where={"user_id": user_id_2})

    assert len(user1_results.get("ids", [])) >= 1
    assert len(user2_results.get("ids", [])) >= 1

    # Verify user1 only sees user1 data
    for meta in user1_results.get("metadatas", []):
        assert meta["user_id"] == user_id_1

    # Verify user2 only sees user2 data
    for meta in user2_results.get("metadatas", []):
        assert meta["user_id"] == user_id_2


def test_delete_document_chunks_isolation(db_session, mock_pdf_loader):
    """Test delete_document_chunks only deletes for specific user/document."""
    settings = get_settings()
    user_id_1 = str(uuid4())
    user_id_2 = str(uuid4())
    document_id_1 = str(uuid4())
    document_id_2 = str(uuid4())

    pdf_content = b"%PDF-1.4 dummy content"

    # Process for both users
    process_document_pipeline(
        pdf_bytes=pdf_content,
        document_id=document_id_1,
        user_id=user_id_1,
        settings=settings,
    )
    process_document_pipeline(
        pdf_bytes=pdf_content,
        document_id=document_id_2,
        user_id=user_id_2,
        settings=settings,
    )

    # Delete only user 1's chunks
    deleted = delete_document_chunks(user_id_1, document_id_1, settings)
    assert deleted >= 1

    # User 1's chunks should be gone
    user1_results = get_chroma_client(settings).get(where={"user_id": user_id_1, "document_id": document_id_1})
    assert len(user1_results.get("ids", [])) == 0

    # User 2's chunks should remain
    user2_results = get_chroma_client(settings).get(where={"user_id": user_id_2, "document_id": document_id_2})
    assert len(user2_results.get("ids", [])) >= 1


def test_ingestion_service_full_workflow_mocked(db_session, mock_pdf_loader):
    """Test full ingestion service workflow with mocked embeddings and PyPDFLoader."""
    settings = get_settings()
    user_repo = UserRepository(db_session)
    user = user_repo.create("ingest_mocked@test.com", "Ingest Mocked User")

    doc_repo = DocumentRepository(db_session)
    storage = LocalStorage(settings)

    # Create document record
    doc = doc_repo.create(
        user_id=user.id,
        name="test.pdf",
        size_bytes=100,
        storage_provider="local",
        storage_key="",
    )

    # Store PDF content
    pdf_content = b"%PDF-1.4 dummy content"

    import io
    storage_key = storage.save(user.id, doc.id, io.BytesIO(pdf_content))
    doc.storage_key = storage_key
    doc_repo.db.flush()

    # Process document
    ingestion = IngestionService(db_session, settings)
    processed_doc = ingestion.process_document(user.id, doc.id, pdf_bytes=pdf_content)

    assert processed_doc.status == "indexed"
    assert processed_doc.page_count >= 1
    assert processed_doc.chunk_count >= 1
    assert processed_doc.sha256 is not None
    assert processed_doc.summary != ""

    # Verify chunks were created in DB
    chunk_repo = ChunkRepository(db_session)
    chunks = chunk_repo.get_by_document(user.id, doc.id)
    assert len(chunks) == processed_doc.chunk_count

    # Verify chunks have correct user isolation
    for chunk in chunks:
        assert chunk.user_id == user.id
        assert chunk.document_id == doc.id


def test_ingestion_service_failure_handling(db_session):
    """Test ingestion service handles failures gracefully."""
    from app.db.repositories import UserRepository

    settings = get_settings()
    user_repo = UserRepository(db_session)
    user = user_repo.create("ingest_fail_mocked@test.com", "Ingest Fail Mocked User")

    doc_repo = DocumentRepository(db_session)

    # Create document with invalid storage key
    doc = doc_repo.create(
        user_id=user.id,
        name="test.pdf",
        size_bytes=100,
        storage_provider="local",
        storage_key="users/nonexistent/doc.pdf",
    )

    ingestion = IngestionService(db_session, settings)

    # Process should fail and mark document as failed
    with pytest.raises(FileNotFoundError):
        ingestion.process_document(user.id, doc.id)

    # Verify document status is failed
    failed_doc = doc_repo.get_by_id(user.id, doc.id)
    assert failed_doc.status == "failed"
    assert failed_doc.error is not None


def test_ingestion_service_retry_mocked(db_session, mock_pdf_loader):
    """Test document retry functionality with mocked embeddings and PyPDFLoader."""
    from app.db.repositories import UserRepository
    from app.rag.pipeline import delete_document_chunks

    settings = get_settings()
    user_repo = UserRepository(db_session)
    user = user_repo.create("ingest_retry_mocked@test.com", "Ingest Retry Mocked User")

    doc_repo = DocumentRepository(db_session)
    storage = LocalStorage(settings)

    # Create document
    doc = doc_repo.create(
        user_id=user.id,
        name="test.pdf",
        size_bytes=100,
        storage_provider="local",
        storage_key="",
    )

    # Store valid PDF
    pdf_content = b"%PDF-1.4 dummy content"

    import io
    storage_key = storage.save(user.id, doc.id, io.BytesIO(pdf_content))
    doc.storage_key = storage_key
    doc_repo.db.flush()

    # Process successfully first time
    ingestion = IngestionService(db_session, settings)
    doc = ingestion.process_document(user.id, doc.id, pdf_bytes=pdf_content)
    assert doc.status == "indexed"
    original_chunk_count = doc.chunk_count

    # Delete chunks from Chroma (simulate corruption)
    delete_document_chunks(str(user.id), str(doc.id), settings)

    # Also delete from database
    chunk_repo = ChunkRepository(db_session)
    chunk_repo.delete_by_document(user.id, doc.id)

    # Reset status
    doc_repo.update_status(user.id, doc.id, "waiting", 0)

    # Retry
    doc = ingestion.process_document(user.id, doc.id, pdf_bytes=pdf_content)
    assert doc.status == "indexed"
    assert doc.chunk_count == original_chunk_count


def test_document_upload_api_mocked(db_session, mock_pdf_loader):
    """Test document upload API endpoint with mocked embeddings and PyPDFLoader."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    # Create a simple PDF
    pdf_content = b"%PDF-1.4 dummy content"

    files = {"file": ("test.pdf", io.BytesIO(pdf_content), "application/pdf")}
    response = client.post("/api/v1/documents/upload", files=files)

    assert response.status_code == 200
    data = response.json()
    assert "document" in data
    assert data["document"]["name"] == "test.pdf"
    assert data["document"]["status"] == "indexed"
    assert data["simulated"] is False
    assert data["document"]["chunk_count"] >= 1


def test_document_upload_empty_text_returns_failed_result_and_logs(
    db_session, mock_pdf_loader, caplog
):
    from fastapi.testclient import TestClient
    from app.main import app

    mock_pdf_loader.return_value.load.return_value = []
    caplog.set_level(logging.ERROR, logger="app.api.documents")

    response = TestClient(app).post(
        "/api/v1/documents/upload",
        files={"file": ("scanned.pdf", io.BytesIO(b"%PDF-1.4 dummy"), "application/pdf")},
    )

    assert response.status_code == 200
    document = response.json()["document"]
    assert document["status"] == "failed"
    assert document["error"] == "PDF contains no extractable text"
    assert "Document ingestion failed during upload" in caplog.text


def test_document_upload_enforces_limit_while_reading_and_returns_413(
    db_session, monkeypatch
):
    from fastapi.testclient import TestClient
    from app.main import app

    settings = Settings(max_upload_mb=1)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    content = b"%PDF-1.4" + b"x" * settings.max_upload_bytes

    response = TestClient(app).post(
        "/api/v1/documents/upload",
        files={"file": ("large.pdf", io.BytesIO(content), "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "File exceeds maximum size of 1MB"


def test_read_upload_with_limit_stops_after_limit_plus_one_byte():
    import asyncio
    from fastapi import HTTPException
    from app.api.documents import _read_upload_with_limit

    class TrackedUpload:
        def __init__(self):
            self.remaining = 11
            self.requested_sizes = []

        async def read(self, size):
            self.requested_sizes.append(size)
            chunk_size = min(size, self.remaining)
            self.remaining -= chunk_size
            return b"x" * chunk_size

    settings = Settings(max_upload_mb=0)
    upload = TrackedUpload()

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(_read_upload_with_limit(upload, settings))

    assert exc_info.value.status_code == 413
    assert sum(upload.requested_sizes) == 1
    assert upload.remaining == 10


def test_retry_empty_text_returns_failed_result_and_logs(
    db_session, mock_pdf_loader, caplog
):
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    upload_response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("retry.pdf", io.BytesIO(b"%PDF-1.4 dummy"), "application/pdf")},
    )
    assert upload_response.status_code == 200
    document_id = upload_response.json()["document"]["id"]

    mock_pdf_loader.return_value.load.return_value = []
    caplog.set_level(logging.ERROR, logger="app.api.documents")
    response = client.post(f"/api/v1/documents/{document_id}/retry")

    assert response.status_code == 200
    document = response.json()["document"]
    assert document["status"] == "failed"
    assert document["error"] == "PDF contains no extractable text"
    assert "Document ingestion failed during retry" in caplog.text


def test_document_delete_api_mocked(db_session, mock_pdf_loader):
    """Test document delete API endpoint with mocked embeddings and PyPDFLoader."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    # First upload a document
    pdf_content = b"%PDF-1.4 dummy content"

    files = {"file": ("test.pdf", io.BytesIO(pdf_content), "application/pdf")}
    response = client.post("/api/v1/documents/upload", files=files)
    assert response.status_code == 200
    doc_id = response.json()["document"]["id"]

    # Verify document exists
    response = client.get(f"/api/v1/documents/{doc_id}")
    assert response.status_code == 200

    # Delete document
    response = client.delete(f"/api/v1/documents/{doc_id}")
    assert response.status_code == 204

    # Verify document is gone
    response = client.get(f"/api/v1/documents/{doc_id}")
    assert response.status_code == 404


def test_document_list_api_mocked(db_session):
    """Test document list API endpoint."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    response = client.get("/api/v1/documents")
    assert response.status_code == 200
    docs = response.json()
    assert isinstance(docs, list)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
