from dataclasses import dataclass
from math import exp
from typing import Sequence
from uuid import UUID

from langchain_core.documents import Document as LCDocument

from app.config import Settings
from app.lifespan import get_model_state
from app.rag.pipeline import get_chroma_client


@dataclass(frozen=True)
class ScoredChunk:
    document: LCDocument
    relevance: float


def _get_reranker(settings: Settings):
    model_state = get_model_state()
    if model_state.reranker is None:
        from sentence_transformers import CrossEncoder

        model_state.reranker = CrossEncoder(
            settings.reranker_model_name,
            cache_folder=settings.hf_home,
        )
    return model_state.reranker


def _normalized_score(score: float) -> float:
    bounded_score = max(-60.0, min(60.0, score))
    return 1.0 / (1.0 + exp(-bounded_score))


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
    candidates = get_chroma_client(settings).similarity_search(
        query,
        k=candidate_k,
        filter=where,
    )
    if not candidates:
        return []

    scores = _get_reranker(settings).predict(
        [[query, document.page_content] for document in candidates]
    )
    if len(scores) != len(candidates):
        raise RuntimeError("Reranker returned a mismatched score count")

    ranked = sorted(
        zip(candidates, scores),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [
        ScoredChunk(document, _normalized_score(float(score)))
        for document, score in ranked[:result_k]
    ]
