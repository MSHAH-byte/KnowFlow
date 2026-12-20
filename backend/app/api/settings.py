from fastapi import APIRouter, Body, Depends, HTTPException, status
from typing import Annotated
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings as get_app_settings
from app.db.models import User
from app.db.repositories import WorkspaceSettingsRepository
from app.deps import get_db_session, get_current_user_id, require_production_auth
from app.schemas import WorkspaceSettings

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=WorkspaceSettings)
async def read_settings(
    app_settings: Annotated[Settings, Depends(get_app_settings)],
    user_id: Annotated[UUID, Depends(require_production_auth)],
    db: Annotated[Session, Depends(get_db_session)],
):
    repo = WorkspaceSettingsRepository(db)
    settings = repo.get_by_user_id(user_id)
    if settings:
        return WorkspaceSettings(
            display_name=settings.display_name,
            email=settings.email,
            workspace_name=settings.workspace_name,
            provider="Groq",
            top_k=settings.top_k,
            default_scope=settings.default_scope,
        )

    if app_settings.is_local:
        # Return defaults for local dev, but don't persist yet
        return WorkspaceSettings(
            display_name="Alex Morgan",
            email="alex@knowflow.ai",
            workspace_name="Northstar Research",
            provider="Groq",
            top_k=10,
            default_scope="all",
        )

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    display_name = user.display_name or (user.email or "").split("@", 1)[0]
    settings = repo.upsert(
        user_id=user_id,
        display_name=display_name,
        email=user.email or "",
        workspace_name="KnowFlow",
        provider="Groq",
        top_k=10,
        default_scope="all",
    )
    return WorkspaceSettings(
        display_name=settings.display_name,
        email=settings.email,
        workspace_name=settings.workspace_name,
        provider="Groq",
        top_k=settings.top_k,
        default_scope=settings.default_scope,
    )


@router.patch("/settings", response_model=WorkspaceSettings)
async def update_settings(
    app_settings: Annotated[Settings, Depends(get_app_settings)],
    user_id: Annotated[UUID, Depends(require_production_auth)],
    db: Annotated[Session, Depends(get_db_session)],
    payload: WorkspaceSettings = Body(...),
):
    repo = WorkspaceSettingsRepository(db)
    settings = repo.upsert(
        user_id=user_id,
        display_name=payload.display_name,
        email=payload.email,
        workspace_name=payload.workspace_name,
        provider=payload.provider,
        top_k=payload.top_k,
        default_scope=payload.default_scope,
    )
    return WorkspaceSettings(
        display_name=settings.display_name,
        email=settings.email,
        workspace_name=settings.workspace_name,
        provider="Groq",
        top_k=settings.top_k,
        default_scope=settings.default_scope,
    )
