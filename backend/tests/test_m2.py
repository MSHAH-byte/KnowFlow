import io
import pytest
from uuid import uuid4

from app.config import Settings, get_settings
from app.db.repositories import DocumentRepository
from app.services.storage import LocalStorage, get_storage_backend
from app.services.ingestion import IngestionService


def test_local_storage_save_get_delete(db_session):
    """Test LocalStorage save, get, and delete operations."""
    settings = get_settings()
    storage = LocalStorage(settings)
    user_id = uuid4()
    document_id = uuid4()

    # Save
    content = b"%PDF-1.4 test content"
    storage_key = storage.save(user_id, document_id, io.BytesIO(content))
    assert storage_key == f"users/{user_id}/documents/{document_id}.pdf"

    # Get
    retrieved = storage.get(storage_key)
    assert retrieved == content

    # Delete
    deleted = storage.delete(storage_key)
    assert deleted is True

    # Get after delete should fail
    with pytest.raises(FileNotFoundError):
        storage.get(storage_key)

    # Delete non-existent
    deleted = storage.delete("non/existent/key.pdf")
    assert deleted is False


def test_storage_backend_factory_returns_local(db_session):
    """Test get_storage_backend returns LocalStorage for local config."""
    settings = get_settings()
    backend = get_storage_backend(settings)
    assert isinstance(backend, LocalStorage)


def test_ingestion_validate_pdf(db_session):
    """Test PDF validation (M2 scope: validation only)."""
    settings = get_settings()
    ingestion = IngestionService(db_session, settings)

    # Valid PDF
    valid_pdf = b"%PDF-1.4 valid pdf content"
    is_valid, error = ingestion.validate_pdf(valid_pdf)
    assert is_valid is True
    assert error is None

    # Invalid - not PDF
    invalid_pdf = b"Not a PDF"
    is_valid, error = ingestion.validate_pdf(invalid_pdf)
    assert is_valid is False
    assert "valid pdf" in error.lower()

    # Invalid - too large
    large_pdf = b"%PDF-1.4" + b"x" * (settings.max_upload_bytes + 1)
    is_valid, error = ingestion.validate_pdf(large_pdf)
    assert is_valid is False
    assert "exceeds maximum size" in error


def test_ingestion_service_validate_only(db_session):
    """Test IngestionService initialization and validate_pdf (no embedding/Chroma)."""
    from app.db.repositories import UserRepository

    settings = get_settings()
    user_repo = UserRepository(db_session)
    user = user_repo.create("ingest_validate@test.com", "Ingest Validate User")

    ingestion = IngestionService(db_session, settings)

    # Valid PDF
    valid_pdf = b"%PDF-1.4 valid pdf content"
    is_valid, error = ingestion.validate_pdf(valid_pdf)
    assert is_valid is True
    assert error is None

    # Invalid - not PDF
    invalid_pdf = b"Not a PDF"
    is_valid, error = ingestion.validate_pdf(invalid_pdf)
    assert is_valid is False
    assert "valid pdf" in error.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
