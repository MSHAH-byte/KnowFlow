from fastapi import APIRouter, Depends, HTTPException, status
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_db_session, require_production_auth
from app.db.models import Conversation as ConversationModel
from app.db.repositories import (
    CitationRepository,
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
)
from app.schemas import (
    Citation,
    Conversation,
    ConversationCreateRequest,
    ConversationRenameRequest,
    Message,
)

router = APIRouter(tags=["conversations"])


def _parse_conversation_id(conversation_id: str) -> UUID:
    try:
        return UUID(conversation_id)
    except ValueError as exc:
        raise HTTPException(
         status_code=status.HTTP_400_BAD_REQUEST,
         detail="Invalid conversation ID format",
        ) from exc


def _conversation_response(
    db: Session,
    user_id: UUID,
    conversation: ConversationModel,
) -> Conversation:
    conversation_repo = ConversationRepository(db)
    message_repo = MessageRepository(db)
    citation_repo = CitationRepository(db)
    messages = []
    for message in message_repo.get_by_conversation(user_id, conversation.id):
        citations = [
         Citation(
             id=str(citation.id),
             document_id=(
                 str(citation.document_id) if citation.document_id else None
             ),
             page=citation.page,
             chunk_id=citation.chunk_id,
             passage=citation.passage,
             relevance=citation.relevance,
         )
         for citation in citation_repo.get_by_message(user_id, message.id)
        ]
        messages.append(
         Message(
             id=str(message.id),
             role=message.role,
             content=message.content,
             created_at=message.created_at,
             citations=citations,
             evidence=message.evidence,
             feedback=message.feedback,
             idempotency_key=message.idempotency_key,
         )
        )

    return Conversation(
        id=str(conversation.id),
        title=conversation.title,
        document_ids=[
         str(document_id)
         for document_id in conversation_repo.get_document_ids(
             user_id, conversation.id
         )
        ],
        scope_mode=conversation.scope_mode,
        messages=messages,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.get("/conversations", response_model=list[Conversation])
async def list_conversations(
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    repo = ConversationRepository(db)
    return [
        _conversation_response(db, user_id, conversation)
        for conversation in repo.list_by_user(user_id)
    ]


@router.post("/conversations", response_model=Conversation)
async def create_conversation(
    request: ConversationCreateRequest,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    document_repo = DocumentRepository(db)
    for document_id in request.document_ids:
        document = document_repo.get_by_id(user_id, document_id)
        if not document:
         raise HTTPException(
             status_code=status.HTTP_404_NOT_FOUND,
             detail="Document not found",
         )
        if document.status != "indexed":
         raise HTTPException(
             status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
             detail="Only indexed documents can be attached to a conversation",
         )

    repo = ConversationRepository(db)
    conversation = repo.create(user_id, scope_mode=request.scope_mode)
    if not repo.add_documents(user_id, conversation.id, request.document_ids):
        raise HTTPException(
         status_code=status.HTTP_404_NOT_FOUND,
         detail="Document not found",
        )
    return _conversation_response(db, user_id, conversation)


@router.get("/conversations/{conversation_id}", response_model=Conversation)
async def get_conversation(
    conversation_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    repo = ConversationRepository(db)
    conversation = repo.get_by_id(user_id, _parse_conversation_id(conversation_id))
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return _conversation_response(db, user_id, conversation)


@router.patch(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def rename_conversation(
    conversation_id: str,
    request: ConversationRenameRequest,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    repo = ConversationRepository(db)
    conversation = repo.update_title(
        user_id,
        _parse_conversation_id(conversation_id),
        request.title,
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conversation(
    conversation_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    deleted = ConversationRepository(db).delete(
        user_id,
        _parse_conversation_id(conversation_id),
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
