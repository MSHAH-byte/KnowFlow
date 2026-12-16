from fastapi import APIRouter, Depends, HTTPException, status
from uuid import UUID

from app.config import Settings, get_settings
from app.deps import get_current_user_id, require_production_auth
from app.schemas import Conversation

router = APIRouter(tags=["conversations"])


@router.get("/conversations", response_model=list[Conversation])
async def list_conversations(
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Conversation endpoints not implemented in this milestone",
    )


@router.post("/conversations", response_model=Conversation)
async def create_conversation(
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Conversation endpoints not implemented in this milestone",
    )


@router.get("/conversations/{conversation_id}", response_model=Conversation)
async def get_conversation(
    conversation_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Conversation endpoints not implemented in this milestone",
    )


@router.patch("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def rename_conversation(
    conversation_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Conversation endpoints not implemented in this milestone",
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    settings: Settings = Depends(get_settings),
    user_id: UUID = Depends(require_production_auth),
):
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Conversation endpoints not implemented in this milestone",
    )
