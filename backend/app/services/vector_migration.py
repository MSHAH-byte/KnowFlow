import hashlib
from dataclasses import dataclass, field

from botocore.exceptions import ClientError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Document
from app.rag.pipeline import process_document_pipeline
from app.services.storage import get_storage_backend


@dataclass
class ReindexReport:
    indexed_documents: int = 0
    available_originals: int = 0
    reindexed_documents: int = 0
    unavailable_documents: list[dict[str, str]] = field(default_factory=list)


def reindex_indexed_documents(
    db: Session,
    settings: Settings,
    execute: bool = False,
) -> ReindexReport:
    documents = db.scalars(
        select(Document)
        .where(Document.status == "indexed")
        .order_by(Document.name, Document.id)
    ).all()
    storage = get_storage_backend(settings)
    report = ReindexReport(indexed_documents=len(documents))

    for document in documents:
        try:
            pdf_bytes = storage.get(document.storage_key)
        except FileNotFoundError:
            report.unavailable_documents.append(
                {"id": str(document.id), "name": document.name}
            )
            continue
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code not in {"404", "NoSuchKey", "NotFound"}:
                raise
            report.unavailable_documents.append(
                {"id": str(document.id), "name": document.name}
            )
            continue

        report.available_originals += 1
        if execute:
            process_document_pipeline(
                pdf_bytes=pdf_bytes,
                document_id=str(document.id),
                user_id=str(document.user_id),
                settings=settings,
                content_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
            )
            report.reindexed_documents += 1

    return report
