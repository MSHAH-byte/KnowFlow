import hashlib
import json
import logging
import re
import threading
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Citation, Message
from app.db.repositories import (
    CitationRepository,
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
    WorkspaceSettingsRepository,
)
from app.exceptions import ConflictError, NotFoundError, ServiceUnavailableError, UnprocessableError
from app.rag.llm import generate_with_configured_provider
from app.schemas import ChatRequest, ChatResponse, Citation as CitationSchema, Message as MessageSchema
from app.services.retrieval import ScoredChunk, retrieve_chunks


logger = logging.getLogger(__name__)
_NO_EVIDENCE_ANSWER = "I don't know based on the provided document(s)."
_CITATION_PATTERN = re.compile(r"\[([^\]]+)\]\(citation-(\d+)\)")


class _LeaseHeartbeat:
    def __init__(
        self,
        user_id: UUID,
        conversation_id: UUID,
        idempotency_key: str,
        claim_token: str,
        lease_seconds: int,
    ):
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.idempotency_key = idempotency_key
        self.claim_token = claim_token
        self.lease_seconds = lease_seconds
        self.interval = max(0.1, lease_seconds / 3)
        self.lost = threading.Event()
        self.stop_event = threading.Event()
        self.error: Exception | None = None
        self.thread = threading.Thread(target=self._renew_loop, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=2)

    def _renew_loop(self) -> None:
        from app.db.session import get_session_factory

        while not self.stop_event.wait(self.interval):
            db = get_session_factory()()
            try:
                renewed = MessageRepository(db).renew_claim(
                    self.conversation_id,
                    self.idempotency_key,
                    self.claim_token,
                    self.lease_seconds,
                )
                db.commit()
                if not renewed:
                    self.lost.set()
                    return
            except Exception as exc:
                db.rollback()
                self.error = exc
                self.lost.set()
                logger.exception("Failed to renew chat idempotency lease")
                return
            finally:
                db.close()


def _resolve_document_scope(
    db: Session,
    user_id: UUID,
    request: ChatRequest,
) -> list[UUID]:
    indexed_documents = [
        document
        for document in DocumentRepository(db).list_by_user(user_id)
        if document.status == "indexed"
    ]
    indexed_ids = {document.id for document in indexed_documents}
    if request.scope_mode == "all":
        scope_ids = sorted(indexed_ids, key=str)
    else:
        scope_ids = [
            document_id
            for document_id in request.document_ids
            if document_id in indexed_ids
        ]
    if not scope_ids:
        raise UnprocessableError("No indexed documents are available in this scope")
    if request.scope_mode == "single" and len(scope_ids) != 1:
        raise UnprocessableError("Single scope requires one indexed document")
    return scope_ids


