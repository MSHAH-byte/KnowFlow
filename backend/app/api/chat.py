from fastapi import APIRouter, Depends, HTTPException, status
from uuid import UUID

from app.config import Settings, get_settings
from app.deps import get_current_user_id, require_production_auth
from app.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Chat endpoint not implemented in this milestone",
    )
