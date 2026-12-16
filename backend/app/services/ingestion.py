import hashlib
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Document, Chunk
from app.db.repositories import DocumentRepository, ChunkRepository
from app.services.storage import get_storage_backend
from app.rag.pipeline import process_document_pipeline


class IngestionService:
    def __init__(self, db: Session, settings: Settings = None):
        self.db = db
        self.settings = settings or get_settings()
        self.storage = get_storage_backend(self.settings)
        self.doc_repo = DocumentRepository(db)
        self.chunk_repo = ChunkRepository(db)

    def process_document(
        self,
        user_id: UUID,
        document_id: UUID,
        pdf_bytes: bytes = None,
    ) -> Document:
        """Process a document through the full pipeline.

        Args:
            user_id: User ID
            document_id: Document ID
            pdf_bytes: Optional PDF bytes (if already read, to avoid double-read from storage)
        """
        doc = self.doc_repo.get_by_id(user_id, document_id)
        if not doc:
            raise ValueError("Document not found")

        # Update status to extracting
        doc = self.doc_repo.update_status(user_id, document_id, "extracting", 10)

        try:
            # Get PDF content from storage if not provided
            if pdf_bytes is None:
                pdf_bytes = self.storage.get(doc.storage_key)

            # Compute SHA256 for deduplication
            sha256 = hashlib.sha256(pdf_bytes).hexdigest()
            doc.sha256 = sha256
            self.doc_repo.db.flush()

            # Update status to chunking
            doc = self.doc_repo.update_status(user_id, document_id, "chunking", 25)

            # Process through pipeline
            result = process_document_pipeline(
                pdf_bytes=pdf_bytes,
                document_id=str(document_id),
                user_id=str(user_id),
                settings=self.settings,
                content_sha256=sha256,
            )

            # Update status to embedding
            doc = self.doc_repo.update_status(user_id, document_id, "embedding", 50)

            # Create chunk records
            chunks = []
            for i, chunk_data in enumerate(result["chunks"]):
                chunk = Chunk(
                    id=chunk_data["id"],
                    user_id=user_id,
                    document_id=document_id,
                    page_number=chunk_data["page"],
                    chunk_index_on_page=chunk_data["chunk_index_on_page"],
                    chunk_index_global=chunk_data["chunk_index_global"],
                    text=chunk_data["text"],
                )
                chunks.append(chunk)

            self.chunk_repo.create_batch(chunks)

            # Update status to indexing
            doc = self.doc_repo.update_status(user_id, document_id, "indexing", 75)

            # Index in Chroma (handled by pipeline)
            # Pipeline already indexes in Chroma

            # Finalize
            doc = self.doc_repo.update_indexed(
                user_id=user_id,
                document_id=document_id,
                page_count=result["page_count"],
                chunk_count=result["chunk_count"],
                summary=result.get("summary", ""),
            )

            return doc

        except Exception as e:
            # Mark as failed
            self.doc_repo.update_status(user_id, document_id, "failed", 0, str(e))
            raise

    def validate_pdf(self, content: bytes) -> tuple[bool, Optional[str]]:
        """Validate PDF content."""
        if len(content) > self.settings.max_upload_bytes:
            return False, f"File exceeds maximum size of {self.settings.max_upload_mb}MB"

        if not content.startswith(b"%PDF"):
            return False, "File is not a valid PDF"

        return True, None