def _payload_hash(request: ChatRequest) -> str:
    canonical = json.dumps(
        {
            "question": request.question,
            "documentIds": sorted(str(document_id) for document_id in request.document_ids),
            "scopeMode": request.scope_mode,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _prompt_for_chunks(question: str, chunks: list[ScoredChunk]) -> str:
    context = "\n\n".join(
        (
            f"[{index}] Document {chunk.document.metadata.get('document_id', '')}, "
            f"page {chunk.document.metadata.get('page', '')}:\n"
            f"{chunk.document.page_content}"
        )
        for index, chunk in enumerate(chunks, start=1)
    )
    return (
        "Answer the question using only the provided document passages. "
        "If the answer is not supported, say: "
        '"I don\'t know based on the provided document(s)." '
        "Support factual claims with citations using the exact format "
        "[1](citation-1), where the number matches a passage below. "
        "Do not invent citations.\n\n"
        f"Passages:\n{context}\n\nQuestion:\n{question}\n\nAnswer:"
    )


def _validate_citation_markers(answer: str, citation_count: int) -> str:
    def replace_match(match: re.Match[str]) -> str:
        index = int(match.group(2))
        if 1 <= index <= citation_count:
            return match.group(0)
        return match.group(1)

    return _CITATION_PATTERN.sub(replace_match, answer)


def _message_response(db: Session, user_id: UUID, message: Message) -> MessageSchema:
    citations = [
        CitationSchema(
            id=str(citation.id),
            document_id=(
                str(citation.document_id) if citation.document_id else None
            ),
            page=citation.page,
            chunk_id=citation.chunk_id,
            passage=citation.passage,
            relevance=citation.relevance,
        )
        for citation in CitationRepository(db).get_by_message(
            user_id,
            message.id,
        )
    ]
    return MessageSchema(
        id=str(message.id),
        role=message.role,
        content=message.content,
        created_at=message.created_at,
        citations=citations,
        evidence=message.evidence,
        feedback=message.feedback,
        idempotency_key=message.idempotency_key,
    )


def _completed_response(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    assistant_message: Message,
) -> ChatResponse:
    return ChatResponse(
        message=_message_response(db, user_id, assistant_message),
        conversation_id=str(conversation_id),
    )


def _resolve_existing_claim(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    idempotency_key: str,
    payload_hash: str,
) -> ChatResponse | None:
    claim = MessageRepository(db).get_by_idempotency_key(
        conversation_id,
        idempotency_key,
    )
    if not claim:
        return None

    db.refresh(claim)
    if claim.payload_hash != payload_hash:
        raise ConflictError("Idempotency key was already used with another request")

    if claim.claim_status == "completed":
        if claim.assistant_message_id:
            assistant = db.get(Message, claim.assistant_message_id)
            if assistant:
                return _completed_response(
                    db,
                    user_id,
                    conversation_id,
                    assistant,
                )
        raise ServiceUnavailableError("Completed chat response could not be loaded")

    if claim.claim_status == "processing":
        lease_expires_at = claim.lease_expires_at
        if lease_expires_at is None:
            raise ConflictError("Chat request is already in progress")
        if lease_expires_at.tzinfo is None:
            lease_expires_at = lease_expires_at.replace(tzinfo=timezone.utc)
        if lease_expires_at > datetime.now(timezone.utc):
            raise ConflictError("Chat request is already in progress")

    return None


def _filter_authorized_chunks(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    document_ids: list[UUID],
    chunks: list[ScoredChunk],
) -> list[ScoredChunk]:
    scope_ids = set(document_ids)
    linked_ids = set(
        ConversationRepository(db).get_document_ids(user_id, conversation_id)
    )
    available_ids = {
        document.id
        for document in DocumentRepository(db).list_by_user(user_id)
        if document.status == "indexed"
    }
    authorized_ids = scope_ids & linked_ids & available_ids
    authorized_user_id = str(user_id)
    valid_chunks = []

    for chunk in chunks:
        metadata = chunk.document.metadata
        if not isinstance(metadata, dict) or metadata.get("user_id") != authorized_user_id:
            continue
        try:
            document_id = UUID(str(metadata.get("document_id")))
        except (TypeError, ValueError):
            continue
        if document_id in authorized_ids:
            valid_chunks.append(chunk)

    return valid_chunks


def _persist_completion(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    request: ChatRequest,
    claim_token: str | None,
    answer: str,
    evidence: str,
    provider: str | None,
    model: str | None,
    chunks: list[ScoredChunk],
) -> Message:
    message_repo = MessageRepository(db)
    if request.idempotency_key and claim_token:
        assistant = message_repo.complete_claim(
            user_id,
            conversation_id,
            request.idempotency_key,
            claim_token,
            answer,
            evidence,
            provider,
            model,
        )
        if assistant is None:
            raise ConflictError("Chat request ownership was lost")
    else:
        assistant = message_repo.create_assistant_message(
            user_id,
            conversation_id,
            answer,
            evidence=evidence,
            llm_provider=provider,
            llm_model=model,
        )

    if chunks:
        CitationRepository(db).create_batch(
            [
                Citation(
                    user_id=user_id,
                    message_id=assistant.id,
                    document_id=UUID(str(chunk.document.metadata["document_id"])),
                    chunk_id=str(
                        chunk.document.metadata.get(
                            "chunk_id",
                            chunk.document.metadata["document_id"],
                        )
                    ),
                    page=int(chunk.document.metadata.get("page", 1)),
                    passage=chunk.document.page_content,
                    relevance=chunk.relevance,
                    rank=rank,
                )
                for rank, chunk in enumerate(chunks)
            ]
        )
    return assistant


def process_chat_request(
    db: Session,
    user_id: UUID,
    request: ChatRequest,
    settings: Settings,
) -> ChatResponse:
    conversation_repo = ConversationRepository(db)
    if not conversation_repo.get_by_id(user_id, request.conversation_id):
        raise NotFoundError("Conversation not found")

    message_repo = MessageRepository(db)
    payload_hash = _payload_hash(request)
    if request.idempotency_key:
        existing_response = _resolve_existing_claim(
            db,
            user_id,
            request.conversation_id,
            request.idempotency_key,
            payload_hash,
        )
        if existing_response:
            return existing_response

    try:
        document_ids = _resolve_document_scope(db, user_id, request)
    except UnprocessableError:
        if request.idempotency_key and payload_hash:
            existing_response = _resolve_existing_claim(
                db,
                user_id,
                request.conversation_id,
                request.idempotency_key,
                payload_hash,
            )
            if existing_response:
                return existing_response
        raise

    workspace_settings = WorkspaceSettingsRepository(db).get_by_user_id(user_id)
    candidate_k = max(workspace_settings.top_k if workspace_settings else 10, 10)

    claim_token = str(uuid4())
    heartbeat = None

    if request.idempotency_key:
        claim, is_new_claim = message_repo.claim_request(
            user_id=user_id,
            conversation_id=request.conversation_id,
            idempotency_key=request.idempotency_key,
            payload_hash=payload_hash,
            claim_token=claim_token,
            lease_seconds=settings.idempotency_lease_seconds,
            content=request.question,
        )
        if claim is None:
            raise ConflictError("Idempotency key was already used with another request")
        if not is_new_claim:
            if claim.claim_status == "completed" and claim.assistant_message_id:
                assistant = db.get(Message, claim.assistant_message_id)
                if assistant:
                    return _completed_response(
                        db,
                        user_id,
                        request.conversation_id,
                        assistant,
                    )
                raise ServiceUnavailableError(
                    "Completed chat response could not be loaded"
                )
            raise ConflictError("Chat request is already in progress")

    if not conversation_repo.update_scope(
        user_id,
        request.conversation_id,
        request.scope_mode,
        document_ids,
    ):
        db.rollback()
        raise NotFoundError("Conversation or document not found")

    if not request.idempotency_key:
        message_repo.create_user_message(
            user_id,
            request.conversation_id,
            request.question,
        )
    db.commit()

    if request.idempotency_key and claim_token:
        heartbeat = _LeaseHeartbeat(
            user_id,
            request.conversation_id,
            request.idempotency_key,
            claim_token,
            settings.idempotency_lease_seconds,
        )
        heartbeat.start()

    try:
        chunks = retrieve_chunks(
            request.question,
            user_id,
            document_ids,
            settings,
            candidate_k=candidate_k,
            result_k=5,
        )
        chunks = _filter_authorized_chunks(
            db,
            user_id,
            request.conversation_id,
            document_ids,
            chunks,
        )
        relevant_chunks = [
            chunk
            for chunk in chunks
            if chunk.relevance >= settings.evidence_min_relevance
        ]
        provider = None
        model = None
        if not relevant_chunks:
            answer = _NO_EVIDENCE_ANSWER
            evidence = "insufficient"
        else:
            answer, provider, model = generate_with_configured_provider(
                _prompt_for_chunks(request.question, relevant_chunks),
                settings,
            )
            answer = _validate_citation_markers(answer, len(relevant_chunks))
            strong_chunks = [
                chunk
                for chunk in relevant_chunks
                if chunk.relevance >= settings.evidence_sufficient_relevance
            ]
            evidence = "sufficient" if len(strong_chunks) >= 2 else "partial"

        if heartbeat and heartbeat.lost.is_set():
            if heartbeat.error:
                raise ServiceUnavailableError(
                    "Chat request lease could not be renewed"
                ) from heartbeat.error
            raise ConflictError("Chat request ownership was lost")

        assistant = _persist_completion(
            db,
            user_id,
            request.conversation_id,
            request,
            claim_token,
            answer,
            evidence,
            provider,
            model,
            relevant_chunks,
        )
        db.commit()
        return _completed_response(
            db,
            user_id,
            request.conversation_id,
            assistant,
        )
    except Exception:
        db.rollback()
        if request.idempotency_key and claim_token:
            message_repo.fail_claim(
                request.conversation_id,
                request.idempotency_key,
                claim_token,
            )
            db.commit()
        raise
    finally:
        if heartbeat:
            heartbeat.stop()
