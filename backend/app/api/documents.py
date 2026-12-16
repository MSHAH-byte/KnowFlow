import logging

from fastapi import APIRouter, Depends, File, HTTPException, status, UploadFile
from uuid import UUID

from app.config import Settings, get_settings
from app.deps import get_current_user_id, require_production_auth, get_db_session
from app.schemas import KnowFlowDocument, UploadResult
from app.db.repositories import DocumentRepository
from app.services.storage import get_storage_backend
from app.services.ingestion import IngestionService


router = APIRouter(tags=["documents"])
logger = logging.getLogger(__name__)


async def _read_upload_with_limit(file: UploadFile, settings: Settings) -> bytes:
    content = bytearray()
    while len(content) <= settings.max_upload_bytes:
        remaining = settings.max_upload_bytes + 1 - len(content)
        chunk = await file.read(min(64 * 1024, remaining))
        if not chunk:
            break
        content.extend(chunk)

    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_mb}MB",
        )
    return bytes(content)


@router.get("/documents", response_model=list[KnowFlowDocument])
async def list_documents(
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db = Depends(get_db_session),
):
    repo = DocumentRepository(db)
    docs = repo.list_by_user(user_id)
    return [
        KnowFlowDocument(
            id=str(doc.id),
            name=doc.name,
            size=doc.size_bytes,
            uploaded_at=doc.created_at,
            pages=doc.page_count,
            chunk_count=doc.chunk_count,
            status=doc.status,
            progress=doc.progress,
            summary=doc.summary,
            color=doc.color,
            error=doc.error,
        )
        for doc in docs
    ]


@router.get("/documents/{document_id}", response_model=KnowFlowDocument)
async def get_document(
    document_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db = Depends(get_db_session),
):
    repo = DocumentRepository(db)
    try:
        doc_id = UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document ID format")

    doc = repo.get_by_id(user_id, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    return KnowFlowDocument(
        id=str(doc.id),
        name=doc.name,
        size=doc.size_bytes,
        uploaded_at=doc.created_at,
        pages=doc.page_count,
        chunk_count=doc.chunk_count,
        status=doc.status,
        progress=doc.progress,
        summary=doc.summary,
        color=doc.color,
        error=doc.error,
    )


@router.post("/documents/upload", response_model=UploadResult)
async def upload_document(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db = Depends(get_db_session),
):
    # Validate file
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    content = await _read_upload_with_limit(file, settings)

    # Validate PDF
    ingestion_service = IngestionService(db, settings)
    is_valid, error = ingestion_service.validate_pdf(content)
    if not is_valid:
        raise HTTPException(status_code=400, detail=error)

    # Create document record
    doc_repo = DocumentRepository(db)
    storage = get_storage_backend(settings)

    doc = doc_repo.create(
        user_id=user_id,
        name=file.filename,
        size_bytes=len(content),
        storage_provider=settings.storage_backend,
        storage_key="",  # Will be set after storage
    )

    # Store PDF
    import io
    storage_key = storage.save(user_id, doc.id, io.BytesIO(content))
    doc.storage_key = storage_key
    doc_repo.db.flush()

    # Update status to uploading
    doc_repo.update_status(user_id, doc.id, "uploading", 5)

    try:
        # Process document synchronously (pass bytes to avoid double-read)
        doc = ingestion_service.process_document(user_id, doc.id, pdf_bytes=content)
    except Exception:
        logger.exception(
            "Document ingestion failed during upload: user_id=%s document_id=%s",
            user_id,
            doc.id,
        )

    # Return result
    return UploadResult(
        document=KnowFlowDocument(
            id=str(doc.id),
            name=doc.name,
            size=doc.size_bytes,
            uploaded_at=doc.created_at,
            pages=doc.page_count,
            chunk_count=doc.chunk_count,
            status=doc.status,
            progress=doc.progress,
            summary=doc.summary,
            color=doc.color,
            error=doc.error,
        ),
        simulated=False,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db = Depends(get_db_session),
):
    repo = DocumentRepository(db)
    try:
        doc_id = UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document ID format")

    doc = repo.get_by_id(user_id, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Delete from Chroma
    from app.rag.pipeline import delete_document_chunks
    delete_document_chunks(str(user_id), str(doc_id), settings)

    # Delete from storage
    storage = get_storage_backend(settings)
    if doc.storage_key:
        storage.delete(doc.storage_key)

    # Delete from database (CASCADE will handle chunks)
    repo.delete(user_id, doc_id)


@router.post("/documents/{document_id}/retry", response_model=UploadResult)
async def retry_document(
    document_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db = Depends(get_db_session),
):
    repo = DocumentRepository(db)
    try:
        doc_id = UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document ID format")

    doc = repo.get_by_id(user_id, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Delete existing chunks from Chroma
    from app.rag.pipeline import delete_document_chunks
    delete_document_chunks(str(user_id), str(doc_id), settings)

    # Delete existing chunks from database
    from app.db.repositories import ChunkRepository
    chunk_repo = ChunkRepository(db)
    chunk_repo.delete_by_document(user_id, doc_id)

    # Reset status and reprocess
    repo.update_status(user_id, doc_id, "waiting", 0)

    # Get PDF from storage for retry
    storage = get_storage_backend(settings)
    pdf_bytes = storage.get(doc.storage_key)

    ingestion_service = IngestionService(db, settings)
    try:
        doc = ingestion_service.process_document(user_id, doc_id, pdf_bytes=pdf_bytes)
    except Exception:
        logger.exception(
            "Document ingestion failed during retry: user_id=%s document_id=%s",
            user_id,
            doc.id,
        )

    return UploadResult(
        document=KnowFlowDocument(
            id=str(doc.id),
            name=doc.name,
            size=doc.size_bytes,
            uploaded_at=doc.created_at,
            pages=doc.page_count,
            chunk_count=doc.chunk_count,
            status=doc.status,
            progress=doc.progress,
            summary=doc.summary,
            color=doc.color,
            error=doc.error,
        ),
        simulated=False,
    )

