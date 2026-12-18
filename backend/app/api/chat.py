from fastapi import APIRouter, Depends
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.deps import get_db_session, require_production_auth
from app.schemas import ChatRequest, ChatResponse
from app.services.qa import process_chat_request

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
    db: Session = Depends(get_db_session),
):
    return process_chat_request(db, user_id, request, settings)
