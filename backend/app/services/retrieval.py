from dataclasses import dataclass
from typing import Sequence
from uuid import UUID

from langchain_core.documents import Document as LCDocument

from app.config import Settings
from app.rag.pipeline import get_chroma_client


@dataclass(frozen=True)
class ScoredChunk:
    document: LCDocument
    relevance: float


def retrieve_chunks(
    query: str,
    user_id: UUID,
    document_ids: Sequence[UUID],
    settings: Settings,
    candidate_k: int = 10,
    result_k: int = 5,
) -> list[ScoredChunk]:
    scoped_ids = sorted({str(document_id) for document_id in document_ids})
    if not scoped_ids:
        raise ValueError("Retrieval requires at least one document ID")
    if candidate_k < 1 or result_k < 1:
        raise ValueError("Retrieval limits must be positive")

    where = {
        "$and": [
            {"user_id": str(user_id)},
            {"document_id": {"$in": scoped_ids}},
        ]
    }
    candidates = get_chroma_client(settings).similarity_search_with_relevance_scores(
        query,
        k=candidate_k,
        filter=where,
    )
    if not candidates:
        return []

    ranked = sorted(candidates, key=lambda item: float(item[1]), reverse=True)
    return [
        ScoredChunk(document, max(0.0, min(1.0, float(score))))
        for document, score in ranked[:result_k]
    ]
